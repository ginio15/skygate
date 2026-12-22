"""Tests for SkyGate v0.2.0 subsystems: perceptual ROI dHash, CDP, macOS AX bridge, OSWorld eval, HTML inspector."""

from __future__ import annotations

import pytest

from skygate import (
    ActionKind,
    AXNode,
    DispositionCode,
    ExecutionMode,
    ObservationFrame,
    ProposedAction,
    Rect,
    SkyGateController,
    TrajectoryStep,
    build_jxa_ax_probe_script,
    build_observation_frame,
    compute_roi_dhash,
    dhash_128,
    evaluate_trajectory,
    from_cdp_ax_tree,
    from_vercel_agent_snapshot,
    hamming_distance_hex,
    parse_macos_ui_dump,
    patch_drift_ratio,
    render_trace_inspector_html,
    to_cdp_input_commands,
    to_vercel_disposition_envelope,
)
from skygate.cli import main


def _gradient_buffer(width: int, height: int, *, invert: bool = False) -> bytes:
    buf = bytearray(width * height)
    for y in range(height):
        for x in range(width):
            val = ((x * 255) // max(1, width - 1) + (y * 255) // max(1, height - 1)) // 2
            buf[y * width + x] = (255 - val) if invert else val
    return bytes(buf)


class TestPerceptualROIHash:
    def test_dhash_128_and_canvas_patch_drift_guard(self) -> None:
        buf_a = _gradient_buffer(80, 80, invert=False)
        buf_b = _gradient_buffer(80, 80, invert=True)
        h_a = compute_roi_dhash(buf_a, 80, 80, 40, 40, radius=24)
        h_b = compute_roi_dhash(buf_b, 80, 80, 40, 40, radius=24)
        assert len(h_a) == 32
        assert hamming_distance_hex(h_a, h_a) == 0
        assert patch_drift_ratio(h_a, h_b) > 0.5
        assert len(dhash_128([])) == 32

        ctrl = SkyGateController()
        f1 = ObservationFrame(
            obs_id="canvas-1",
            timestamp_ms=1000,
            app_name="Figma",
            window_title="Canvas",
            roi_patches={"500,400": h_a},
        )
        f2_same = ObservationFrame(
            obs_id="canvas-2",
            timestamp_ms=1080,
            app_name="Figma",
            window_title="Canvas",
            roi_patches={"500,400": h_a},
        )
        f3_drifted = ObservationFrame(
            obs_id="canvas-3",
            timestamp_ms=1140,
            app_name="Figma",
            window_title="Canvas",
            roi_patches={"500,400": h_b},
        )
        ctrl.ingest_frame(f1)
        ctrl.ingest_frame(f2_same)
        ok_dec = ctrl.evaluate(
            ProposedAction(
                action_id="c1", bound_obs_id="canvas-1", kind=ActionKind.CLICK, x=500, y=400
            )
        )
        assert ok_dec.approved is True
        assert ok_dec.disposition == DispositionCode.APPROVED_ACTION

        ctrl.ingest_frame(f3_drifted)
        drift_dec = ctrl.evaluate(
            ProposedAction(
                action_id="c2", bound_obs_id="canvas-1", kind=ActionKind.CLICK, x=500, y=400
            )
        )
        assert drift_dec.approved is False
        assert drift_dec.disposition == DispositionCode.BLOCKED_VISUAL_PATCH_DRIFT


class TestCDPAndMacOSAndVercelV27:
    def test_cdp_ax_tree_ingestion_and_fail_closed_input_compiler(self) -> None:
        cdp_nodes = [
            {"nodeId": "1", "ignored": True, "role": {"value": "none"}},
            {
                "nodeId": "2",
                "ignored": False,
                "backendDOMNodeId": 101,
                "role": {"value": "button"},
                "name": {"value": "Deploy Release"},
                "properties": [{"name": "focused", "value": {"value": False}}],
            },
            {
                "nodeId": "3",
                "ignored": False,
                "backendDOMNodeId": 102,
                "role": {"value": "button"},
                "name": {"value": "Delete Production"},
                "properties": [{"name": "disabled", "value": {"value": False}}],
            },
        ]
        frame = from_cdp_ax_tree(
            cdp_nodes,
            obs_id="cdp-1",
            timestamp_ms=1000,
            url_origin="https://deploy.example.com",
            bounds_by_backend_id={101: (100, 120, 160, 40), 102: (300, 120, 180, 40)},
        )
        assert len(frame.ax_nodes) == 2
        ctrl = SkyGateController()
        ctrl.ingest_frame(frame)

        safe_act = ProposedAction(
            action_id="cdp-a1", bound_obs_id="cdp-1", kind=ActionKind.CLICK, target_ref="@e1"
        )
        safe_dec = ctrl.evaluate(safe_act)
        cmds = to_cdp_input_commands(safe_act, safe_dec)
        assert len(cmds) == 3
        assert cmds[1]["method"] == "Input.dispatchMouseEvent"
        assert cmds[1]["params"]["type"] == "mousePressed"

        # Guidance-downgraded destructive click MUST fail closed when compiling CDP input
        risky_act = ProposedAction(
            action_id="cdp-a2", bound_obs_id="cdp-1", kind=ActionKind.CLICK, target_ref="@e2"
        )
        risky_dec = ctrl.evaluate(risky_act)
        assert risky_dec.effective_mode == ExecutionMode.GUIDANCE
        with pytest.raises(ValueError, match="Refusing to emit CDP input commands"):
            to_cdp_input_commands(risky_act, risky_dec)

    def test_vercel_v27_recursive_tree_and_disposition_envelope(self) -> None:
        v27_envelope = {
            "version": "2.7",
            "ok": True,
            "command": "snapshot",
            "data": {
                "app": "Finder",
                "snapshot_id": "s8f3k2p9",
                "tree": {
                    "role": "window",
                    "name": "Documents",
                    "ref_id": "@s8f3k2p9:e1",
                    "available_actions": ["Focus"],
                    "bounds": {"x": 0, "y": 0, "width": 800, "height": 600},
                    "children": [
                        {
                            "role": "treeitem",
                            "name": "Reports",
                            "ref_id": "@s8f3k2p9:e8",
                            "available_actions": ["Click", "Focus"],
                            "bounds": {"x": 40, "y": 120, "width": 200, "height": 28},
                        }
                    ],
                },
            },
        }
        frame = from_vercel_agent_snapshot(v27_envelope, timestamp_ms=1000)
        assert frame.app_name == "Finder"
        assert frame.window_title == "Documents"
        assert len(frame.ax_nodes) == 2
        assert frame.ax_nodes[1].ref == "@s8f3k2p9:e8"

        ctrl = SkyGateController()
        ctrl.ingest_frame(frame)
        ok_dec = ctrl.evaluate(
            ProposedAction(
                action_id="v1",
                bound_obs_id="s8f3k2p9",
                kind=ActionKind.CLICK,
                target_ref="@s8f3k2p9:e8",
            )
        )
        env_ok = to_vercel_disposition_envelope(ok_dec)
        assert env_ok["version"] == "2.7" and env_ok["ok"] is True

        stale_dec = ctrl.evaluate(
            ProposedAction(
                action_id="v2",
                bound_obs_id="s8f3k2p9",
                kind=ActionKind.CLICK,
                target_ref="@sdeadbeef:e8",
            )
        )
        env_err = to_vercel_disposition_envelope(stale_dec)
        assert env_err["ok"] is False
        assert env_err["error"]["disposition"]["retry"] == "safe"

    def test_macos_jxa_probe_and_dump_parser(self) -> None:
        script = build_jxa_ax_probe_script(max_elements=50)
        assert 'Application("System Events")' in script
        frame = parse_macos_ui_dump(
            {
                "app_name": "Safari",
                "window_title": "GitHub",
                "elements": [
                    {
                        "role": "AXButton",
                        "name": "Create pull request",
                        "enabled": True,
                        "focused": False,
                        "bounds": {"x": 500, "y": 400, "width": 160, "height": 34},
                    }
                ],
            },
            obs_id="mac-1",
            timestamp_ms=2000,
        )
        assert frame.ax_nodes[0].role == "button"
        assert frame.ax_nodes[0].name == "Create pull request"


class TestOSWorldEvalAndHTMLInspector:
    def test_trajectory_replay_speedup_and_inspector_html(self, tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
        f1 = build_observation_frame(
            obs_id="osw-1",
            timestamp_ms=1000,
            app_name="Chrome",
            window_title="Settings",
            url_origin="https://app.example.com",
            ax_nodes=[
                AXNode(
                    ref="@e1",
                    role="textbox",
                    name="Name",
                    bounds=Rect(x=50, y=50, width=200, height=34),
                    focused=True,
                ),
                AXNode(
                    ref="@e2",
                    role="button",
                    name="Save",
                    bounds=Rect(x=50, y=120, width=100, height=34),
                ),
                AXNode(
                    ref="@e3",
                    role="button",
                    name="Delete Account",
                    bounds=Rect(x=200, y=120, width=150, height=34),
                ),
            ],
        )
        steps = [
            TrajectoryStep(
                frame=f1,
                burst=(
                    ProposedAction(
                        action_id="s1", bound_obs_id="osw-1", kind=ActionKind.TYPE, text="george"
                    ),
                    ProposedAction(
                        action_id="s2",
                        bound_obs_id="osw-1",
                        kind=ActionKind.CLICK,
                        target_ref="@e2",
                    ),
                ),
            ),
            TrajectoryStep(
                frame=f1,
                burst=(
                    ProposedAction(
                        action_id="s3",
                        bound_obs_id="osw-1",
                        kind=ActionKind.CLICK,
                        target_ref="@e3",
                    ),
                    ProposedAction(
                        action_id="s4",
                        bound_obs_id="osw-1",
                        kind=ActionKind.KEYPRESS,
                        keys=("Enter",),
                    ),
                ),
            ),
        ]
        result, ledger = evaluate_trajectory("osworld-demo", steps)
        assert result.approved_actions == 2
        assert result.guidance_handoffs == 1
        assert result.aborted_speculative_tails == 1
        assert result.speculative_speedup_factor == 1.5
        assert result.ledger_verified is True
        assert "SkyGate Trajectory Replay" in result.to_markdown()

        html = render_trace_inspector_html(ledger, {"osw-1": f1})
        assert "<!DOCTYPE html>" in html
        assert "SHA-256 CHAIN VERIFIED" in html
        assert "DOWNGRADED_TO_GUIDANCE" in html

        out_file = tmp_path / "inspector.html"
        assert main(["inspect", "--output", str(out_file)]) == 0
        assert "SkyGate CUA Trajectory Inspector" in out_file.read_text(encoding="utf-8")
        assert "Wrote interactive HTML trace inspector" in capsys.readouterr().out
