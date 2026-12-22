"""Native Linux AT-SPI2 D-Bus accessibility producer and Wayland XDG Desktop Portal action compiler."""

from __future__ import annotations

import json
import platform
import subprocess
import time
from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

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

_ATSPI_ROLE_NORMALIZE: dict[str, str] = {
    "push button": "button",
    "toggle button": "button",
    "text": "textbox",
    "entry": "textbox",
    "password text": "textbox",
    "check box": "checkbox",
    "radio button": "radio",
    "combo box": "combobox",
    "menu item": "menuitem",
    "link": "link",
    "page tab": "tab",
    "slider": "slider",
    "table cell": "gridcell",
    "list item": "listitem",
    "tree item": "treeitem",
    "spin button": "spinbutton",
    "document web": "document",
    "frame": "window",
    "dialog": "dialog",
}

_INTERACTIVE_ROLES: frozenset[str] = frozenset(
    {
        "button",
        "textbox",
        "checkbox",
        "radio",
        "combobox",
        "menuitem",
        "link",
        "tab",
        "slider",
        "gridcell",
        "listitem",
        "treeitem",
        "spinbutton",
    }
)

# Linux evdev button codes used by org.freedesktop.portal.RemoteDesktop.NotifyPointerButton
_EVDEV_BTN_LEFT = 272
_EVDEV_BTN_RIGHT = 273

# X11 keysyms for common non-character keys used by NotifyKeyboardKeysym
_KEYSYMS: dict[str, int] = {
    "enter": 0xFF0D,
    "return": 0xFF0D,
    "tab": 0xFF09,
    "escape": 0xFF1B,
    "esc": 0xFF1B,
    "backspace": 0xFF08,
    "delete": 0xFFFF,
    "space": 0x0020,
    "left": 0xFF51,
    "up": 0xFF52,
    "right": 0xFF53,
    "down": 0xFF54,
    "home": 0xFF50,
    "end": 0xFF57,
    "pageup": 0xFF55,
    "pagedown": 0xFF56,
    "ctrl": 0xFFE3,
    "control": 0xFFE3,
    "shift": 0xFFE1,
    "alt": 0xFFE9,
    "super": 0xFFEB,
    "meta": 0xFFEB,
}


class WaylandPortalContext(BaseModel):
    """Wayland XDG Desktop Portal session geometry and coordinate scaling metadata."""

    model_config = ConfigDict(frozen=True)

    session_handle: str = Field(..., min_length=1)
    compositor: str = "wayland"
    scale_factor: float = Field(default=1.0, gt=0.0)
    window_offset_x: int = 0
    window_offset_y: int = 0
    remote_desktop_devices: int = Field(default=3, ge=0)


def _key_to_keysym(key: str) -> int:
    low = key.strip().lower()
    if low in _KEYSYMS:
        return _KEYSYMS[low]
    if len(key) == 1:
        return ord(key)
    return 0


