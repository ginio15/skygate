"""Protocol adapters for OpenAI CUA/Skydive, Vercel agent-desktop/agent-browser, NVIDIA NOCA, and UI-TARS/Holo1.5."""

from __future__ import annotations

import re
from typing import Any

from skygate.models import (
    ActionKind,
    AXNode,
    DispositionCode,
    ExecutionMode,
    GateDecision,
    ObservationFrame,
    ProposedAction,
    Rect,
)
from skygate.snapshot import build_observation_frame

_UITARS_BOX_RE = re.compile(r"\(\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*\)")
_UITARS_QUOTED_RE = re.compile(r"(?:content|key)\s*=\s*['\"]([^'\"]*)['\"]")
_UITARS_DIR_RE = re.compile(r"direction\s*=\s*['\"](up|down|left|right)['\"]", re.IGNORECASE)


def from_openai_computer_call(
    call_payload: dict[str, Any],
    bound_obs_id: str,
    *,
    confidence: float = 0.92,
    intent: str = "",
) -> ProposedAction:
    """Translate an OpenAI Responses API ``computer_call`` object into an observation-bound ProposedAction."""
    action_data: dict[str, Any] = call_payload.get("action", call_payload)
    action_id = str(call_payload.get("call_id") or call_payload.get("id") or "openai-call")
    raw_type = str(action_data.get("type", "click")).lower()

    kind_map: dict[str, ActionKind] = {
        "click": ActionKind.CLICK,
        "double_click": ActionKind.DOUBLE_CLICK,
        "move": ActionKind.MOVE,
        "type": ActionKind.TYPE,
        "keypress": ActionKind.KEYPRESS,
        "scroll": ActionKind.SCROLL,
        "drag": ActionKind.DRAG,
        "wait": ActionKind.WAIT,
    }
    kind = kind_map.get(raw_type, ActionKind.CLICK)
    if raw_type == "click" and str(action_data.get("button", "left")).lower() == "right":
        kind = ActionKind.RIGHT_CLICK

    x = action_data.get("x")
    y = action_data.get("y")
    end_x = None
    end_y = None
    path = action_data.get("path")
    if isinstance(path, list) and len(path) >= 2:
        x = path[0].get("x")
        y = path[0].get("y")
        end_x = path[-1].get("x")
        end_y = path[-1].get("y")

    keys = tuple(str(k) for k in action_data.get("keys", ()))
    return ProposedAction(
        action_id=action_id,
        bound_obs_id=bound_obs_id,
        kind=kind,
        x=int(x) if x is not None else None,
        y=int(y) if y is not None else None,
        end_x=int(end_x) if end_x is not None else None,
        end_y=int(end_y) if end_y is not None else None,
        text=str(action_data["text"])
        if "text" in action_data and action_data["text"] is not None
        else None,
        keys=keys,
        scroll_x=int(action_data.get("scroll_x", 0)),
        scroll_y=int(action_data.get("scroll_y", 0)),
        confidence=confidence,
        intent=intent or f"openai:{raw_type}",
    )


def _flatten_vercel_tree(tree: dict[str, Any], out: list[dict[str, Any]]) -> None:
    """Recursively flatten a vercel-labs/agent-desktop v2.7 ``data.tree`` hierarchy."""
    out.append(tree)
    for child in tree.get("children") or ():
        if isinstance(child, dict):
            _flatten_vercel_tree(child, out)


