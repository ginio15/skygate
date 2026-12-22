"""Speculative NDJSON / axstream action burst pipeline with deterministic tail-cancellation."""

from __future__ import annotations

import json
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict

from skygate.guard import SkyGateController
from skygate.models import (
    DispositionCode,
    ExecutionMode,
    GateDecision,
    HumanSignal,
    ProposedAction,
)


class StreamBatchResult(BaseModel):
    """Aggregate result of evaluating a speculative streaming burst of CUA actions."""

    model_config = ConfigDict(frozen=True)

    decisions: tuple[GateDecision, ...]
    executed_count: int
    guidance_count: int
    blocked_count: int
    aborted_tail_count: int


class StreamingActionPipe:
    """Line-delimited speculative action stream evaluator for Skydive-class real-time agents.

    When a streaming model emits a multi-action burst (e.g., click -> type -> Enter),
    any blocked, preempted, or guidance-downgraded action immediately cancels all
    subsequent speculative actions in the burst with ``ABORTED_SPECULATIVE_TAIL``.
    """

    def __init__(self, controller: SkyGateController) -> None:
        self.controller = controller

    def process_burst(
        self,
        actions: Sequence[ProposedAction],
        *,
        human: HumanSignal | None = None,
    ) -> StreamBatchResult:
        """Evaluate an ordered burst of ProposedActions with fail-fast tail cancellation."""
        decisions: list[GateDecision] = []
        halt_reason: str | None = None
        executed = 0
        guidance = 0
        blocked = 0
        aborted_tail = 0

        live = self.controller.live_frame
        live_id = live.obs_id if live is not None else "<none>"

        for action in actions:
            if halt_reason is not None:
                aborted_tail += 1
                decisions.append(
                    GateDecision(
                        action_id=action.action_id,
                        approved=False,
                        effective_mode=ExecutionMode.ACTION,
                        disposition=DispositionCode.ABORTED_SPECULATIVE_TAIL,
                        bound_obs_id=action.bound_obs_id,
                        live_obs_id=live_id,
                        latency_us=0.0,
                        rationale=f"Cancelled speculative tail action after earlier barrier: {halt_reason}",
                        retry_hint="Re-plan remaining steps against fresh observation frame.",
                    )
                )
                continue

            decision = self.controller.evaluate(action, human=human)
            decisions.append(decision)

            if decision.disposition in {
                DispositionCode.APPROVED_ACTION,
                DispositionCode.APPROVED_DRY_RUN,
            }:
                executed += 1
            elif decision.disposition == DispositionCode.DOWNGRADED_TO_GUIDANCE:
                guidance += 1
                halt_reason = f"{action.action_id} downgraded to Guidance Mode"
            else:
                blocked += 1
                halt_reason = f"{action.action_id} halted ({decision.disposition.value})"

        return StreamBatchResult(
            decisions=tuple(decisions),
            executed_count=executed,
            guidance_count=guidance,
            blocked_count=blocked,
            aborted_tail_count=aborted_tail,
        )

    def process_ndjson_burst(
        self,
        ndjson: str | Sequence[str],
        *,
        human: HumanSignal | None = None,
    ) -> StreamBatchResult:
        """Parse line-delimited JSON (NDJSON / axstream) action proposals and evaluate as a burst."""
        lines = ndjson.splitlines() if isinstance(ndjson, str) else list(ndjson)
        actions: list[ProposedAction] = []
        for idx, raw_line in enumerate(lines, start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            try:
                obj = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid NDJSON action on line {idx}: {exc}") from exc
            actions.append(ProposedAction.model_validate(obj))
        return self.process_burst(actions, human=human)
