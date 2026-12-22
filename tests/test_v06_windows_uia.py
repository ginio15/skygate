"""Unit tests for v0.6.0 Windows UIAutomation (UIA) producer and Win32 SendInput compiler."""

from __future__ import annotations

import platform

import pytest

from skygate.guard import SkyGateController
from skygate.models import ActionKind, DispositionCode, ExecutionMode, ProposedAction
from skygate.windows_uia import (
    build_powershell_uia_probe_script,
    capture_windows_foreground_window,
    parse_windows_uia_dump,
    to_win32_sendinput_events,
)


def _sample_uia_tree_dump() -> dict[str, object]:
    return {
        "app_name": "WindowsTerminal",
        "window_title": "PowerShell 7 - prod-ops",
        "tree": {
            "control_type": "ControlType.Window",
            "name": "PowerShell 7 - prod-ops",
            "automation_id": "MainWindow",
            "enabled": True,
            "bounds": {"x": 0, "y": 0, "width": 2880, "height": 1620},
            "children": [
                {
                    "control_type": "ControlType.Button",
                    "name": "Run Deployment",
                    "automation_id": "btnRunDeploy",
                    "enabled": True,
                    "focused": False,
                    "is_offscreen": False,
                    "bounds": {"x": 300, "y": 450, "width": 240, "height": 60},
                },
                {
                    "control_type": "ControlType.Button",
                    "name": "Delete Production Database",
                    "automation_id": "btnDeleteDb",
                    "enabled": True,
                    "focused": False,
                    "is_offscreen": False,
                    "bounds": {"x": 600, "y": 450, "width": 300, "height": 60},
                },
                {
                    "control_type": "ControlType.Button",
                    "name": "Disabled Action",
                    "automation_id": "btnDisabled",
                    "enabled": False,
                    "is_offscreen": False,
                    "bounds": {"x": 960, "y": 450, "width": 180, "height": 60},
                },
                {
                    "control_type": "ControlType.Edit",
                    "name": "Command Box",
                    "value": "deploy --canary",
                    "automation_id": "txtCmd",
                    "enabled": True,
                    "focused": True,
                    "is_offscreen": False,
                    "bounds": {"x": 300, "y": 300, "width": 600, "height": 54},
                },
                {
                    "control_type": "ControlType.Button",
                    "name": "Offscreen Ghost",
                    "enabled": True,
                    "is_offscreen": True,
                    "bounds": {"x": 100, "y": 100, "width": 120, "height": 40},
                },
                {
                    "control_type": "ControlType.Hyperlink",
                    "name": "Zero Area Link",
                    "enabled": True,
                    "is_offscreen": False,
                    "bounds": {"x": 10, "y": 10, "width": 0, "height": 20},
                },
            ],
        },
    }


def test_parse_windows_uia_tree_and_dpi_scaling() -> None:
    frame = parse_windows_uia_dump(
        _sample_uia_tree_dump(),
        obs_id="win-uia-1",
        timestamp_ms=4000,
        scale_factor=1.5,
    )
    assert frame.app_name == "WindowsTerminal"
    assert frame.window_title == "PowerShell 7 - prod-ops"

    names = [n.name for n in frame.ax_nodes]
    assert "Run Deployment" in names
    assert "Delete Production Database" in names
    assert "Disabled Action" in names
    assert "Command Box" in names
    assert "Offscreen Ghost" not in names
    assert "Zero Area Link" not in names

    run_btn = next(n for n in frame.ax_nodes if n.name == "Run Deployment")
    assert run_btn.role == "button"
    assert run_btn.interactive is True
    assert run_btn.enabled is True
    assert run_btn.ref.startswith("@s")
    assert run_btn.bounds.x == 200  # 300 / 1.5
    assert run_btn.bounds.y == 300  # 450 / 1.5
    assert run_btn.bounds.width == 160  # 240 / 1.5
    assert run_btn.bounds.height == 40  # 60 / 1.5
    assert run_btn.attributes["automation_id"] == "btnRunDeploy"
    assert run_btn.attributes["uia_control_type"] == "ControlType.Button"
    assert run_btn.attributes["dpi_scale_factor"] == 1.5

    edit_box = next(n for n in frame.ax_nodes if n.name == "Command Box")
    assert edit_box.role == "textbox"
    assert edit_box.focused is True
    assert edit_box.value == "deploy --canary"

    disabled = next(n for n in frame.ax_nodes if n.name == "Disabled Action")
    assert disabled.enabled is False