def from_vercel_agent_snapshot(
    envelope: dict[str, Any],
    *,
    timestamp_ms: int = 0,
    sequence_no: int = 0,
) -> ObservationFrame:
    """Ingest a ``vercel-labs/agent-desktop`` (v2.6/v2.7 recursive tree) or ``agent-browser`` JSON envelope."""
    data = envelope.get("data", envelope)
    obs_id = str(data.get("snapshot_id") or envelope.get("snapshot_id") or "vercel-snap")
    app_name = str(data.get("app") or data.get("app_name") or "Browser")
    window_title = str(data.get("title") or data.get("window_title") or "")
    url_origin = data.get("origin") or data.get("url_origin")
    viewport = data.get("viewport") or {}

    raw_nodes: list[dict[str, Any]] = []
    if isinstance(data.get("tree"), dict):
        _flatten_vercel_tree(data["tree"], raw_nodes)
        if not window_title and data["tree"].get("name"):
            window_title = str(data["tree"]["name"])
    else:
        raw_nodes = list(data.get("nodes") or data.get("elements") or [])

    ax_nodes: list[AXNode] = []
    for idx, item in enumerate(raw_nodes, start=1):
        b = item.get("bounds") or item.get("rect") or {}
        rect = Rect(
            x=int(b.get("x", 0)),
            y=int(b.get("y", 0)),
            width=max(0, int(b.get("width", b.get("w", 100)))),
            height=max(0, int(b.get("height", b.get("h", 32)))),
        )
        ref = str(item.get("ref_id") or item.get("ref") or f"@e{idx}")
        avail = item.get("available_actions")
        interactive = bool(item.get("interactive", True if avail is None else len(avail) > 0))
        attrs: dict[str, Any] = {}
        if isinstance(avail, list):
            attrs["available_actions"] = [str(a) for a in avail]
        ax_nodes.append(
            AXNode(
                ref=ref,
                role=str(item.get("role", "generic")),
                name=str(item.get("name", item.get("label", ""))),
                value=str(item.get("value", "")),
                bounds=rect,
                enabled=bool(item.get("enabled", True)),
                focused=bool(item.get("focused", False)),
                interactive=interactive,
                attributes=attrs,
            )
        )

    return build_observation_frame(
        obs_id=obs_id,
        timestamp_ms=timestamp_ms,
        sequence_no=sequence_no,
        app_name=app_name,
        window_title=window_title,
        url_origin=str(url_origin) if url_origin else None,
        viewport_width=int(viewport.get("width", 1920)),
        viewport_height=int(viewport.get("height", 1080)),
        ax_nodes=ax_nodes,
        scope_refs=not any(":" in n.ref for n in ax_nodes),
    )


def to_vercel_disposition_envelope(
    decision: GateDecision, *, command: str = "click"
) -> dict[str, Any]:
    """Serialize a SkyGate GateDecision into a ``vercel-labs/agent-desktop`` v2.7 JSON envelope."""
    if decision.approved and decision.effective_mode == ExecutionMode.ACTION:
        return {
            "version": "2.7",
            "ok": True,
            "command": command,
            "data": {
                "action_id": decision.action_id,
                "disposition": {"delivery": "delivered_unverified", "retry": "unsafe"},
                "fused_target": decision.fused_target.model_dump(mode="json")
                if decision.fused_target
                else None,
            },
        }
    return {
        "version": "2.7",
        "ok": decision.approved,
        "command": command,
        "error": {
            "code": decision.disposition.value,
            "message": decision.rationale,
            "suggestion": decision.retry_hint
            or "Re-snapshot and confirm with user before retrying.",
            "disposition": {
                "delivery": "not_delivered",
                "retry": "safe"
                if decision.disposition
                in {
                    DispositionCode.BLOCKED_STALE_REF,
                    DispositionCode.BLOCKED_STALE_OBSERVATION,
                    DispositionCode.BLOCKED_ELEMENT_DISPLACED,
                    DispositionCode.BLOCKED_VISUAL_PATCH_DRIFT,
                }
                else "unsafe",
            },
        },
    }


def from_vercel_ref_command(cmd: dict[str, Any]) -> ProposedAction:
    """Translate a Vercel ``agent-desktop`` / ``agent-browser`` semantic ``@ref`` command into ProposedAction."""
    op = str(cmd.get("command") or cmd.get("action") or "click").lower()
    kind_map: dict[str, ActionKind] = {
        "click": ActionKind.CLICK,
        "double-click": ActionKind.DOUBLE_CLICK,
        "double_click": ActionKind.DOUBLE_CLICK,
        "right-click": ActionKind.RIGHT_CLICK,
        "type": ActionKind.TYPE,
        "fill": ActionKind.TYPE,
        "press": ActionKind.KEYPRESS,
        "scroll": ActionKind.SCROLL,
    }
    return ProposedAction(
        action_id=str(cmd.get("id", f"vercel-{op}")),
        bound_obs_id=str(cmd["snapshot_id"]),
        kind=kind_map.get(op, ActionKind.CLICK),
        target_ref=str(cmd["ref"]) if cmd.get("ref") else None,
        text=str(cmd["text"]) if cmd.get("text") is not None else None,
        keys=tuple(str(k) for k in cmd.get("keys", ())),
        confidence=float(cmd.get("confidence", 0.95)),
        intent=str(cmd.get("intent", f"vercel:{op}")),
        via_stdin=bool(cmd.get("stdin", False)),
    )


