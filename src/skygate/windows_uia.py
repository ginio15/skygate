"""Native Windows UIAutomation (UIA) producer and fail-closed Win32 SendInput compiler."""

from __future__ import annotations

import json
import platform
import subprocess
import time
from collections.abc import Sequence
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

_UIA_CONTROL_TYPE_NORMALIZE: dict[str, str] = {
    "button": "button",
    "edit": "textbox",
    "document": "document",
    "checkbox": "checkbox",
    "radiobutton": "radio",
    "combobox": "combobox",
    "menuitem": "menuitem",
    "hyperlink": "link",
    "tabitem": "tab",
    "slider": "slider",
    "dataitem": "gridcell",
    "treeitem": "treeitem",
    "window": "window",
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
        "treeitem",
    }
)

# Win32 SendInput constants
_MOUSEEVENTF_MOVE = 0x0001
_MOUSEEVENTF_LEFTDOWN = 0x0002
_MOUSEEVENTF_LEFTUP = 0x0004
_MOUSEEVENTF_RIGHTDOWN = 0x0008
_MOUSEEVENTF_RIGHTUP = 0x0010
_MOUSEEVENTF_WHEEL = 0x0800
_MOUSEEVENTF_HWHEEL = 0x1000
_MOUSEEVENTF_ABSOLUTE = 0x8000

_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_UNICODE = 0x0004

_WHEEL_DELTA = 120

# Win32 Virtual-Key codes for common non-character keys
_WIN32_VK_CODES: dict[str, int] = {
    "backspace": 0x08,
    "tab": 0x09,
    "enter": 0x0D,
    "return": 0x0D,
    "shift": 0x10,
    "ctrl": 0x11,
    "control": 0x11,
    "alt": 0x12,
    "menu": 0x12,
    "escape": 0x1B,
    "esc": 0x1B,
    "space": 0x20,
    "pageup": 0x21,
    "pagedown": 0x22,
    "end": 0x23,
    "home": 0x24,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "delete": 0x2E,
    "win": 0x5B,
    "super": 0x5B,
    "meta": 0x5B,
}


def _key_to_vk(key: str) -> int:
    low = key.strip().lower()
    if low in _WIN32_VK_CODES:
        return _WIN32_VK_CODES[low]
    if len(key) == 1:
        return ord(key.upper())
    return 0


def _normalize_uia_control_type(raw_type: str) -> str:
    cleaned = raw_type.strip()
    if "." in cleaned:
        cleaned = cleaned.rsplit(".", 1)[1]
    key = cleaned.lower()
    return _UIA_CONTROL_TYPE_NORMALIZE.get(key, key or "generic")


def build_powershell_uia_probe_script(*, max_elements: int = 160) -> str:
    """Return a standalone PowerShell UIAutomation probe script emitting foreground-window JSON."""
    limit = max(1, int(max_elements))
    return f"""
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class SkyGateWin32 {{
    [DllImport("user32.dll")]
    public static extern IntPtr GetForegroundWindow();
}}
"@

$maxElements = {limit}
$hwnd = [SkyGateWin32]::GetForegroundWindow()
if ($hwnd -eq [IntPtr]::Zero) {{
    @{{ app_name = "Unknown"; window_title = ""; elements = @() }} | ConvertTo-Json -Depth 6 -Compress
    exit 0
}}

$root = [System.Windows.Automation.AutomationElement]::FromHandle($hwnd)
$winTitle = ""
$appName = "WindowsApp"
try {{ $winTitle = [string]$root.Current.Name }} catch {{}}
try {{
    $proc = Get-Process -Id $root.Current.ProcessId -ErrorAction SilentlyContinue
    if ($proc -and $proc.ProcessName) {{ $appName = [string]$proc.ProcessName }}
}} catch {{}}

$all = $root.FindAll(
    [System.Windows.Automation.TreeScope]::Subtree,
    [System.Windows.Automation.Condition]::TrueCondition
)
$elements = New-Object System.Collections.ArrayList
$count = [Math]::Min($all.Count, $maxElements)
for ($i = 0; $i -lt $count; $i++) {{
    try {{
        $el = $all.Item($i)
        $cur = $el.Current
        if ($cur.IsOffscreen) {{ continue }}
        $rect = $cur.BoundingRectangle
        if ([double]::IsInfinity($rect.Width) -or [double]::IsInfinity($rect.Height)) {{ continue }}
        if ($rect.Width -le 0 -or $rect.Height -le 0) {{ continue }}
        $val = ""
        $vp = $null
        if ($el.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$vp)) {{
            $val = [string]$vp.Current.Value
        }}
        [void]$elements.Add(@{{
            control_type = [string]$cur.ControlType.ProgrammaticName
            name = [string]$cur.Name
            value = $val
            automation_id = [string]$cur.AutomationId
            enabled = [bool]$cur.IsEnabled
            focused = [bool]$cur.HasKeyboardFocus
            is_offscreen = [bool]$cur.IsOffscreen
            bounds = @{{
                x = [int][Math]::Round($rect.X)
                y = [int][Math]::Round($rect.Y)
                width = [int][Math]::Round($rect.Width)
                height = [int][Math]::Round($rect.Height)
            }}
        }})
    }} catch {{}}
}}
@{{
    app_name = $appName
    window_title = $winTitle
    elements = $elements
}} | ConvertTo-Json -Depth 6 -Compress
""".strip()