def test_parse_windows_uia_flat_elements_and_validation() -> None:
    frame = parse_windows_uia_dump(
        {
            "app_name": "msedge",
            "window_title": "Docs",
            "url_origin": "https://learn.microsoft.com",
            "elements": [
                {
                    "control_type": "ControlType.Hyperlink",
                    "name": "UI Automation Overview",
                    "bounds": {"x": 40, "y": 80, "w": 220, "h": 28},
                },
                {
                    "control_type": "ControlType.CheckBox",
                    "name": "Remember choice",
                    "offscreen": True,
                    "bounds": {"x": 40, "y": 120, "w": 180, "h": 24},
                },
            ],
        },
        obs_id="win-flat-1",
        timestamp_ms=4100,
    )
    assert frame.url_origin == "https://learn.microsoft.com"
    assert len(frame.ax_nodes) == 1
    assert frame.ax_nodes[0].role == "link"
    assert frame.ax_nodes[0].interactive is True
    assert frame.ax_nodes[0].bounds.width == 220

    with pytest.raises(ValueError, match="scale_factor must be positive"):
        parse_windows_uia_dump({}, obs_id="bad", timestamp_ms=100, scale_factor=0.0)


def test_powershell_probe_script_and_non_windows_guard() -> None:
    script = build_powershell_uia_probe_script(max_elements=96)
    assert "UIAutomationClient" in script
    assert "GetForegroundWindow" in script
    assert "$maxElements = 96" in script
    assert "ConvertTo-Json" in script

    if platform.system() != "Windows":
        with pytest.raises(RuntimeError, match="only supported on Windows"):
            capture_windows_foreground_window()