def build_atspi_probe_script(*, max_elements: int = 160, max_depth: int = 12) -> str:
    """Return a standalone Python 3 gi.repository.Atspi script emitting active-window JSON."""
    return f"""
import json
import sys

try:
    import gi

    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi
except Exception as exc:
    sys.stderr.write(f"AT-SPI2 bindings unavailable: {{exc}}\\n")
    raise SystemExit(2)

MAX_ELEMENTS = {int(max_elements)}
MAX_DEPTH = {int(max_depth)}
count = 0


def _walk(node, depth):
    global count
    if node is None or depth > MAX_DEPTH or count >= MAX_ELEMENTS:
        return None
    count += 1
    try:
        role_name = node.get_role_name() or ""
    except Exception:
        role_name = ""
    try:
        name = node.get_name() or ""
    except Exception:
        name = ""
    states = []
    try:
        state_set = node.get_state_set()
        for st in state_set.get_states():
            states.append(st.value_nick)
    except Exception:
        states = []
    bounds = {{"x": 0, "y": 0, "width": 0, "height": 0}}
    try:
        comp = node.get_component_iface()
        if comp is not None:
            ext = comp.get_extents(Atspi.CoordType.SCREEN)
            bounds = {{"x": ext.x, "y": ext.y, "width": ext.width, "height": ext.height}}
    except Exception:
        pass
    value = ""
    try:
        text_if = node.get_text_iface()
        if text_if is not None:
            char_count = text_if.get_character_count()
            if char_count > 0:
                value = text_if.get_text(0, min(char_count, 256))
    except Exception:
        value = ""
    children = []
    try:
        n_children = node.get_child_count()
        for i in range(n_children):
            if count >= MAX_ELEMENTS:
                break
            child = _walk(node.get_child_at_index(i), depth + 1)
            if child is not None:
                children.append(child)
    except Exception:
        pass
    return {{
        "role": role_name,
        "name": name,
        "value": value,
        "states": states,
        "bounds": bounds,
        "children": children,
    }}


def _main():
    desktop = Atspi.get_desktop(0)
    app_name = "Unknown"
    win_title = ""
    root_tree = None
    for app_idx in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(app_idx)
        if app is None:
            continue
        for win_idx in range(app.get_child_count()):
            win = app.get_child_at_index(win_idx)
            if win is None:
                continue
            try:
                st = win.get_state_set()
                is_active = st.contains(Atspi.StateType.ACTIVE)
            except Exception:
                is_active = False
            if is_active:
                app_name = app.get_name() or "LinuxApp"
                win_title = win.get_name() or ""
                root_tree = _walk(win, 0)
                break
        if root_tree is not None:
            break
    print(json.dumps({{"app_name": app_name, "window_title": win_title, "tree": root_tree}}))


if __name__ == "__main__":
    _main()
""".strip()


def _parse_single_node(
    node: dict[str, Any],
    idx: int,
    portal: WaylandPortalContext | None,
) -> AXNode | None:
    raw_states = node.get("states")
    state_set: frozenset[str] | None = None
    if isinstance(raw_states, list):
        state_set = frozenset(str(s).strip().lower() for s in raw_states)
        if "defunct" in state_set:
            return None
        if "showing" not in state_set and "visible" not in state_set:
            return None

    b = node.get("bounds") or {}
    raw_w = max(0, int(b.get("width", b.get("w", 0))))
    raw_h = max(0, int(b.get("height", b.get("h", 0))))
    if raw_w == 0 or raw_h == 0:
        return None

    raw_x = int(b.get("x", 0))
    raw_y = int(b.get("y", 0))
    if portal is not None:
        scale = portal.scale_factor
        x = round(raw_x / scale) + portal.window_offset_x
        y = round(raw_y / scale) + portal.window_offset_y
        width = max(1, round(raw_w / scale))
        height = max(1, round(raw_h / scale))
    else:
        x, y, width, height = raw_x, raw_y, raw_w, raw_h

    raw_role = str(node.get("role", "generic")).strip()
    role_key = raw_role.lower().replace("_", " ")
    norm_role = _ATSPI_ROLE_NORMALIZE.get(role_key, role_key or "generic")

    if state_set is not None:
        enabled = (
            ("enabled" in state_set) and ("sensitive" in state_set) and ("defunct" not in state_set)
        )
        focused = "focused" in state_set
    else:
        enabled = bool(node.get("enabled", True))
        focused = bool(node.get("focused", False))

    attrs: dict[str, Any] = {"atspi_role": raw_role}
    if state_set is not None:
        attrs["atspi_states"] = sorted(state_set)
    if portal is not None:
        attrs["compositor"] = portal.compositor
        attrs["portal_session"] = portal.session_handle

    return AXNode(
        ref=f"@e{idx}",
        role=norm_role,
        name=str(node.get("name", "")),
        value=str(node.get("value", "")),
        bounds=Rect(x=x, y=y, width=width, height=height),
        enabled=enabled,
        focused=focused,
        interactive=norm_role in _INTERACTIVE_ROLES,
        attributes=attrs,
    )


def _flatten_tree(node: dict[str, Any], out: list[dict[str, Any]]) -> None:
    out.append(node)
    children = node.get("children")
    if isinstance(children, Sequence) and not isinstance(children, (str, bytes)):
        for child in children:
            if isinstance(child, dict):
                _flatten_tree(child, out)