def from_nvidia_noca_envelope(payload: dict[str, Any]) -> ProposedAction:
    """Translate an ``NVIDIA/NOCA`` target-controller observation-bound proposal into ProposedAction."""
    op = str(payload.get("operation") or payload.get("kind") or "click").lower()
    kind_map: dict[str, ActionKind] = {
        "click": ActionKind.CLICK,
        "double_click": ActionKind.DOUBLE_CLICK,
        "right_click": ActionKind.RIGHT_CLICK,
        "type": ActionKind.TYPE,
        "hotkey": ActionKind.KEYPRESS,
        "keypress": ActionKind.KEYPRESS,
        "scroll": ActionKind.SCROLL,
    }
    coords = payload.get("coordinates") or {}
    return ProposedAction(
        action_id=str(payload.get("proposal_id", "noca-proposal")),
        bound_obs_id=str(payload["observation_id"]),
        kind=kind_map.get(op, ActionKind.CLICK),
        target_ref=str(payload["element_ref"]) if payload.get("element_ref") else None,
        x=int(coords["x"]) if "x" in coords else None,
        y=int(coords["y"]) if "y" in coords else None,
        text=str(payload["text"]) if payload.get("text") is not None else None,
        keys=tuple(str(k) for k in payload.get("keys", ())),
        confidence=float(payload.get("confidence", 0.9)),
        intent=str(payload.get("intent", f"noca:{op}")),
    )


def from_uitars_prediction(
    raw_action: str,
    bound_obs_id: str,
    *,
    viewport_width: int = 1920,
    viewport_height: int = 1080,
    normalized_scale: int = 1000,
    action_id: str = "uitars-step",
    confidence: float = 0.88,
    intent: str = "",
) -> ProposedAction:
    """Parse ``ByteDance UI-TARS`` / ``Holo1.5`` / ``OpenCUA`` DSL action strings into ProposedAction.

    Supports normalized ``[0..1000]`` coordinates such as ``click(start_box='(500,300)')``,
    ``left_double(start_box='(420,210)')``, ``right_single(...)``, ``type(content='hello')``,
    ``hotkey(key='ctrl c')``, and ``scroll(start_box='(500,500)', direction='down')``.
    """
    text = raw_action.strip()
    lower = text.lower()

    def parse_point() -> tuple[int | None, int | None]:
        m = _UITARS_BOX_RE.search(text)
        if not m:
            return None, None
        nx, ny = float(m.group(1)), float(m.group(2))
        px = round((nx / normalized_scale) * viewport_width)
        py = round((ny / normalized_scale) * viewport_height)
        return px, py

    if lower.startswith("type("):
        m_txt = _UITARS_QUOTED_RE.search(text)
        return ProposedAction(
            action_id=action_id,
            bound_obs_id=bound_obs_id,
            kind=ActionKind.TYPE,
            text=m_txt.group(1) if m_txt else "",
            confidence=confidence,
            intent=intent or "uitars:type",
        )

    if lower.startswith("hotkey("):
        m_key = _UITARS_QUOTED_RE.search(text)
        keys = tuple(m_key.group(1).split()) if m_key else ()
        return ProposedAction(
            action_id=action_id,
            bound_obs_id=bound_obs_id,
            kind=ActionKind.KEYPRESS,
            keys=keys,
            confidence=confidence,
            intent=intent or "uitars:hotkey",
        )

    if lower.startswith("scroll("):
        px, py = parse_point()
        m_dir = _UITARS_DIR_RE.search(text)
        direction = m_dir.group(1).lower() if m_dir else "down"
        sx, sy = 0, 0
        if direction == "down":
            sy = 400
        elif direction == "up":
            sy = -400
        elif direction == "right":
            sx = 400
        elif direction == "left":
            sx = -400
        return ProposedAction(
            action_id=action_id,
            bound_obs_id=bound_obs_id,
            kind=ActionKind.SCROLL,
            x=px,
            y=py,
            scroll_x=sx,
            scroll_y=sy,
            confidence=confidence,
            intent=intent or f"uitars:scroll:{direction}",
        )

    px, py = parse_point()
    if lower.startswith(("left_double(", "double_click(")):
        kind = ActionKind.DOUBLE_CLICK
    elif lower.startswith(("right_single(", "right_click(")):
        kind = ActionKind.RIGHT_CLICK
    elif lower.startswith("wait("):
        kind = ActionKind.WAIT
    else:
        kind = ActionKind.CLICK

    return ProposedAction(
        action_id=action_id,
        bound_obs_id=bound_obs_id,
        kind=kind,
        x=px,
        y=py,
        confidence=confidence,
        intent=intent or f"uitars:{kind.value}",
    )