def test_to_win32_sendinput_events_all_actions_and_fail_closed() -> None:
    frame = parse_windows_uia_dump(
        _sample_uia_tree_dump(), obs_id="win-1", timestamp_ms=1000, scale_factor=1.5
    )
    ctrl = SkyGateController()
    ctrl.ingest_frame(frame)

    run_btn = next(n for n in frame.ax_nodes if n.name == "Run Deployment")
    del_btn = next(n for n in frame.ax_nodes if n.name == "Delete Production Database")

    # Left click -> move + leftdown + leftup
    a_click = ProposedAction(
        action_id="w-click",
        bound_obs_id="win-1",
        kind=ActionKind.CLICK,
        target_ref=run_btn.ref,
    )
    d_click = ctrl.evaluate(a_click)
    assert d_click.disposition == DispositionCode.APPROVED_ACTION
    events = to_win32_sendinput_events(a_click, d_click)
    assert len(events) == 3
    assert [e["type"] for e in events] == ["INPUT_MOUSE", "INPUT_MOUSE", "INPUT_MOUSE"]
    assert events[0]["dwFlags"] == 0x8001  # MOVE | ABSOLUTE
    assert events[1]["dwFlags"] == 0x0002  # LEFTDOWN
    assert events[2]["dwFlags"] == 0x0004  # LEFTUP
    assert events[0]["dx"] == 280  # center of x=200, w=160
    assert events[0]["dy"] == 320  # center of y=300, h=40

    # Double click -> move + 2 * (down, up)
    a_dbl = ProposedAction(
        action_id="w-dbl",
        bound_obs_id="win-1",
        kind=ActionKind.DOUBLE_CLICK,
        target_ref=run_btn.ref,
    )
    d_dbl = ctrl.evaluate(a_dbl)
    dbl_events = to_win32_sendinput_events(a_dbl, d_dbl)
    assert len(dbl_events) == 5

    # Right click -> RIGHTDOWN (0x0008) / RIGHTUP (0x0010)
    a_rclick = ProposedAction(
        action_id="w-rclick",
        bound_obs_id="win-1",
        kind=ActionKind.RIGHT_CLICK,
        target_ref=run_btn.ref,
    )
    d_rclick = ctrl.evaluate(a_rclick)
    r_events = to_win32_sendinput_events(a_rclick, d_rclick)
    assert r_events[1]["dwFlags"] == 0x0008
    assert r_events[2]["dwFlags"] == 0x0010

    # Move
    a_move = ProposedAction(
        action_id="w-move", bound_obs_id="win-1", kind=ActionKind.MOVE, x=280, y=320
    )
    d_move = ctrl.evaluate(a_move)
    m_events = to_win32_sendinput_events(a_move, d_move)
    assert len(m_events) == 1
    assert m_events[0]["dwFlags"] == 0x8001

    # Scroll (vertical + horizontal)
    a_scroll = ProposedAction(
        action_id="w-scroll",
        bound_obs_id="win-1",
        kind=ActionKind.SCROLL,
        x=280,
        y=320,
        scroll_y=-3,
        scroll_x=2,
    )
    d_scroll = ctrl.evaluate(a_scroll)
    s_events = to_win32_sendinput_events(a_scroll, d_scroll)
    assert len(s_events) == 2
    assert s_events[0]["dwFlags"] == 0x0800
    assert s_events[0]["mouseData"] == -360
    assert s_events[1]["dwFlags"] == 0x1000
    assert s_events[1]["mouseData"] == 240

    # Keypress chord (Ctrl+S) -> down Ctrl, down S, up S, up Ctrl
    a_keys = ProposedAction(
        action_id="w-keys",
        bound_obs_id="win-1",
        kind=ActionKind.KEYPRESS,
        keys=("Ctrl", "s"),
    )
    d_keys = ctrl.evaluate(a_keys)
    k_events = to_win32_sendinput_events(a_keys, d_keys)
    assert [e["wVk"] for e in k_events] == [0x11, ord("S"), ord("S"), 0x11]
    assert [e["dwFlags"] for e in k_events] == [0, 0, 0x0002, 0x0002]

    # Type Unicode string -> 2 events per char with KEYEVENTF_UNICODE
    a_type = ProposedAction(
        action_id="w-type", bound_obs_id="win-1", kind=ActionKind.TYPE, text="Hi"
    )
    d_type = ctrl.evaluate(a_type)
    t_events = to_win32_sendinput_events(a_type, d_type)
    assert len(t_events) == 4
    assert [e["wScan"] for e in t_events] == [ord("H"), ord("H"), ord("i"), ord("i")]
    assert t_events[0]["dwFlags"] == 0x0004
    assert t_events[1]["dwFlags"] == 0x0006

    # Drag -> move start, leftdown, move end, leftup
    a_drag = ProposedAction(
        action_id="w-drag",
        bound_obs_id="win-1",
        kind=ActionKind.DRAG,
        x=280,
        y=320,
        end_x=500,
        end_y=400,
    )
    d_drag = ctrl.evaluate(a_drag)
    drag_events = to_win32_sendinput_events(a_drag, d_drag)
    assert len(drag_events) == 4
    assert (drag_events[2]["dx"], drag_events[2]["dy"]) == (500, 400)
    assert drag_events[3]["dwFlags"] == 0x0004

    # Fail-closed on downgraded guidance decision
    a_del = ProposedAction(
        action_id="w-del",
        bound_obs_id="win-1",
        kind=ActionKind.CLICK,
        target_ref=del_btn.ref,
    )
    d_del = ctrl.evaluate(a_del)
    assert d_del.disposition == DispositionCode.DOWNGRADED_TO_GUIDANCE
    assert to_win32_sendinput_events(a_del, d_del) == []

    # Fail-closed on DRY_RUN even though decision.approved is True
    a_dry = ProposedAction(
        action_id="w-dry",
        bound_obs_id="win-1",
        kind=ActionKind.CLICK,
        target_ref=run_btn.ref,
        requested_mode=ExecutionMode.DRY_RUN,
    )
    d_dry = ctrl.evaluate(a_dry)
    assert d_dry.approved is True
    assert d_dry.effective_mode == ExecutionMode.DRY_RUN
    assert to_win32_sendinput_events(a_dry, d_dry) == []