def _flatten_uia_tree(node: dict[str, Any], out: list[dict[str, Any]]) -> None:
    out.append(node)
    children = node.get("children")
    if isinstance(children, Sequence) and not isinstance(children, (str, bytes)):
        for child in children:
            if isinstance(child, dict):
                _flatten_uia_tree(child, out)


def parse_windows_uia_dump(
    dump: dict[str, Any],
    *,
    obs_id: str,
    timestamp_ms: int,
    viewport_width: int = 1920,
    viewport_height: int = 1080,
    scale_factor: float = 1.0,
) -> ObservationFrame:
    """Normalize a Windows UIAutomation JSON dump into an ETag-scoped ObservationFrame."""
    if scale_factor <= 0.0:
        raise ValueError(f"scale_factor must be positive, got {scale_factor}.")

    app_name = str(dump.get("app_name") or "WindowsApp")
    window_title = str(dump.get("window_title") or "")

    raw_nodes: list[dict[str, Any]] = []
    tree = dump.get("tree")
    if isinstance(tree, dict):
        _flatten_uia_tree(tree, raw_nodes)
    elif isinstance(dump.get("elements"), list):
        raw_nodes = [el for el in dump["elements"] if isinstance(el, dict)]

    ax_nodes: list[AXNode] = []
    for el in raw_nodes:
        if bool(el.get("is_offscreen", False)) or bool(el.get("offscreen", False)):
            continue
        b = el.get("bounds") or {}
        raw_w = max(0, int(b.get("width", b.get("w", 0))))
        raw_h = max(0, int(b.get("height", b.get("h", 0))))
        if raw_w == 0 or raw_h == 0:
            continue

        raw_x = int(b.get("x", 0))
        raw_y = int(b.get("y", 0))
        if scale_factor != 1.0:
            x = round(raw_x / scale_factor)
            y = round(raw_y / scale_factor)
            width = max(1, round(raw_w / scale_factor))
            height = max(1, round(raw_h / scale_factor))
        else:
            x, y, width, height = raw_x, raw_y, raw_w, raw_h

        raw_ct = str(el.get("control_type") or el.get("role") or "generic")
        norm_role = _normalize_uia_control_type(raw_ct)

        attrs: dict[str, Any] = {
            "uia_control_type": raw_ct,
            "dpi_scale_factor": scale_factor,
        }
        automation_id = el.get("automation_id")
        if automation_id:
            attrs["automation_id"] = str(automation_id)

        ax_nodes.append(
            AXNode(
                ref=f"@e{len(ax_nodes) + 1}",
                role=norm_role,
                name=str(el.get("name", "")),
                value=str(el.get("value", "")),
                bounds=Rect(x=x, y=y, width=width, height=height),
                enabled=bool(el.get("enabled", True)),
                focused=bool(el.get("focused", False)),
                interactive=norm_role in _INTERACTIVE_ROLES,
                attributes=attrs,
            )
        )

    return build_observation_frame(
        obs_id=obs_id,
        timestamp_ms=timestamp_ms,
        app_name=app_name,
        window_title=window_title,
        url_origin=dump.get("url_origin"),
        viewport_width=viewport_width,
        viewport_height=viewport_height,
        ax_nodes=ax_nodes,
        scope_refs=True,
    )


def capture_windows_foreground_window(
    *,
    obs_id: str = "windows-uia-live",
    max_elements: int = 160,
    timeout_sec: float = 3.0,
    viewport_width: int = 1920,
    viewport_height: int = 1080,
    scale_factor: float = 1.0,
) -> ObservationFrame:
    """Capture the foreground Windows window via PowerShell UIAutomation (Windows only)."""
    if platform.system() != "Windows":
        raise RuntimeError("capture_windows_foreground_window is only supported on Windows.")
    script = build_powershell_uia_probe_script(max_elements=max_elements)
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True,
        text=True,
        timeout=timeout_sec,
        check=True,
    )
    dump = json.loads(proc.stdout.strip() or "{}")
    return parse_windows_uia_dump(
        dump,
        obs_id=obs_id,
        timestamp_ms=int(time.time() * 1000),
        viewport_width=viewport_width,
        viewport_height=viewport_height,
        scale_factor=scale_factor,
    )


