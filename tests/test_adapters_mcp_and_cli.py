"""Tests for cross-protocol adapters (OpenAI, Vercel, NOCA, UI-TARS), MCP server, and CLI."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from skygate import (
    ActionKind,
    DispositionCode,
    SkyGateMCPServer,
    from_nvidia_noca_envelope,
    from_openai_computer_call,
    from_uitars_prediction,
    from_vercel_agent_snapshot,
    from_vercel_ref_command,
)
from skygate.cli import main


class TestAdapters:
    def test_openai_computer_call_variants(self) -> None:
        click = from_openai_computer_call(
            {"call_id": "c1", "action": {"type": "click", "button": "right", "x": 120, "y": 240}},
            bound_obs_id="obs-1",
        )
        assert click.kind == ActionKind.RIGHT_CLICK
        assert (click.x, click.y) == (120, 240)

        drag = from_openai_computer_call(
            {
                "call_id": "c2",
                "action": {"type": "drag", "path": [{"x": 10, "y": 20}, {"x": 300, "y": 400}]},
            },
            bound_obs_id="obs-1",
        )
        assert drag.kind == ActionKind.DRAG
        assert (drag.x, drag.y, drag.end_x, drag.end_y) == (10, 20, 300, 400)

    def test_vercel_and_noca_and_uitars_adapters(self) -> None:
        frame = from_vercel_agent_snapshot(
            {
                "snapshot_id": "v1",
                "app": "Chrome",
                "title": "Dashboard",
                "origin": "https://vercel.com",
                "nodes": [
                    {
                        "ref": "@e1",
                        "role": "button",
                        "name": "Build",
                        "bounds": {"x": 50, "y": 60, "w": 100, "h": 30},
                    }
                ],
            },
            timestamp_ms=1000,
        )
        assert frame.obs_id == "v1"
        assert frame.ax_nodes[0].ref.startswith("@s")

        v_cmd = from_vercel_ref_command(
            {"snapshot_id": "v1", "command": "fill", "ref": "@e1", "text": "hello", "stdin": True}
        )
        assert v_cmd.kind == ActionKind.TYPE
        assert v_cmd.via_stdin is True

        noca = from_nvidia_noca_envelope(
            {
                "proposal_id": "n1",
                "observation_id": "v1",
                "operation": "click",
                "coordinates": {"x": 80, "y": 70},
            }
        )
        assert noca.bound_obs_id == "v1" and noca.x == 80

        u_click = from_uitars_prediction(
            "click(start_box='(500,250)')", "v1", viewport_width=1000, viewport_height=800
        )
        assert (u_click.x, u_click.y) == (500, 200)
        u_hot = from_uitars_prediction("hotkey(key='cmd k')", "v1")
        assert u_hot.keys == ("cmd", "k")
        u_scroll = from_uitars_prediction(
            "scroll(start_box='(500,500)', direction='up')",
            "v1",
            viewport_width=1000,
            viewport_height=1000,
        )
        assert u_scroll.scroll_y == -400


class TestMCPServerAndCLI:
    def test_mcp_jsonrpc_lifecycle_and_tools(self) -> None:
        server = SkyGateMCPServer()

        init_resp = server.handle_request(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
        )
        assert init_resp is not None
        assert init_resp["result"]["serverInfo"]["name"] == "skygate"
        assert (
            server.handle_request({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
        )

        list_resp = server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        assert list_resp is not None
        assert len(list_resp["result"]["tools"]) == 5

        ingest_resp = server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "skygate_ingest_frame",
                    "arguments": {
                        "frame": {
                            "obs_id": "mcp-1",
                            "timestamp_ms": 1000,
                            "app_name": "Chrome",
                            "ax_nodes": [
                                {
                                    "ref": "@e1",
                                    "role": "button",
                                    "name": "Run Tests",
                                    "bounds": {"x": 100, "y": 100, "width": 120, "height": 36},
                                }
                            ],
                        }
                    },
                },
            }
        )
        assert ingest_resp is not None and ingest_resp["result"]["isError"] is False

        eval_resp = server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "skygate_evaluate_action",
                    "arguments": {
                        "action": {
                            "action_id": "mcp-a1",
                            "bound_obs_id": "mcp-1",
                            "kind": "click",
                            "target_ref": "@e1",
                        }
                    },
                },
            }
        )
        assert eval_resp is not None
        payload = json.loads(eval_resp["result"]["content"][0]["text"])
        assert payload["disposition"] == DispositionCode.APPROVED_ACTION.value

        bench_resp = server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "skygate_run_benchmark", "arguments": {}},
            }
        )
        assert bench_resp is not None
        bench_data = json.loads(bench_resp["result"]["content"][0]["text"])
        assert bench_data["accuracy"] == 1.0

    def test_cli_commands(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["demo"]) == 0
        demo_out = capsys.readouterr().out
        assert "DOWNGRADED_TO_GUIDANCE" in demo_out
        assert "ABORTED_SPECULATIVE_TAIL" in demo_out

        assert main(["benchmark", "--format", "markdown", "--min-accuracy", "1.0"]) == 0
        assert "SkyGate Streaming CUA Benchmark Report" in capsys.readouterr().out

        svg_path = tmp_path / "overlay.svg"
        assert main(["guidance", "--output", str(svg_path)]) == 0
        assert svg_path.read_text(encoding="utf-8").startswith("<svg ")

        # CLI audit subcommand (valid + tampered trace)
        from skygate import (
            ActionKind,
            AXNode,
            ProposedAction,
            Rect,
            SkyGateController,
            TraceLedger,
            build_observation_frame,
        )

        ctrl = SkyGateController()
        frame = build_observation_frame(
            obs_id="cli-aud-1",
            timestamp_ms=1000,
            app_name="Chrome",
            ax_nodes=[
                AXNode(
                    ref="@e1",
                    role="button",
                    name="Deploy",
                    bounds=Rect(x=10, y=10, width=80, height=30),
                )
            ],
        )
        ctrl.ingest_frame(frame)
        act = ProposedAction(
            action_id="cli-a1",
            bound_obs_id="cli-aud-1",
            kind=ActionKind.CLICK,
            target_ref=frame.ax_nodes[0].ref,
        )
        ledger = TraceLedger()
        ledger.record(frame, act, ctrl.evaluate(act))
        trace_file = tmp_path / "trace.jsonl"
        trace_file.write_text(ledger.to_jsonl(), encoding="utf-8")

        assert main(["audit", str(trace_file)]) == 0
        assert "PASS" in capsys.readouterr().out

        assert main(["audit", str(trace_file), "--markdown"]) == 0
        assert "## SkyGate Trajectory Audit Report" in capsys.readouterr().out

        assert main(["audit", str(trace_file), "--json"]) == 0
        audit_json = json.loads(capsys.readouterr().out)
        assert audit_json["passed"] is True
        assert audit_json["chain_valid"] is True

        # Tampered trace exits 1
        bad_file = tmp_path / "bad.jsonl"
        bad_file.write_text('{"seq": 0}\n', encoding="utf-8")
        assert main(["audit", str(bad_file), "--markdown"]) == 1
        assert "**FAIL**" in capsys.readouterr().out
