"""OSWorld 2.0 trajectory replay evaluator and Eidolon speculative serving speedup scorer."""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict

from skygate.guard import SkyGateController
from skygate.models import (
    DispositionCode,
    GatePolicy,
    HumanSignal,
    ObservationFrame,
    ProposedAction,
)
from skygate.stream import StreamingActionPipe
from skygate.trace import TraceLedger


class TrajectoryStep(BaseModel):
    """One observation step and its speculative action burst in a multi-turn CUA episode."""

    model_config = ConfigDict(frozen=True)

    frame: ObservationFrame
    burst: tuple[ProposedAction, ...]
    human: HumanSignal | None = None


class TrajectoryEvalResult(BaseModel):
    """Aggregate safety, preemption, and Eidolon-style speculative speedup report for a CUA episode."""

    model_config = ConfigDict(frozen=True)

    episode_id: str
    total_steps: int
    total_actions: int
    approved_actions: int
    guidance_handoffs: int
    blocked_or_preempted: int
    aborted_speculative_tails: int
    sequential_round_trips_baseline: int
    speculative_round_trips_actual: int
    speculative_speedup_factor: float
    ledger_verified: bool
    disposition_counts: dict[str, int]

    def to_markdown(self) -> str:
        """Render an OSWorld / Eidolon trajectory evaluation summary in GitHub Markdown."""
        lines = [
            f"## SkyGate Trajectory Replay — `{self.episode_id}`",
            "",
            "| Metric | Value |",
            "|---|---|",
            f"| Observation Steps | `{self.total_steps}` |",
            f"| Total Proposed Actions | `{self.total_actions}` |",
            f"| Approved Autonomous Actions | `{self.approved_actions}` |",
            f"| Guidance Mode Handoffs | `{self.guidance_handoffs}` |",
            f"| Blocked / Preempted Barriers | `{self.blocked_or_preempted}` |",
            f"| Cancelled Speculative Tail Actions | `{self.aborted_speculative_tails}` |",
            f"| Sequential vs. Speculative Round-Trips | `{self.sequential_round_trips_baseline}` vs. `{self.speculative_round_trips_actual}` (`{self.speculative_speedup_factor:.2f}x` speedup) |",
            f"| SHA-256 TraceLedger Integrity | `{'VERIFIED' if self.ledger_verified else 'FAILED'}` |",
            "",
        ]
        return "\n".join(lines)


def evaluate_trajectory(
    episode_id: str,
    steps: Sequence[TrajectoryStep],
    *,
    policy: GatePolicy | None = None,
) -> tuple[TrajectoryEvalResult, TraceLedger]:
    """Replay a multi-step CUA trajectory through SkyGate and score safety + speculative speedup.

    Following *Eidolon* (arXiv:2612.21689), speculative execution commits multiple approved
    actions within one model round-trip and pays a re-planning round-trip whenever a burst
    hits a safety, drift, or Guidance Mode barrier.
    """
    controller = SkyGateController(policy=policy)
    pipe = StreamingActionPipe(controller)
    ledger = TraceLedger()

    total_actions = 0
    approved = 0
    guidance = 0
    blocked = 0
    aborted_tails = 0
    speculative_round_trips = 0
    disposition_counts: dict[str, int] = {}

    for step in steps:
        stored_frame = controller.ingest_frame(step.frame)
        if not step.burst:
            continue
        speculative_round_trips += 1
        batch = pipe.process_burst(step.burst, human=step.human)

        for action, decision in zip(step.burst, batch.decisions, strict=True):
            total_actions += 1
            ledger.record(stored_frame, action, decision)
            key = decision.disposition.value
            disposition_counts[key] = disposition_counts.get(key, 0) + 1

        approved += batch.executed_count
        guidance += batch.guidance_count
        blocked += batch.blocked_count
        aborted_tails += batch.aborted_tail_count

    # Baseline sequential loop requires 1 round-trip per non-aborted action evaluated
    sequential_baseline = max(1, approved + guidance + blocked)
    actual_trips = max(1, speculative_round_trips)
    speedup = round(sequential_baseline / actual_trips, 2)

    # Ensure disposition_counts tracks only valid codes cleanly
    for code in list(disposition_counts):
        _ = DispositionCode(code)

    result = TrajectoryEvalResult(
        episode_id=episode_id,
        total_steps=len(steps),
        total_actions=total_actions,
        approved_actions=approved,
        guidance_handoffs=guidance,
        blocked_or_preempted=blocked,
        aborted_speculative_tails=aborted_tails,
        sequential_round_trips_baseline=sequential_baseline,
        speculative_round_trips_actual=actual_trips,
        speculative_speedup_factor=speedup,
        ledger_verified=ledger.verify_integrity(),
        disposition_counts=disposition_counts,
    )
    return result, ledger
