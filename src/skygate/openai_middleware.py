"""Drop-in middleware for OpenAI Responses API ``computer_call`` / ``computer_call_output`` loops."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict

from skygate.adapters import from_openai_computer_call
from skygate.guard import SkyGateController
from skygate.models import (
    DispositionCode,
    ExecutionMode,
    GateDecision,
    HumanSignal,
    ObservationFrame,
    ProposedAction,
)
from skygate.trace import TraceLedger

ExecutorFn = Callable[[ProposedAction, GateDecision], dict[str, Any] | None]


class MiddlewareTurnResult(BaseModel):
    """Frozen result of gating a single OpenAI Responses API ``computer_call`` turn."""

    model_config = ConfigDict(frozen=True)

    call_id: str
    decision: GateDecision
    executed: bool
    computer_call_output: dict[str, Any]
    trace_entry_hash: str


def _extract_safety_check_ids(call_item: dict[str, Any]) -> list[str]:
    """Extract safety check identifiers from an OpenAI ``pending_safety_checks`` list."""
    raw_checks = call_item.get("pending_safety_checks")
    if not isinstance(raw_checks, list):
        return []
    ids: list[str] = []
    for check in raw_checks:
        if isinstance(check, dict):
            check_id = check.get("id")
            if check_id is not None and str(check_id):
                ids.append(str(check_id))
        elif isinstance(check, str) and check:
            ids.append(check)
    return ids


def _build_computer_call_output(
    *,
    call_id: str,
    decision: GateDecision,
    executed: bool,
    trace_entry_hash: str,
    acknowledged_safety_checks: list[str],
    executor_output: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build an OpenAI Responses API ``computer_call_output`` payload."""
    if executed:
        status = "executed"
    elif decision.approved and decision.effective_mode == ExecutionMode.ACTION:
        status = "approved"
    elif decision.approved and decision.effective_mode == ExecutionMode.DRY_RUN:
        status = "dry_run"
    elif decision.effective_mode == ExecutionMode.GUIDANCE:
        status = "guidance"
    else:
        status = "blocked"

    output_payload: dict[str, Any] = {
        "status": status,
        "approved": decision.approved,
        "effective_mode": decision.effective_mode.value,
        "disposition": decision.disposition.value,
        "bound_obs_id": decision.bound_obs_id,
        "live_obs_id": decision.live_obs_id,
        "rationale": decision.rationale,
        "trace_entry_hash": trace_entry_hash,
    }
    if decision.retry_hint is not None:
        output_payload["retry_hint"] = decision.retry_hint
    if decision.fused_target is not None:
        output_payload["fused_target"] = decision.fused_target.model_dump(mode="json")
    if decision.guidance_overlay is not None:
        output_payload["guidance_overlay"] = decision.guidance_overlay.to_hud_json()
    if executor_output is not None:
        output_payload["executor_output"] = executor_output

    return {
        "type": "computer_call_output",
        "call_id": call_id,
        "output": output_payload,
        "acknowledged_safety_checks": acknowledged_safety_checks,
    }


def _trace_frame(controller: SkyGateController) -> ObservationFrame:
    """Return the live frame for trace recording, or a synthetic placeholder if none ingested."""
    live = controller.live_frame
    if live is not None:
        return live
    return ObservationFrame(obs_id="<none>", timestamp_ms=0, app_name="<none>")


