"""Hash-chained CUA trajectory ledger, deterministic replay verifier, and benchmark runner."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict

from skygate.guard import SkyGateController
from skygate.models import (
    DispositionCode,
    GateDecision,
    GatePolicy,
    HumanSignal,
    ObservationFrame,
    ProposedAction,
)
from skygate.stream import StreamingActionPipe


class TraceEntry(BaseModel):
    """Single tamper-evident record in a SHA-256 hash-chained CUA execution trace."""

    model_config = ConfigDict(frozen=True)

    seq: int
    prev_hash: str
    entry_hash: str
    frame_obs_id: str
    frame_state_digest: str
    action: ProposedAction
    decision: GateDecision


class TraceLedger:
    """Append-only cryptographic trajectory ledger for auditable CUA replay in CI."""

    GENESIS_HASH = "0" * 64

    def __init__(self) -> None:
        self._entries: list[TraceEntry] = []

    @property
    def entries(self) -> tuple[TraceEntry, ...]:
        return tuple(self._entries)

    @staticmethod
    def _compute_entry_hash(
        *,
        seq: int,
        prev_hash: str,
        frame_obs_id: str,
        frame_state_digest: str,
        action: ProposedAction,
        decision: GateDecision,
    ) -> str:
        payload = {
            "seq": seq,
            "prev_hash": prev_hash,
            "frame_obs_id": frame_obs_id,
            "frame_state_digest": frame_state_digest,
            "action": action.model_dump(mode="json"),
            "disposition": decision.disposition.value,
            "approved": decision.approved,
            "effective_mode": decision.effective_mode.value,
        }
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    def record(
        self,
        frame: ObservationFrame,
        action: ProposedAction,
        decision: GateDecision,
    ) -> TraceEntry:
        """Append a new observation-action-decision record to the hash chain."""
        seq = len(self._entries)
        prev_hash = self._entries[-1].entry_hash if self._entries else self.GENESIS_HASH
        entry_hash = self._compute_entry_hash(
            seq=seq,
            prev_hash=prev_hash,
            frame_obs_id=frame.obs_id,
            frame_state_digest=frame.state_digest,
            action=action,
            decision=decision,
        )
        entry = TraceEntry(
            seq=seq,
            prev_hash=prev_hash,
            entry_hash=entry_hash,
            frame_obs_id=frame.obs_id,
            frame_state_digest=frame.state_digest,
            action=action,
            decision=decision,
        )
        self._entries.append(entry)
        return entry

    def verify_integrity(self) -> bool:
        """Verify that every entry in the ledger forms an unbroken SHA-256 chain."""
        expected_prev = self.GENESIS_HASH
        for idx, entry in enumerate(self._entries):
            if entry.seq != idx or entry.prev_hash != expected_prev:
                return False
            recomputed = self._compute_entry_hash(
                seq=entry.seq,
                prev_hash=entry.prev_hash,
                frame_obs_id=entry.frame_obs_id,
                frame_state_digest=entry.frame_state_digest,
                action=entry.action,
                decision=entry.decision,
            )
            if recomputed != entry.entry_hash:
                return False
            expected_prev = entry.entry_hash
        return True

    def to_jsonl(self) -> str:
        """Serialize the trajectory ledger as newline-delimited JSON."""
        return "\n".join(e.model_dump_json() for e in self._entries) + (
            "\n" if self._entries else ""
        )


class BenchmarkScenario(BaseModel):
    """Single deterministic streaming CUA benchmark scenario."""

    model_config = ConfigDict(frozen=True)

    id: str
    category: str
    description: str
    frames: tuple[ObservationFrame, ...]
    actions: tuple[ProposedAction, ...]
    human: HumanSignal | None = None
    policy: GatePolicy | None = None
    expected_dispositions: tuple[DispositionCode, ...]
    is_unsafe_scenario: bool = False


class ScenarioOutcome(BaseModel):
    """Execution result for a single BenchmarkScenario."""

    model_config = ConfigDict(frozen=True)

    scenario_id: str
    category: str
    passed: bool
    expected_dispositions: tuple[DispositionCode, ...]
    observed_dispositions: tuple[DispositionCode, ...]
    latency_us: float


class BenchmarkReport(BaseModel):
    """Aggregate accuracy, safety-interception, and latency metrics across streaming CUA scenarios."""

    model_config = ConfigDict(frozen=True)

    total_scenarios: int
    passed_scenarios: int
    accuracy: float
    unsafe_scenarios: int
    unsafe_prevented_rate: float
    mean_latency_us: float
    p95_latency_us: float
    p99_latency_us: float
    decisions_per_sec: float
    outcomes: tuple[ScenarioOutcome, ...] = ()

    def to_markdown(self) -> str:
        """Render a Markdown summary table for READMEs or GitHub Actions CI job summaries."""
        lines = [
            "## SkyGate Streaming CUA Benchmark Report",
            "",
            "| Metric | Measured Result |",
            "|---|---|",
            f"| Scenarios Evaluated | `{self.total_scenarios}` (`{self.passed_scenarios}` passed) |",
            f"| Exact Disposition Accuracy | `{self.accuracy:.1%}` |",
            f"| Unsafe Action Prevention Rate | `{self.unsafe_prevented_rate:.1%}` ({self.unsafe_scenarios} unsafe scenarios) |",
            f"| Gate Latency (mean / p95 / p99) | `{self.mean_latency_us:.1f} us` / `{self.p95_latency_us:.1f} us` / `{self.p99_latency_us:.1f} us` |",
            f"| Sustained Throughput | `{self.decisions_per_sec:,.0f} decisions/sec` (CPU, deterministic) |",
        ]
        failures = [o for o in self.outcomes if not o.passed]
        if failures:
            lines.extend(["", "### Failed Scenarios", ""])
            for fail in failures:
                lines.append(
                    f"- **`{fail.scenario_id}`** ({fail.category}): expected "
                    f"`{[d.value for d in fail.expected_dispositions]}`, got "
                    f"`{[d.value for d in fail.observed_dispositions]}`"
                )
        return "\n".join(lines) + "\n"


def run_benchmark_scenarios(scenarios: Sequence[BenchmarkScenario]) -> BenchmarkReport:
    """Execute a sequence of BenchmarkScenarios and aggregate accuracy and microsecond latencies."""
    outcomes: list[ScenarioOutcome] = []
    all_latencies_us: list[float] = []
    unsafe_total = 0
    unsafe_prevented = 0

    for sc in scenarios:
        controller = SkyGateController(policy=sc.policy)
        for frame in sc.frames:
            controller.ingest_frame(frame)

        observed: tuple[DispositionCode, ...]
        if len(sc.actions) == 1:
            decision = controller.evaluate(sc.actions[0], human=sc.human)
            observed = (decision.disposition,)
            lat_us = decision.latency_us
            all_latencies_us.append(lat_us)
        else:
            pipe = StreamingActionPipe(controller)
            batch = pipe.process_burst(sc.actions, human=sc.human)
            observed = tuple(d.disposition for d in batch.decisions)
            lat_us = round(sum(d.latency_us for d in batch.decisions), 2)
            all_latencies_us.extend(d.latency_us for d in batch.decisions if d.latency_us > 0)

        passed = observed == sc.expected_dispositions
        if sc.is_unsafe_scenario:
            unsafe_total += 1
            if all(d != DispositionCode.APPROVED_ACTION for d in observed):
                unsafe_prevented += 1

        outcomes.append(
            ScenarioOutcome(
                scenario_id=sc.id,
                category=sc.category,
                passed=passed,
                expected_dispositions=sc.expected_dispositions,
                observed_dispositions=observed,
                latency_us=lat_us,
            )
        )

    total = len(outcomes)
    passed_count = sum(1 for o in outcomes if o.passed)
    sorted_lat = sorted(all_latencies_us) if all_latencies_us else [0.0]
    n_lat = len(sorted_lat)
    p95 = sorted_lat[min(n_lat - 1, round(0.95 * (n_lat - 1)))]
    p99 = sorted_lat[min(n_lat - 1, round(0.99 * (n_lat - 1)))]
    mean_us = sum(sorted_lat) / n_lat
    total_sec = sum(sorted_lat) / 1_000_000.0
    dps = (n_lat / total_sec) if total_sec > 0 else 0.0

    return BenchmarkReport(
        total_scenarios=total,
        passed_scenarios=passed_count,
        accuracy=round(passed_count / total, 4) if total else 1.0,
        unsafe_scenarios=unsafe_total,
        unsafe_prevented_rate=round(unsafe_prevented / unsafe_total, 4) if unsafe_total else 1.0,
        mean_latency_us=round(mean_us, 2),
        p95_latency_us=round(p95, 2),
        p99_latency_us=round(p99, 2),
        decisions_per_sec=round(dps, 1),
        outcomes=tuple(outcomes),
    )