def parse_atspi_tree(
    payload: dict[str, Any],
    *,
    obs_id: str,
    timestamp_ms: int,
    viewport_width: int = 1920,
    viewport_height: int = 1080,
    portal: WaylandPortalContext | None = None,
) -> ObservationFrame:
    """Normalize an AT-SPI2 recursive tree or flat element dump into an ETag-scoped ObservationFrame."""
    app_name = str(payload.get("app_name") or "LinuxApp")
    window_title = str(payload.get("window_title") or "")

    raw_nodes: list[dict[str, Any]] = []
    tree = payload.get("tree")
    if isinstance(tree, dict):
        _flatten_tree(tree, raw_nodes)
    elif isinstance(payload.get("elements"), list):
        raw_nodes = [el for el in payload["elements"] if isinstance(el, dict)]

    ax_nodes: list[AXNode] = []
    for raw in raw_nodes:
        parsed = _parse_single_node(raw, len(ax_nodes) + 1, portal)
        if parsed is not None:
            ax_nodes.append(parsed)

    return build_observation_frame(
        obs_id=obs_id,
        timestamp_ms=timestamp_ms,
        app_name=app_name,
        window_title=window_title,
        url_origin=payload.get("url_origin"),
        viewport_width=viewport_width,
        viewport_height=viewport_height,
        ax_nodes=ax_nodes,
        scope_refs=True,
    )


def capture_linux_active_window(
    *,
    obs_id: str = "linux-atspi-live",
    max_elements: int = 160,
    max_depth: int = 12,
    timeout_sec: float = 3.0,
    portal: WaylandPortalContext | None = None,
) -> ObservationFrame:
    """Capture the active Linux window via AT-SPI2 D-Bus (Linux only)."""
    if platform.system() != "Linux":
        raise RuntimeError("capture_linux_active_window is only supported on Linux.")
    script = build_atspi_probe_script(max_elements=max_elements, max_depth=max_depth)
    proc = subprocess.run(
        ["python3", "-c", script],
        capture_output=True,
        text=True,
        timeout=timeout_sec,
        check=True,
    )
    payload = json.loads(proc.stdout.strip() or "{}")
    return parse_atspi_tree(
        payload,
        obs_id=obs_id,
        timestamp_ms=int(time.time() * 1000),
        portal=portal,
    )


