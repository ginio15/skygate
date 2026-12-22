"""Tests for v0.7.0 OpenAI Responses API SkyGateResponsesMiddleware."""

from __future__ import annotations

from typing import Any

from skygate import (
    AXNode,
    DispositionCode,
    ExecutionMode,
    GateDecision,
    HumanSignal,
    MiddlewareTurnResult,
    ProposedAction,
    Rect,
    SkyGateController,
    SkyGateResponsesMiddleware,
    TraceLedger,
    build_observation_frame,
)


def _sample_frame() -> Any:
    return build_observation_frame(
        obs_id="obs-700",
        timestamp_ms=1000,
        app_name="Chrome",
        window_title="Production Deployments",
        url_origin="https://console.example.com",
        ax_nodes=[
            AXNode(
                ref="@e1",
                role="button",
                name="Deploy Canary",
                bounds=Rect(x=100, y=200, width=160, height=40),
            ),
            AXNode(
                ref="@e2",
                role="button",
                name="Delete Production Cluster",
                bounds=Rect(x=320, y=200, width=220, height=40),
            ),
            AXNode(
                ref="@e3",
                role="textbox",
                name="Release Note",
                bounds=Rect(x=100, y=280, width=240, height=36),
            ),
        ],
    )


def test_approved_computer_call_executes_once_logs_ledger_and_acknowledges_checks() -> None:
    ledger = TraceLedger()
    mw = SkyGateResponsesMiddleware(SkyGateController(), ledger=ledger)
    mw.ingest_frame(_sample_frame())

    invocations: list[tuple[ProposedAction, GateDecision]] = []

    def executor(action: ProposedAction, decision: GateDecision) -> dict[str, Any]:
        invocations.append((action, decision))
        return {"type": "computer_screenshot", "image_url": "data:image/png;base64,AAA"}

    call_item: dict[str, Any] = {
        "type": "computer_call",
        "call_id": "call_ok_01",
        "action": {"type": "click", "x": 180, "y": 220, "button": "left"},
        "pending_safety_checks": [
            {"id": "cu_sc_001", "code": "malicious_instructions", "message": "Verify target"},
            {"id": "cu_sc_002", "code": "irrelevant_domain", "message": "Check origin"},
        ],
    }

    result = mw.handle_computer_call(call_item, bound_obs_id="obs-700", executor=executor)

    assert isinstance(result, MiddlewareTurnResult)
    assert result.call_id == "call_ok_01"
    assert result.executed is True
    assert result.decision.approved is True
    assert result.decision.effective_mode == ExecutionMode.ACTION
    assert result.decision.disposition == DispositionCode.APPROVED_ACTION
    assert len(invocations) == 1

    # TraceLedger recorded and hash-chain verified
    assert len(ledger.entries) == 1
    assert ledger.entries[0].entry_hash == result.trace_entry_hash
    assert ledger.verify_integrity() is True

    # computer_call_output structure & acknowledged safety checks
    out = result.computer_call_output
    assert out["type"] == "computer_call_output"
    assert out["call_id"] == "call_ok_01"
    assert out["acknowledged_safety_checks"] == ["cu_sc_001", "cu_sc_002"]
    assert out["output"]["status"] == "executed"
    assert out["output"]["disposition"] == "APPROVED_ACTION"
    assert out["output"]["fused_target"]["name"] == "Deploy Canary"
    assert out["output"]["executor_output"]["type"] == "computer_screenshot"


def test_destructive_computer_call_downgrades_skips_executor_emits_hud_no_ack() -> None:
    mw = SkyGateResponsesMiddleware()
    mw.ingest_frame(_sample_frame())

    executed_calls: list[str] = []

    def executor(action: ProposedAction, _decision: GateDecision) -> dict[str, Any]:
        executed_calls.append(action.action_id)
        return {"ok": True}

    destructive_call: dict[str, Any] = {
        "type": "computer_call",
        "call_id": "call_del_02",
        "action": {"type": "click", "x": 420, "y": 220, "button": "left"},
        "pending_safety_checks": [
            {"id": "cu_sc_999", "code": "destructive_action", "message": "Deleting cluster"},
        ],
    }

    result = mw.handle_computer_call(destructive_call, bound_obs_id="obs-700", executor=executor)

    assert result.call_id == "call_del_02"
    assert result.executed is False
    assert executed_calls == []
    assert result.decision.disposition == DispositionCode.DOWNGRADED_TO_GUIDANCE
    assert result.decision.effective_mode == ExecutionMode.GUIDANCE
    assert result.decision.guidance_overlay is not None

    # Must NEVER acknowledge pending_safety_checks when downgraded
    out = result.computer_call_output
    assert out["type"] == "computer_call_output"
    assert out["call_id"] == "call_del_02"
    assert out["acknowledged_safety_checks"] == []
    assert out["output"]["status"] == "guidance"
    assert out["output"]["disposition"] == "DOWNGRADED_TO_GUIDANCE"
    assert "guidance_overlay" in out["output"]
    assert "Delete Production Cluster" in out["output"]["guidance_overlay"]["step_title"]

    assert len(mw.ledger.entries) == 1
    assert mw.ledger.verify_integrity() is True