def to_win32_sendinput_events(
    action: ProposedAction,
    decision: GateDecision,
) -> list[dict[str, Any]]:
    """Compile an approved GateDecision into Win32 SendInput event structures.

    Fails closed by returning ``[]`` unless ``decision.approved`` is True and
    ``decision.effective_mode == ExecutionMode.ACTION``.
    """
    if not decision.approved or decision.effective_mode != ExecutionMode.ACTION:
        return []

    tx = decision.fused_target.resolved_x if decision.fused_target is not None else (action.x or 0)
    ty = decision.fused_target.resolved_y if decision.fused_target is not None else (action.y or 0)

    if action.kind in {ActionKind.CLICK, ActionKind.DOUBLE_CLICK, ActionKind.RIGHT_CLICK}:
        down_flag = (
            _MOUSEEVENTF_RIGHTDOWN
            if action.kind == ActionKind.RIGHT_CLICK
            else _MOUSEEVENTF_LEFTDOWN
        )
        up_flag = (
            _MOUSEEVENTF_RIGHTUP if action.kind == ActionKind.RIGHT_CLICK else _MOUSEEVENTF_LEFTUP
        )
        clicks = 2 if action.kind == ActionKind.DOUBLE_CLICK else 1
        events: list[dict[str, Any]] = [
            {
                "type": "INPUT_MOUSE",
                "dx": tx,
                "dy": ty,
                "mouseData": 0,
                "dwFlags": _MOUSEEVENTF_MOVE | _MOUSEEVENTF_ABSOLUTE,
            }
        ]
        for _ in range(clicks):
            events.append(
                {
                    "type": "INPUT_MOUSE",
                    "dx": tx,
                    "dy": ty,
                    "mouseData": 0,
                    "dwFlags": down_flag,
                }
            )
            events.append(
                {
                    "type": "INPUT_MOUSE",
                    "dx": tx,
                    "dy": ty,
                    "mouseData": 0,
                    "dwFlags": up_flag,
                }
            )
        return events

    if action.kind == ActionKind.MOVE:
        return [
            {
                "type": "INPUT_MOUSE",
                "dx": tx,
                "dy": ty,
                "mouseData": 0,
                "dwFlags": _MOUSEEVENTF_MOVE | _MOUSEEVENTF_ABSOLUTE,
            }
        ]

    if action.kind == ActionKind.SCROLL:
        scroll_events: list[dict[str, Any]] = []
        if action.scroll_y != 0:
            scroll_events.append(
                {
                    "type": "INPUT_MOUSE",
                    "dx": tx,
                    "dy": ty,
                    "mouseData": action.scroll_y * _WHEEL_DELTA,
                    "dwFlags": _MOUSEEVENTF_WHEEL,
                }
            )
        if action.scroll_x != 0:
            scroll_events.append(
                {
                    "type": "INPUT_MOUSE",
                    "dx": tx,
                    "dy": ty,
                    "mouseData": action.scroll_x * _WHEEL_DELTA,
                    "dwFlags": _MOUSEEVENTF_HWHEEL,
                }
            )
        return scroll_events

    if action.kind == ActionKind.KEYPRESS:
        key_events: list[dict[str, Any]] = []
        vks = [_key_to_vk(k) for k in action.keys]
        for vk in vks:
            key_events.append(
                {
                    "type": "INPUT_KEYBOARD",
                    "wVk": vk,
                    "wScan": 0,
                    "dwFlags": 0,
                }
            )
        for vk in reversed(vks):
            key_events.append(
                {
                    "type": "INPUT_KEYBOARD",
                    "wVk": vk,
                    "wScan": 0,
                    "dwFlags": _KEYEVENTF_KEYUP,
                }
            )
        return key_events

    if action.kind == ActionKind.TYPE:
        type_events: list[dict[str, Any]] = []
        for ch in action.text or "":
            code = ord(ch)
            type_events.append(
                {
                    "type": "INPUT_KEYBOARD",
                    "wVk": 0,
                    "wScan": code,
                    "dwFlags": _KEYEVENTF_UNICODE,
                }
            )
            type_events.append(
                {
                    "type": "INPUT_KEYBOARD",
                    "wVk": 0,
                    "wScan": code,
                    "dwFlags": _KEYEVENTF_UNICODE | _KEYEVENTF_KEYUP,
                }
            )
        return type_events

    if action.kind == ActionKind.DRAG:
        ex = action.end_x if action.end_x is not None else tx
        ey = action.end_y if action.end_y is not None else ty
        return [
            {
                "type": "INPUT_MOUSE",
                "dx": tx,
                "dy": ty,
                "mouseData": 0,
                "dwFlags": _MOUSEEVENTF_MOVE | _MOUSEEVENTF_ABSOLUTE,
            },
            {
                "type": "INPUT_MOUSE",
                "dx": tx,
                "dy": ty,
                "mouseData": 0,
                "dwFlags": _MOUSEEVENTF_LEFTDOWN,
            },
            {
                "type": "INPUT_MOUSE",
                "dx": ex,
                "dy": ey,
                "mouseData": 0,
                "dwFlags": _MOUSEEVENTF_MOVE | _MOUSEEVENTF_ABSOLUTE,
            },
            {
                "type": "INPUT_MOUSE",
                "dx": ex,
                "dy": ey,
                "mouseData": 0,
                "dwFlags": _MOUSEEVENTF_LEFTUP,
            },
        ]

    return []
