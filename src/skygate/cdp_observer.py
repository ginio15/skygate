"""Chromium Chrome DevTools Protocol (CDP) Accessibility snapshot ingester and safe Input compiler."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from skygate.models import (
    ActionKind,
    AXNode,
    ExecutionMode,
    GateDecision,
    ObservationFrame,
    ProposedAction,
    Rect,
)
from skygate.snapshot import build_observation_frame

_NON_INTERACTIVE_CDP_ROLES: frozenset[str] = frozenset(
    {
        "none",
        "ignored",
        "inlinetextbox",
        "statictext",
        "linebreak",
        "rootwebarea",
        "genericcontainer",
        "paragraph",
    }
)

_INTERACTIVE_CDP_ROLES: frozenset[str] = frozenset(
    {
        "button",
        "link",
        "textbox",
        "searchbox",
        "combobox",
        "checkbox",
        "radio",
        "switch",
        "tab",
        "menuitem",
        "menuitemcheckbox",
        "menuitemradio",
        "option",
        "slider",
        "spinbutton",
        "treeitem",
    }
)


def _cdp_prop_bool(props: Sequence[dict[str, Any]], prop_name: str, default: bool = False) -> bool:
    for prop in props:
        if prop.get("name") == prop_name:
            val = prop.get("value", {})
            if isinstance(val, dict):
                return bool(val.get("value", default))
            return bool(val)
    return default


def from_cdp_ax_tree(
    cdp_nodes: Sequence[dict[str, Any]],
    *,
    obs_id: str,
    timestamp_ms: int,
    url_origin: str,
    window_title: str = "",
    app_name: str = "Chromium",
    viewport_width: int = 1280,
    viewport_height: int = 800,
    bounds_by_backend_id: Mapping[int, tuple[int, int, int, int]] | None = None,
) -> ObservationFrame:
    """Convert Chromium CDP ``Accessibility.getFullAXTree`` nodes into an ETag-scoped ObservationFrame."""
    ax_nodes: list[AXNode] = []
    idx = 0

    for raw in cdp_nodes:
        if raw.get("ignored", False):
            continue
        role_obj = raw.get("role", {})
        role = str(role_obj.get("value", "") if isinstance(role_obj, dict) else role_obj).strip()
        role_low = role.lower()
        if not role or role_low in _NON_INTERACTIVE_CDP_ROLES:
            continue

        name_obj = raw.get("name", {})
        name = str(name_obj.get("value", "") if isinstance(name_obj, dict) else name_obj).strip()
        val_obj = raw.get("value", {})
        value = str(val_obj.get("value", "") if isinstance(val_obj, dict) else val_obj).strip()

        props = raw.get("properties") or []
        focused = _cdp_prop_bool(props, "focused", False)
        disabled = _cdp_prop_bool(props, "disabled", False)
        interactive = role_low in _INTERACTIVE_CDP_ROLES

        # Resolve bounding rect from optional backendDOMNodeId map or inline bounds dict
        rect: Rect | None = None
        backend_id = raw.get("backendDOMNodeId")
        if (
            bounds_by_backend_id is not None
            and isinstance(backend_id, int)
            and backend_id in bounds_by_backend_id
        ):
            bx, by, bw, bh = bounds_by_backend_id[backend_id]
            rect = Rect(x=int(bx), y=int(by), width=max(0, int(bw)), height=max(0, int(bh)))
        elif isinstance(raw.get("bounds"), dict):
            b = raw["bounds"]
            rect = Rect(
                x=int(b.get("x", 0)),
                y=int(b.get("y", 0)),
                width=max(0, int(b.get("width", b.get("w", 0)))),
                height=max(0, int(b.get("height", b.get("h", 0)))),
            )

        if rect is None or (rect.width == 0 and rect.height == 0):
            continue
        if not interactive and not name:
            continue

        idx += 1
        ax_nodes.append(
            AXNode(
                ref=f"@e{idx}",
                role=role_low,
                name=name,
                value=value,
                bounds=rect,
                enabled=not disabled,
                focused=focused,
                interactive=interactive,
                attributes={
                    "cdp_node_id": str(raw.get("nodeId", "")),
                    "backend_dom_node_id": backend_id,
                },
            )
        )

    return build_observation_frame(
        obs_id=obs_id,
        timestamp_ms=timestamp_ms,
        app_name=app_name,
        window_title=window_title,
        url_origin=url_origin,
        viewport_width=viewport_width,
        viewport_height=viewport_height,
        ax_nodes=ax_nodes,
        scope_refs=True,
    )


def to_cdp_input_commands(action: ProposedAction, decision: GateDecision) -> list[dict[str, Any]]:
    """Compile an approved autonomous GateDecision into ready-to-send Chromium CDP Input commands.

    Fails closed by raising ``ValueError`` if called on a blocked, preempted, dry-run, or
    guidance-downgraded decision.
    """
    if not decision.approved or decision.effective_mode != ExecutionMode.ACTION:
        raise ValueError(
            f"Refusing to emit CDP input commands for non-executable decision: "
            f"disposition={decision.disposition.value}, mode={decision.effective_mode.value}."
        )

    tx = decision.fused_target.resolved_x if decision.fused_target is not None else (action.x or 0)
    ty = decision.fused_target.resolved_y if decision.fused_target is not None else (action.y or 0)

    if action.kind in {ActionKind.CLICK, ActionKind.DOUBLE_CLICK, ActionKind.RIGHT_CLICK}:
        button = "right" if action.kind == ActionKind.RIGHT_CLICK else "left"
        click_count = 2 if action.kind == ActionKind.DOUBLE_CLICK else 1
        return [
            {
                "method": "Input.dispatchMouseEvent",
                "params": {"type": "mouseMoved", "x": tx, "y": ty},
            },
            {
                "method": "Input.dispatchMouseEvent",
                "params": {
                    "type": "mousePressed",
                    "x": tx,
                    "y": ty,
                    "button": button,
                    "clickCount": click_count,
                },
            },
            {
                "method": "Input.dispatchMouseEvent",
                "params": {
                    "type": "mouseReleased",
                    "x": tx,
                    "y": ty,
                    "button": button,
                    "clickCount": click_count,
                },
            },
        ]

    if action.kind == ActionKind.MOVE:
        return [
            {
                "method": "Input.dispatchMouseEvent",
                "params": {"type": "mouseMoved", "x": tx, "y": ty},
            }
        ]

    if action.kind == ActionKind.SCROLL:
        return [
            {
                "method": "Input.dispatchMouseEvent",
                "params": {
                    "type": "mouseWheel",
                    "x": tx,
                    "y": ty,
                    "deltaX": action.scroll_x,
                    "deltaY": action.scroll_y,
                },
            }
        ]

    if action.kind == ActionKind.TYPE:
        return [{"method": "Input.insertText", "params": {"text": action.text or ""}}]

    if action.kind == ActionKind.KEYPRESS:
        cmds: list[dict[str, Any]] = []
        for key in action.keys:
            cmds.append(
                {"method": "Input.dispatchKeyEvent", "params": {"type": "keyDown", "key": key}}
            )
        for key in reversed(action.keys):
            cmds.append(
                {"method": "Input.dispatchKeyEvent", "params": {"type": "keyUp", "key": key}}
            )
        return cmds

    if action.kind == ActionKind.DRAG:
        ex = action.end_x if action.end_x is not None else tx
        ey = action.end_y if action.end_y is not None else ty
        return [
            {
                "method": "Input.dispatchMouseEvent",
                "params": {
                    "type": "mousePressed",
                    "x": tx,
                    "y": ty,
                    "button": "left",
                    "clickCount": 1,
                },
            },
            {
                "method": "Input.dispatchMouseEvent",
                "params": {"type": "mouseMoved", "x": ex, "y": ey, "buttons": 1},
            },
            {
                "method": "Input.dispatchMouseEvent",
                "params": {
                    "type": "mouseReleased",
                    "x": ex,
                    "y": ey,
                    "button": "left",
                    "clickCount": 1,
                },
            },
        ]

    return []
