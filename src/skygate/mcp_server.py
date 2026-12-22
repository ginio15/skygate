"""Zero-dependency stdio JSON-RPC 2.0 Model Context Protocol (MCP) server for SkyGate."""

from __future__ import annotations

import json
import sys
from typing import Any

from skygate.bench_data import run_cua_benchmark
from skygate.guard import SkyGateController
from skygate.guidance import render_guidance_svg
from skygate.models import GuidanceOverlay, HumanSignal, ObservationFrame, ProposedAction
from skygate.stream import StreamingActionPipe

MCP_PROTOCOL_VERSION = "2024-11-05"

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "skygate_ingest_frame",
        "description": "Ingest a live desktop or browser ObservationFrame (AX nodes + window/origin metadata) into SkyGate's OCC buffer.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "frame": {"type": "object", "description": "ObservationFrame JSON payload."}
            },
            "required": ["frame"],
        },
    },
    {
        "name": "skygate_evaluate_action",
        "description": "Evaluate an observation-bound ProposedAction against live state, human preemption signals, and dual-mode policy.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "object", "description": "ProposedAction JSON payload."},
                "human": {"type": "object", "description": "Optional HumanSignal telemetry."},
            },
            "required": ["action"],
        },
    },
    {
        "name": "skygate_evaluate_burst",
        "description": "Evaluate a speculative streaming burst of ProposedActions with fail-fast tail cancellation.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "actions": {
                    "type": "array",
                    "items": {"type": "object"},
                    "description": "Ordered list of ProposedAction JSON objects.",
                },
                "human": {"type": "object", "description": "Optional HumanSignal telemetry."},
            },
            "required": ["actions"],
        },
    },
    {
        "name": "skygate_render_guidance_svg",
        "description": "Render a standalone Skydive-style Guidance Mode SVG HUD overlay from a GuidanceOverlay payload.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "overlay": {"type": "object", "description": "GuidanceOverlay JSON payload."},
                "width": {"type": "integer", "default": 1280},
                "height": {"type": "integer", "default": 800},
            },
            "required": ["overlay"],
        },
    },
    {
        "name": "skygate_run_benchmark",
        "description": "Execute SkyGate's bundled 36-scenario streaming CUA safety & latency benchmark.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


class SkyGateMCPServer:
    """Stateful MCP JSON-RPC 2.0 handler wrapping a SkyGateController."""

    def __init__(self, controller: SkyGateController | None = None) -> None:
        self.controller = controller or SkyGateController()
        self.pipe = StreamingActionPipe(self.controller)

    def handle_request(self, req: dict[str, Any]) -> dict[str, Any] | None:
        """Process a single JSON-RPC 2.0 request dict and return the response dict (or None for notifications)."""
        req_id = req.get("id")
        method = req.get("method", "")
        params = req.get("params") or {}

        if method == "notifications/initialized":
            return None

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "skygate", "version": "0.1.0"},
                },
            }

        if method == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": TOOL_DEFINITIONS},
            }

        if method == "tools/call":
            tool_name = params.get("name", "")
            args = params.get("arguments") or {}
            try:
                content_text = self._dispatch_tool(tool_name, args)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": content_text}],
                        "isError": False,
                    },
                }
            except Exception as exc:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": f"Error: {exc}"}],
                        "isError": True,
                    },
                }

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }

    def _dispatch_tool(self, name: str, args: dict[str, Any]) -> str:
        if name == "skygate_ingest_frame":
            frame = ObservationFrame.model_validate(args["frame"])
            stored = self.controller.ingest_frame(frame)
            return json.dumps(
                {
                    "obs_id": stored.obs_id,
                    "state_digest": stored.state_digest,
                    "ax_node_count": len(stored.ax_nodes),
                },
                indent=2,
            )

        if name == "skygate_evaluate_action":
            action = ProposedAction.model_validate(args["action"])
            human = HumanSignal.model_validate(args["human"]) if args.get("human") else None
            decision = self.controller.evaluate(action, human=human)
            return decision.model_dump_json(indent=2)

        if name == "skygate_evaluate_burst":
            actions = [ProposedAction.model_validate(a) for a in args["actions"]]
            human = HumanSignal.model_validate(args["human"]) if args.get("human") else None
            result = self.pipe.process_burst(actions, human=human)
            return result.model_dump_json(indent=2)

        if name == "skygate_render_guidance_svg":
            overlay = GuidanceOverlay.model_validate(args["overlay"])
            return render_guidance_svg(
                overlay,
                width=int(args.get("width", 1280)),
                height=int(args.get("height", 800)),
            )

        if name == "skygate_run_benchmark":
            report = run_cua_benchmark()
            return report.model_dump_json(indent=2)

        raise ValueError(f"Unknown SkyGate MCP tool: {name}")


def run_stdio_server() -> int:
    """Run the line-delimited JSON-RPC 2.0 MCP server over stdin/stdout."""
    server = SkyGateMCPServer()
    for line in sys.stdin:
        stripped = line.strip()
        if not stripped:
            continue
        try:
            req = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        response = server.handle_request(req)
        if response is not None:
            sys.stdout.write(json.dumps(response) + "\n")
            sys.stdout.flush()
    return 0