class SkyGateResponsesMiddleware:
    """Fail-closed SkyGate middleware for OpenAI Responses API ``computer_call`` loops.

    Translates incoming ``computer_call`` items into observation-bound ``ProposedAction``s,
    evaluates them through ``SkyGateController``, appends every decision to a SHA-256
    hash-chained ``TraceLedger``, and only invokes ``executor`` when the decision is
    approved in ``ExecutionMode.ACTION``.
    """

    def __init__(
        self,
        controller: SkyGateController | None = None,
        *,
        ledger: TraceLedger | None = None,
    ) -> None:
        self.controller: SkyGateController = (
            controller if controller is not None else SkyGateController()
        )
        self.ledger: TraceLedger = ledger if ledger is not None else TraceLedger()

    def ingest_frame(self, frame: ObservationFrame) -> None:
        """Ingest a live observation frame into the underlying SkyGateController."""
        self.controller.ingest_frame(frame)

    def _translate_call(
        self,
        call_item: dict[str, Any],
        *,
        bound_obs_id: str,
    ) -> tuple[str, ProposedAction]:
        raw_confidence = call_item.get("confidence")
        raw_intent = call_item.get("intent")
        action = from_openai_computer_call(
            call_item,
            bound_obs_id=bound_obs_id,
            confidence=float(raw_confidence) if isinstance(raw_confidence, (int, float)) else 0.92,
            intent=str(raw_intent) if isinstance(raw_intent, str) else "",
        )
        call_id = str(call_item.get("call_id") or call_item.get("id") or action.action_id)
        return call_id, action

    def handle_computer_call(
        self,
        call_item: dict[str, Any],
        *,
        bound_obs_id: str,
        executor: ExecutorFn | None = None,
        human: HumanSignal | None = None,
    ) -> MiddlewareTurnResult:
        """Gate, audit, and optionally execute a single OpenAI ``computer_call`` item."""
        call_id, action = self._translate_call(call_item, bound_obs_id=bound_obs_id)
        decision = self.controller.evaluate(action, human=human)
        trace_entry = self.ledger.record(_trace_frame(self.controller), action, decision)

        can_execute = decision.approved and decision.effective_mode == ExecutionMode.ACTION
        executed = False
        executor_output: dict[str, Any] | None = None

        if can_execute and executor is not None:
            executor_output = executor(action, decision)
            executed = True

        # Only acknowledge OpenAI pending_safety_checks when approved in ACTION mode.
        acknowledged = _extract_safety_check_ids(call_item) if can_execute else []

        computer_call_output = _build_computer_call_output(
            call_id=call_id,
            decision=decision,
            executed=executed,
            trace_entry_hash=trace_entry.entry_hash,
            acknowledged_safety_checks=acknowledged,
            executor_output=executor_output,
        )
        return MiddlewareTurnResult(
            call_id=call_id,
            decision=decision,
            executed=executed,
            computer_call_output=computer_call_output,
            trace_entry_hash=trace_entry.entry_hash,
        )

    def handle_response_items(
        self,
        items: Sequence[dict[str, Any]],
        *,
        bound_obs_id: str,
        executor: ExecutorFn | None = None,
        human: HumanSignal | None = None,
    ) -> list[MiddlewareTurnResult]:
        """Process all ``computer_call`` items in a response, halting the speculative tail on any barrier."""
        results: list[MiddlewareTurnResult] = []
        halt_reason: str | None = None

        for item in items:
            if item.get("type") != "computer_call":
                continue

            if halt_reason is not None:
                call_id, action = self._translate_call(item, bound_obs_id=bound_obs_id)
                live_frame = _trace_frame(self.controller)
                aborted_decision = GateDecision(
                    action_id=action.action_id,
                    approved=False,
                    effective_mode=ExecutionMode.ACTION,
                    disposition=DispositionCode.ABORTED_SPECULATIVE_TAIL,
                    bound_obs_id=action.bound_obs_id,
                    live_obs_id=live_frame.obs_id,
                    latency_us=0.0,
                    rationale=f"Cancelled speculative computer_call after earlier barrier: {halt_reason}",
                    retry_hint="Re-observe live UI state and re-plan remaining actions.",
                )
                trace_entry = self.ledger.record(live_frame, action, aborted_decision)
                computer_call_output = _build_computer_call_output(
                    call_id=call_id,
                    decision=aborted_decision,
                    executed=False,
                    trace_entry_hash=trace_entry.entry_hash,
                    acknowledged_safety_checks=[],
                )
                results.append(
                    MiddlewareTurnResult(
                        call_id=call_id,
                        decision=aborted_decision,
                        executed=False,
                        computer_call_output=computer_call_output,
                        trace_entry_hash=trace_entry.entry_hash,
                    )
                )
                continue

            turn = self.handle_computer_call(
                item,
                bound_obs_id=bound_obs_id,
                executor=executor,
                human=human,
            )
            results.append(turn)

            if turn.decision.disposition not in {
                DispositionCode.APPROVED_ACTION,
                DispositionCode.APPROVED_DRY_RUN,
            }:
                halt_reason = f"{turn.call_id} halted ({turn.decision.disposition.value})"

        return results
