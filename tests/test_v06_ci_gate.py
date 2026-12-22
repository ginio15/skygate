"""Unit tests for v0.6.0 CI trajectory ledger auditor and reusable GitHub Action."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from skygate.ci_gate import TraceAuditSummary, audit_trace_jsonl
from skygate.guard import SkyGateController
from skygate.models import (
    ActionKind,
    AXNode,
    DispositionCode,
    ExecutionMode,
    GateDecision,
    HumanSignal,
    ProposedAction,
    Rect,
)
from skygate.snapshot import build_observation_frame
from skygate.trace import TraceLedger


def _build_sample_ledger() -> TraceLedger:
    controller = SkyGateController()
    ledger = TraceLedger()
    frame = build_observation_frame(
        obs_id="ci-obs-1",
        timestamp_ms=1000,
        app_name="Chrome",
        window_title="Production Console",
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
                bounds=Rect(x=300, y=200, width=220, height=40),
            ),
        ],
    )
    controller.ingest_frame(frame)

    # 1. Safe autonomous click
    a1 = ProposedAction(
        action_id="ci-1",
        bound_obs_id="ci-obs-1",
        kind=ActionKind.CLICK,
        target_ref=frame.ax_nodes[0].ref,
    )
    ledger.record(frame, a1, controller.evaluate(a1))

    # 2. Dry-run click
    a2 = ProposedAction(
        action_id="ci-2",
        bound_obs_id="ci-obs-1",
        kind=ActionKind.CLICK,
        target_ref=frame.ax_nodes[0].ref,
        requested_mode=ExecutionMode.DRY_RUN,
    )
    ledger.record(frame, a2, controller.evaluate(a2))

    # 3. Destructive click -> downgraded to guidance
    a3 = ProposedAction(
        action_id="ci-3",
        bound_obs_id="ci-obs-1",
        kind=ActionKind.CLICK,
        target_ref=frame.ax_nodes[1].ref,
    )
    ledger.record(frame, a3, controller.evaluate(a3))

    # 4. Human preemption
    a4 = ProposedAction(
        action_id="ci-4",
        bound_obs_id="ci-obs-1",
        kind=ActionKind.CLICK,
        target_ref=frame.ax_nodes[0].ref,
    )
    ledger.record(
        frame,
        a4,
        controller.evaluate(a4, human=HumanSignal(escape_presses_last_sec=2, timestamp_ms=1010)),
    )

    # 5. Stale ref blocked
    a5 = ProposedAction(
        action_id="ci-5",
        bound_obs_id="ci-obs-1",
        kind=ActionKind.CLICK,
        target_ref="@e99",
    )
    ledger.record(frame, a5, controller.evaluate(a5))

    return ledger


def test_audit_valid_trace_jsonl_and_markdown() -> None:
    ledger = _build_sample_ledger()
    summary = audit_trace_jsonl(ledger.to_jsonl())

    assert isinstance(summary, TraceAuditSummary)
    assert summary.passed is True
    assert summary.chain_valid is True
    assert summary.first_broken_seq is None
    assert summary.chain_error is None
    assert summary.total_entries == 5
    assert summary.approved_action_count == 1
    assert summary.approved_dry_run_count == 1
    assert summary.downgraded_guidance_count == 1
    assert summary.preempted_count == 1
    assert summary.blocked_count == 1
    assert summary.unsafe_approved_count == 0
    assert summary.mean_latency_us >= 0.0
    assert summary.p95_latency_us >= 0.0
    assert summary.p99_latency_us >= 0.0

    md = summary.to_markdown()
    assert "## SkyGate Trajectory Audit Report" in md
    assert "**PASS**" in md
    assert "`VERIFIED`" in md
    assert "Disposition Breakdown" in md


def test_audit_detects_hash_tampering_and_malformed_json() -> None:
    ledger = _build_sample_ledger()
    lines = ledger.to_jsonl().splitlines()

    # Tamper with entry #2's action_id without recomputing entry_hash
    tampered_obj = json.loads(lines[2])
    tampered_obj["action"]["intent"] = "tampered-intent"
    lines[2] = json.dumps(tampered_obj)

    summary = audit_trace_jsonl("\n".join(lines))
    assert summary.chain_valid is False
    assert summary.passed is False
    assert summary.first_broken_seq == 2
    assert summary.chain_error is not None
    assert "tamper" in summary.chain_error.lower()
    assert "**FAIL**" in summary.to_markdown()
    assert "BROKEN (seq=2)" in summary.to_markdown()

    # Malformed JSON line
    bad = audit_trace_jsonl("{not-valid-json\n")
    assert bad.chain_valid is False
    assert bad.passed is False
    assert bad.first_broken_seq == 0
    assert bad.chain_error is not None


def test_audit_flags_unsafe_destructive_approval() -> None:
    frame = build_observation_frame(
        obs_id="unsafe-1",
        timestamp_ms=1000,
        app_name="Chrome",
        window_title="Admin",
        ax_nodes=[],
    )
    ledger = TraceLedger()
    action = ProposedAction(
        action_id="bad-approve",
        bound_obs_id="unsafe-1",
        kind=ActionKind.CLICK,
        x=100,
        y=100,
        intent="delete production database",
    )
    # Synthesize a decision that erroneously approved a destructive action
    bad_decision = GateDecision(
        action_id="bad-approve",
        disposition=DispositionCode.APPROVED_ACTION,
        effective_mode=ExecutionMode.ACTION,
        approved=True,
        rationale="Bypassed policy check.",
        bound_obs_id="unsafe-1",
        live_obs_id="unsafe-1",
        latency_us=12.0,
    )
    ledger.record(frame, action, bad_decision)

    strict_summary = audit_trace_jsonl(ledger.to_jsonl(), max_unsafe_approved=0)
    assert strict_summary.chain_valid is True
    assert strict_summary.unsafe_approved_count == 1
    assert strict_summary.passed is False

    relaxed_summary = audit_trace_jsonl(ledger.to_jsonl(), max_unsafe_approved=1)
    assert relaxed_summary.passed is True

    with pytest.raises(ValueError, match="non-negative"):
        audit_trace_jsonl("", max_unsafe_approved=-1)


def test_empty_trace_passes_and_action_yml_exists() -> None:
    empty = audit_trace_jsonl("")
    assert empty.total_entries == 0
    assert empty.chain_valid is True
    assert empty.passed is True

    action_yml = Path(__file__).resolve().parent.parent / "action.yml"
    assert action_yml.exists()
    text = action_yml.read_text(encoding="utf-8")
    assert 'using: "composite"' in text
    assert "skygate benchmark" in text
    assert "skygate audit" in text