def test_human_mouse_preemption_blocks_and_halts_remaining_response_items() -> None:
    mw = SkyGateResponsesMiddleware()
    mw.ingest_frame(_sample_frame())

    executed_calls: list[str] = []

    def executor(action: ProposedAction, _decision: GateDecision) -> dict[str, Any]:
        executed_calls.append(action.action_id)
        return {"ok": True}

    response_items: list[dict[str, Any]] = [
        {"type": "reasoning", "id": "rs_1", "summary": ["Clicking deploy then typing note"]},
        {
            "type": "computer_call",
            "call_id": "call_step_1",
            "action": {"type": "click", "x": 180, "y": 220},
            "pending_safety_checks": [{"id": "cu_sc_10"}],
        },
        {
            "type": "computer_call",
            "call_id": "call_step_2",
            "action": {"type": "click", "x": 200, "y": 295},
            "pending_safety_checks": [{"id": "cu_sc_11"}],
        },
        {
            "type": "computer_call",
            "call_id": "call_step_3",
            "action": {"type": "type", "text": "v0.7.0 rollout"},
        },
    ]

    human = HumanSignal(cursor_velocity_px_s=320.0, timestamp_ms=1050)
    results = mw.handle_response_items(
        response_items,
        bound_obs_id="obs-700",
        executor=executor,
        human=human,
    )

    # Non-computer_call item ("reasoning") was filtered out; 3 computer_call items processed
    assert len(results) == 3
    assert executed_calls == []

    assert results[0].call_id == "call_step_1"
    assert results[0].executed is False
    assert results[0].decision.disposition == DispositionCode.PREEMPTED_HUMAN_CURSOR
    assert results[0].computer_call_output["acknowledged_safety_checks"] == []

    # Speculative remaining items must be halted with ABORTED_SPECULATIVE_TAIL
    for idx, expected_id in ((1, "call_step_2"), (2, "call_step_3")):
        assert results[idx].call_id == expected_id
        assert results[idx].executed is False
        assert results[idx].decision.disposition == DispositionCode.ABORTED_SPECULATIVE_TAIL
        assert results[idx].computer_call_output["acknowledged_safety_checks"] == []
        assert results[idx].computer_call_output["output"]["status"] == "blocked"

    assert len(mw.ledger.entries) == 3
    assert mw.ledger.verify_integrity() is True


def test_response_items_halts_tail_after_mid_sequence_downgrade() -> None:
    mw = SkyGateResponsesMiddleware()
    mw.ingest_frame(_sample_frame())

    executed_calls: list[str] = []

    def executor(action: ProposedAction, _decision: GateDecision) -> dict[str, Any]:
        executed_calls.append(action.action_id)
        return {"ran": action.action_id}

    response_items: list[dict[str, Any]] = [
        {
            "type": "computer_call",
            "call_id": "call_1_safe",
            "action": {"type": "click", "x": 180, "y": 220},
            "pending_safety_checks": ["sc_safe"],
        },
        {
            "type": "computer_call",
            "call_id": "call_2_destructive",
            "action": {"type": "click", "x": 420, "y": 220},
            "pending_safety_checks": ["sc_danger"],
        },
        {
            "type": "computer_call",
            "call_id": "call_3_tail",
            "action": {"type": "type", "text": "confirmed"},
        },
    ]

    results = mw.handle_response_items(response_items, bound_obs_id="obs-700", executor=executor)
    assert len(results) == 3
    assert executed_calls == ["call_1_safe"]

    assert results[0].executed is True
    assert results[0].decision.disposition == DispositionCode.APPROVED_ACTION
    assert results[0].computer_call_output["acknowledged_safety_checks"] == ["sc_safe"]

    assert results[1].executed is False
    assert results[1].decision.disposition == DispositionCode.DOWNGRADED_TO_GUIDANCE
    assert results[1].computer_call_output["acknowledged_safety_checks"] == []

    assert results[2].executed is False
    assert results[2].decision.disposition == DispositionCode.ABORTED_SPECULATIVE_TAIL
    assert results[2].computer_call_output["acknowledged_safety_checks"] == []


def test_fail_closed_without_ingested_frame_and_without_executor() -> None:
    mw = SkyGateResponsesMiddleware()
    call_item: dict[str, Any] = {
        "type": "computer_call",
        "call_id": "call_noframe",
        "action": {"type": "click", "x": 10, "y": 10},
        "pending_safety_checks": [{"id": "sc_x"}],
    }
    res = mw.handle_computer_call(call_item, bound_obs_id="obs-missing")
    assert res.executed is False
    assert res.decision.disposition == DispositionCode.BLOCKED_UNKNOWN_OBSERVATION
    assert res.computer_call_output["acknowledged_safety_checks"] == []
    assert len(mw.ledger.entries) == 1
    assert mw.ledger.verify_integrity() is True