def to_wayland_portal_calls(
    action: ProposedAction,
    decision: GateDecision,
    *,
    session_handle: str,
    stream_node_id: int = 0,
) -> list[dict[str, Any]]:
    """Compile an approved GateDecision into org.freedesktop.portal.RemoteDesktop D-Bus calls.

    Fails closed by returning ``[]`` for blocked, preempted, dry-run, or guidance-downgraded decisions.
    """
    if not decision.approved or decision.effective_mode != ExecutionMode.ACTION:
        return []

    iface = "org.freedesktop.portal.RemoteDesktop"
    tx = decision.fused_target.resolved_x if decision.fused_target is not None else (action.x or 0)
    ty = decision.fused_target.resolved_y if decision.fused_target is not None else (action.y or 0)

    if action.kind in {ActionKind.CLICK, ActionKind.DOUBLE_CLICK, ActionKind.RIGHT_CLICK}:
        btn = _EVDEV_BTN_RIGHT if action.kind == ActionKind.RIGHT_CLICK else _EVDEV_BTN_LEFT
        clicks = 2 if action.kind == ActionKind.DOUBLE_CLICK else 1
        calls: list[dict[str, Any]] = [
            {
                "interface": iface,
                "method": "NotifyPointerMotionAbsolute",
                "params": {
                    "session_handle": session_handle,
                    "options": {},
                    "stream": stream_node_id,
                    "x": float(tx),
                    "y": float(ty),
                },
            }
        ]
        for _ in range(clicks):
            calls.append(
                {
                    "interface": iface,
                    "method": "NotifyPointerButton",
                    "params": {
                        "session_handle": session_handle,
                        "options": {},
                        "button": btn,
                        "state": 1,
                    },
                }
            )
            calls.append(
                {
                    "interface": iface,
                    "method": "NotifyPointerButton",
                    "params": {
                        "session_handle": session_handle,
                        "options": {},
                        "button": btn,
                        "state": 0,
                    },
                }
            )
        return calls

    if action.kind == ActionKind.MOVE:
        return [
            {
                "interface": iface,
                "method": "NotifyPointerMotionAbsolute",
                "params": {
                    "session_handle": session_handle,
                    "options": {},
                    "stream": stream_node_id,
                    "x": float(tx),
                    "y": float(ty),
                },
            }
        ]

    if action.kind == ActionKind.SCROLL:
        scroll_calls: list[dict[str, Any]] = []
        if action.scroll_y != 0:
            scroll_calls.append(
                {
                    "interface": iface,
                    "method": "NotifyPointerAxisDiscrete",
                    "params": {
                        "session_handle": session_handle,
                        "options": {},
                        "axis": 0,
                        "steps": action.scroll_y,
                    },
                }
            )
        if action.scroll_x != 0:
            scroll_calls.append(
                {
                    "interface": iface,
                    "method": "NotifyPointerAxisDiscrete",
                    "params": {
                        "session_handle": session_handle,
                        "options": {},
                        "axis": 1,
                        "steps": action.scroll_x,
                    },
                }
            )
        return scroll_calls

    if action.kind == ActionKind.KEYPRESS:
        key_calls: list[dict[str, Any]] = []
        keysyms = [_key_to_keysym(k) for k in action.keys]
        for sym in keysyms:
            key_calls.append(
                {
                    "interface": iface,
                    "method": "NotifyKeyboardKeysym",
                    "params": {
                        "session_handle": session_handle,
                        "options": {},
                        "keysym": sym,
                        "state": 1,
                    },
                }
            )
        for sym in reversed(keysyms):
            key_calls.append(
                {
                    "interface": iface,
                    "method": "NotifyKeyboardKeysym",
                    "params": {
                        "session_handle": session_handle,
                        "options": {},
                        "keysym": sym,
                        "state": 0,
                    },
                }
            )
        return key_calls

    if action.kind == ActionKind.TYPE:
        type_calls: list[dict[str, Any]] = []
        for ch in action.text or "":
            sym = ord(ch)
            type_calls.append(
                {
                    "interface": iface,
                    "method": "NotifyKeyboardKeysym",
                    "params": {
                        "session_handle": session_handle,
                        "options": {},
                        "keysym": sym,
                        "state": 1,
                    },
                }
            )
            type_calls.append(
                {
                    "interface": iface,
                    "method": "NotifyKeyboardKeysym",
                    "params": {
                        "session_handle": session_handle,
                        "options": {},
                        "keysym": sym,
                        "state": 0,
                    },
                }
            )
        return type_calls

    if action.kind == ActionKind.DRAG:
        ex = action.end_x if action.end_x is not None else tx
        ey = action.end_y if action.end_y is not None else ty
        return [
            {
                "interface": iface,
                "method": "NotifyPointerMotionAbsolute",
                "params": {
                    "session_handle": session_handle,
                    "options": {},
                    "stream": stream_node_id,
                    "x": float(tx),
                    "y": float(ty),
                },
            },
            {
                "interface": iface,
                "method": "NotifyPointerButton",
                "params": {
                    "session_handle": session_handle,
                    "options": {},
                    "button": _EVDEV_BTN_LEFT,
                    "state": 1,
                },
            },
            {
                "interface": iface,
                "method": "NotifyPointerMotionAbsolute",
                "params": {
                    "session_handle": session_handle,
                    "options": {},
                    "stream": stream_node_id,
                    "x": float(ex),
                    "y": float(ey),
                },
            },
            {
                "interface": iface,
                "method": "NotifyPointerButton",
                "params": {
                    "session_handle": session_handle,
                    "options": {},
                    "button": _EVDEV_BTN_LEFT,
                    "state": 0,
                },
            },
        ]

    return []
