"""Tests for Skydive-style SVG guidance rendering, speculative NDJSON streaming, and TraceLedger."""

from __future__ import annotations

import json

import pytest

from skygate import (
    ActionKind,
    AXNode,
    DispositionCode,
    ProposedAction,
    Rect,
    SkyGateController,
    StreamingActionPipe,
    TraceLedger,
    build_observation_frame,
    render_guidance_svg,
)


class TestGuidanceAndStream:
    def test_svg_hud_rendering_and_json_export(self) -> None:
        ctrl = SkyGateController()
        frame = build_observation_frame(
            obs_id="f1",
            timestamp_ms=1000,
            app_name="Chrome",
            ax_nodes=[
                AXNode(
                    ref="@e1",
                    role="button",
                    name="Transfer & Wire",
                    bounds=Rect(x=200, y=300, width=180, height=40),
                )
            ],
        )
        ctrl.ingest_frame(frame)
        decision = ctrl.evaluate(
            ProposedAction(
                action_id="g1",
                bound_obs_id="f1",
                kind=ActionKind.CLICK,
                target_ref="@e1",
                intent="wire funds",
            )
        )
        assert decision.guidance_overlay is not None
        hud = decision.guidance_overlay.to_hud_json()
        assert hud["badge_label"] == "GUIDANCE MODE"
        svg = render_guidance_svg(decision.guidance_overlay, width=1280, height=800)
        assert svg.startswith("<svg ")
        assert "Transfer &amp; Wire" in svg
        assert 'id="skygate-spotlight"' in svg

    def test_ndjson_speculative_burst_tail_cancellation(self) -> None:
        ctrl = SkyGateController()
        f1 = build_observation_frame(
            obs_id="f1",
            timestamp_ms=1000,
            app_name="Chrome",
            ax_nodes=[
                AXNode(
                    ref="@e1",
                    role="button",
                    name="Deploy",
                    bounds=Rect(x=100, y=200, width=120, height=40),
                ),
                AXNode(
                    ref="@e2",
                    role="button",
                    name="Delete",
                    bounds=Rect(x=260, y=200, width=120, height=40),
                ),
            ],
        )
        ctrl.ingest_frame(f1)
        pipe = StreamingActionPipe(ctrl)

        ndjson = "\n".join(
            [
                json.dumps(
                    {"action_id": "s1", "bound_obs_id": "f1", "kind": "click", "target_ref": "@e1"}
                ),
                json.dumps(
                    {"action_id": "s2", "bound_obs_id": "f1", "kind": "click", "target_ref": "@e2"}
                ),
                json.dumps(
                    {"action_id": "s3", "bound_obs_id": "f1", "kind": "keypress", "keys": ["Enter"]}
                ),
            ]
        )
        batch = pipe.process_ndjson_burst(ndjson)
        assert batch.executed_count == 1
        assert batch.guidance_count == 1
        assert batch.aborted_tail_count == 1
        assert [d.disposition for d in batch.decisions] == [
            DispositionCode.APPROVED_ACTION,
            DispositionCode.DOWNGRADED_TO_GUIDANCE,
            DispositionCode.ABORTED_SPECULATIVE_TAIL,
        ]

        with pytest.raises(ValueError, match="Invalid NDJSON"):
            pipe.process_ndjson_burst("{not-valid-json")

    def test_trace_ledger_hash_chain_and_tamper_detection(self) -> None:
        ctrl = SkyGateController()
        frame = build_observation_frame(
            obs_id="f1",
            timestamp_ms=1000,
            app_name="Chrome",
            ax_nodes=[
                AXNode(
                    ref="@e1",
                    role="button",
                    name="Open",
                    bounds=Rect(x=10, y=10, width=80, height=30),
                )
            ],
        )
        ctrl.ingest_frame(frame)
        ledger = TraceLedger()
        for idx in range(3):
            act = ProposedAction(
                action_id=f"t{idx}", bound_obs_id="f1", kind=ActionKind.CLICK, target_ref="@e1"
            )
            dec = ctrl.evaluate(act)
            ledger.record(frame, act, dec)

        assert ledger.verify_integrity() is True
        lines = ledger.to_jsonl().strip().splitlines()
        assert len(lines) == 3

        # Tamper with an entry hash and confirm integrity check fails
        tampered = ledger.entries[1].model_copy(update={"entry_hash": "f" * 64})
        ledger._entries[1] = tampered
        assert ledger.verify_integrity() is False
