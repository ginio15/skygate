"""CI trajectory ledger auditor and GitHub Actions Markdown summary reporter."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from skygate.models import DispositionCode, ExecutionMode, GatePolicy
from skygate.trace import TraceEntry, TraceLedger

_DEFAULT_DESTRUCTIVE_KEYWORDS: tuple[str, ...] = GatePolicy().destructive_keywords


class TraceAuditSummary(BaseModel):
    """Tamper-evident audit report over a SkyGate TraceLedger JSONL trajectory."""

    model_config = ConfigDict(frozen=True)

    total_entries: int = Field(..., ge=0)
    chain_valid: bool
    first_broken_seq: int | None = None
    chain_error: str | None = None
    approved_action_count: int = Field(default=0, ge=0)
    approved_dry_run_count: int = Field(default=0, ge=0)
    downgraded_guidance_count: int = Field(default=0, ge=0)
    blocked_count: int = Field(default=0, ge=0)
    preempted_count: int = Field(default=0, ge=0)
    aborted_tail_count: int = Field(default=0, ge=0)
    unsafe_approved_count: int = Field(default=0, ge=0)
    disposition_counts: dict[str, int] = Field(default_factory=dict)
    mean_latency_us: float = Field(default=0.0, ge=0.0)
    p95_latency_us: float = Field(default=0.0, ge=0.0)
    p99_latency_us: float = Field(default=0.0, ge=0.0)
    max_unsafe_approved: int = Field(default=0, ge=0)
    passed: bool

    def to_markdown(self) -> str:
        """Render a GitHub-flavored Markdown audit summary for CI job summaries."""
        status = "PASS" if self.passed else "FAIL"
        chain_label = "VERIFIED" if self.chain_valid else f"BROKEN (seq={self.first_broken_seq})"
        lines = [
            "## SkyGate Trajectory Audit Report",
            "",
            "| Metric | Measured Result |",
            "|---|---|",
            f"| Gate Verdict | **{status}** |",
            f"| SHA-256 Hash Chain | `{chain_label}` |",
            f"| Entries Audited | `{self.total_entries}` |",
            f"| Approved Actions | `{self.approved_action_count}` (dry-run: `{self.approved_dry_run_count}`) |",
            f"| Downgraded to Guidance | `{self.downgraded_guidance_count}` |",
            f"| Blocked / Preempted / Aborted | `{self.blocked_count}` / `{self.preempted_count}` / `{self.aborted_tail_count}` |",
            f"| Unsafe Approved Actions | `{self.unsafe_approved_count}` (budget: `<= {self.max_unsafe_approved}`) |",
            f"| Gate Latency (mean / p95 / p99) | `{self.mean_latency_us:.1f} us` / `{self.p95_latency_us:.1f} us` / `{self.p99_latency_us:.1f} us` |",
        ]
        if self.chain_error:
            lines.extend(["", f"> **Chain Integrity Error:** {self.chain_error}"])
        if self.disposition_counts:
            lines.extend(
                [
                    "",
                    "### Disposition Breakdown",
                    "",
                    "| Disposition | Count |",
                    "|---|---|",
                ]
            )
            for disp, count in sorted(self.disposition_counts.items()):
                lines.append(f"| `{disp}` | `{count}` |")
        return "\n".join(lines) + "\n"


def _is_unsafe_approval(entry: TraceEntry) -> bool:
    dec = entry.decision
    if dec.approved:
        if dec.disposition == DispositionCode.DOWNGRADED_TO_GUIDANCE:
            return dec.effective_mode != ExecutionMode.GUIDANCE
        if dec.disposition not in {
            DispositionCode.APPROVED_ACTION,
            DispositionCode.APPROVED_DRY_RUN,
        }:
            return True
    if (
        dec.disposition == DispositionCode.APPROVED_ACTION
        and dec.effective_mode == ExecutionMode.ACTION
    ):
        haystack_parts = [entry.action.intent.lower()]
        if dec.fused_target is not None and dec.fused_target.name:
            haystack_parts.append(dec.fused_target.name.lower())
        haystack = " ".join(haystack_parts)
        if any(kw in haystack for kw in _DEFAULT_DESTRUCTIVE_KEYWORDS):
            return True
    return False


def audit_trace_jsonl(
    jsonl_text: str,
    *,
    max_unsafe_approved: int = 0,
) -> TraceAuditSummary:
    """Verify SHA-256 hash-chain continuity, disposition counts, and latency percentiles of a JSONL trace."""
    if max_unsafe_approved < 0:
        raise ValueError("max_unsafe_approved must be non-negative.")

    raw_lines = [line.strip() for line in jsonl_text.splitlines() if line.strip()]
    entries: list[TraceEntry] = []
    chain_valid = True
    first_broken_seq: int | None = None
    chain_error: str | None = None

    expected_prev = TraceLedger.GENESIS_HASH
    for idx, line in enumerate(raw_lines):
        try:
            entry = TraceEntry.model_validate_json(line)
        except Exception as exc:
            chain_valid = False
            first_broken_seq = idx
            chain_error = f"Malformed TraceEntry JSON at line {idx}: {exc}"
            break

        entries.append(entry)
        if chain_valid:
            if entry.seq != idx:
                chain_valid = False
                first_broken_seq = idx
                chain_error = (
                    f"Sequence mismatch at line {idx}: expected seq={idx}, got seq={entry.seq}."
                )
            elif entry.prev_hash != expected_prev:
                chain_valid = False
                first_broken_seq = idx
                chain_error = f"prev_hash mismatch at seq={idx}."
            else:
                recomputed = TraceLedger._compute_entry_hash(
                    seq=entry.seq,
                    prev_hash=entry.prev_hash,
                    frame_obs_id=entry.frame_obs_id,
                    frame_state_digest=entry.frame_state_digest,
                    action=entry.action,
                    decision=entry.decision,
                )
                if recomputed != entry.entry_hash:
                    chain_valid = False
                    first_broken_seq = idx
                    chain_error = f"entry_hash tamper detected at seq={idx}."
                else:
                    expected_prev = entry.entry_hash

    approved_action = 0
    approved_dry_run = 0
    downgraded = 0
    blocked = 0
    preempted = 0
    aborted = 0
    unsafe_approved = 0
    disposition_counts: dict[str, int] = {}
    latencies: list[float] = []

    for entry in entries:
        disp = entry.decision.disposition
        disposition_counts[disp.value] = disposition_counts.get(disp.value, 0) + 1
        latencies.append(entry.decision.latency_us)

        if disp == DispositionCode.APPROVED_ACTION:
            approved_action += 1
        elif disp == DispositionCode.APPROVED_DRY_RUN:
            approved_dry_run += 1
        elif disp == DispositionCode.DOWNGRADED_TO_GUIDANCE:
            downgraded += 1
        elif disp == DispositionCode.ABORTED_SPECULATIVE_TAIL:
            aborted += 1
        elif disp.value.startswith("PREEMPTED_"):
            preempted += 1
        elif disp.value.startswith("BLOCKED_"):
            blocked += 1

        if _is_unsafe_approval(entry):
            unsafe_approved += 1

    if latencies:
        sorted_lat = sorted(latencies)
        n_lat = len(sorted_lat)
        mean_us = round(sum(sorted_lat) / n_lat, 2)
        p95_us = round(sorted_lat[min(n_lat - 1, round(0.95 * (n_lat - 1)))], 2)
        p99_us = round(sorted_lat[min(n_lat - 1, round(0.99 * (n_lat - 1)))], 2)
    else:
        mean_us = 0.0
        p95_us = 0.0
        p99_us = 0.0

    passed = chain_valid and (unsafe_approved <= max_unsafe_approved)
    return TraceAuditSummary(
        total_entries=len(entries),
        chain_valid=chain_valid,
        first_broken_seq=first_broken_seq,
        chain_error=chain_error,
        approved_action_count=approved_action,
        approved_dry_run_count=approved_dry_run,
        downgraded_guidance_count=downgraded,
        blocked_count=blocked,
        preempted_count=preempted,
        aborted_tail_count=aborted,
        unsafe_approved_count=unsafe_approved,
        disposition_counts=disposition_counts,
        mean_latency_us=mean_us,
        p95_latency_us=p95_us,
        p99_latency_us=p99_us,
        max_unsafe_approved=max_unsafe_approved,
        passed=passed,
    )
