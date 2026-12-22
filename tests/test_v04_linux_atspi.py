"""Unit tests for v0.4.0 Linux AT-SPI2 D-Bus producer and Wayland XDG Desktop Portal compiler."""

from __future__ import annotations

import ast
import platform

import pytest

from skygate import (
    ActionKind,
    DispositionCode,
    ExecutionMode,
    ProposedAction,
    SkyGateController,
    WaylandPortalContext,
    build_atspi_probe_script,
    capture_linux_active_window,
    parse_atspi_tree,
    to_wayland_portal_calls,
)


def _sample_atspi_payload() -> dict[str, object]:
    return {
        "app_name": "GNOME Terminal",
        "window_title": "sandbox-ubuntu-24",
        "tree": {
            "role": "frame",
            "name": "sandbox-ubuntu-24",
            "states": ["active", "showing", "visible", "enabled", "sensitive"],
            "bounds": {"x": 0, "y": 0, "width": 2560, "height": 1600},
            "children": [
                {
                    "role": "push button",
                    "name": "Run Suite",
                    "states": ["showing", "visible", "enabled", "sensitive"],
                    "bounds": {"x": 200, "y": 400, "width": 320, "height": 80},
                },
                {
                    "role": "push button",
                    "name": "Delete Snapshot",
                    "states": ["showing", "visible", "enabled", "sensitive"],
                    "bounds": {"x": 600, "y": 400, "width": 360, "height": 80},
                },
                {
                    "role": "push button",
                    "name": "Disabled Deploy",
                    "states": ["showing", "visible"],
                    "bounds": {"x": 1000, "y": 400, "width": 300, "height": 80},
                },
                {
                    "role": "push button",
                    "name": "Defunct Ghost",
                    "states": ["showing", "visible", "enabled", "sensitive", "defunct"],
                    "bounds": {"x": 100, "y": 100, "width": 100, "height": 40},
                },
                {
                    "role": "push button",
                    "name": "Hidden Tab Button",
                    "states": ["enabled", "sensitive"],
                    "bounds": {"x": 100, "y": 200, "width": 100, "height": 40},
                },
                {
                    "role": "entry",
                    "name": "Command Input",
                    "value": "pytest -q",
                    "states": ["showing", "visible", "enabled", "sensitive", "focused"],
                    "bounds": {"x": 200, "y": 200, "width": 800, "height": 72},
                },
            ],
        },
    }


def test_parse_atspi_recursive_tree_and_wayland_hidpi_scaling() -> None:
    portal = WaylandPortalContext(
        session_handle="/org/freedesktop/portal/desktop/session/1_77/skygate",
        compositor="mutter-wayland",
        scale_factor=2.0,
        window_offset_x=10,
        window_offset_y=20,
    )
    frame = parse_atspi_tree(
        _sample_atspi_payload(),
        obs_id="atspi-1",
        timestamp_ms=5000,
        portal=portal,
    )
    assert frame.app_name == "GNOME Terminal"
    names = [n.name for n in frame.ax_nodes]
    assert "Run Suite" in names
    assert "Delete Snapshot" in names
    assert "Disabled Deploy" in names
    assert "Command Input" in names
    assert "Defunct Ghost" not in names
    assert "Hidden Tab Button" not in names

    run_btn = next(n for n in frame.ax_nodes if n.name == "Run Suite")
    assert run_btn.role == "button"
    assert run_btn.enabled is True
    assert run_btn.ref.startswith("@s")
    assert run_btn.bounds.x == 110  # 200 / 2 + 10
    assert run_btn.bounds.y == 220  # 400 / 2 + 20
    assert run_btn.bounds.width == 160
    assert run_btn.bounds.height == 40
    assert run_btn.attributes["compositor"] == "mutter-wayland"

    disabled_btn = next(n for n in frame.ax_nodes if n.name == "Disabled Deploy")
    assert disabled_btn.enabled is False

    entry = next(n for n in frame.ax_nodes if n.name == "Command Input")
    assert entry.role == "textbox"
    assert entry.focused is True
    assert entry.value == "pytest -q"


def test_parse_atspi_flat_elements_fallback() -> None:
    frame = parse_atspi_tree(
        {
            "app_name": "Firefox",
            "window_title": "Docs",
            "elements": [
                {
                    "role": "link",
                    "name": "API Reference",
                    "bounds": {"x": 40, "y": 80, "width": 140, "height": 28},
                },
                {
                    "role": "push button",
                    "name": "Zero Area",
                    "bounds": {"x": 0, "y": 0, "width": 0, "height": 20},
                },
            ],
        },
        obs_id="atspi-flat",
        timestamp_ms=1234,
    )
    assert len(frame.ax_nodes) == 1
    assert frame.ax_nodes[0].role == "link"
    assert frame.ax_nodes[0].interactive is True


def test_atspi_probe_script_parses_and_guards_non_linux() -> None:
    script = build_atspi_probe_script(max_elements=80, max_depth=8)
    tree = ast.parse(script)
    assert tree is not None
    assert "MAX_ELEMENTS = 80" in script
    assert "MAX_DEPTH = 8" in script

    if platform.system() != "Linux":
        with pytest.raises(RuntimeError, match="only supported on Linux"):
            capture_linux_active_window()


def test_to_wayland_portal_calls_fail_closed_and_emits_dbus_actions() -> None:
    session = "/org/freedesktop/portal/desktop/session/1_77/skygate"
    frame = parse_atspi_tree(_sample_atspi_payload(), obs_id="wl-1", timestamp_ms=1000)
    ctrl = SkyGateController()
    ctrl.ingest_frame(frame)

    run_btn = next(n for n in frame.ax_nodes if n.name == "Run Suite")
    del_btn = next(n for n in frame.ax_nodes if n.name == "Delete Snapshot")

    # Approved click emits motion + press + release
    a_click = ProposedAction(
        action_id="wl-click",
        bound_obs_id="wl-1",
        kind=ActionKind.CLICK,
        target_ref=run_btn.ref,
    )
    d_click = ctrl.evaluate(a_click)
    assert d_click.disposition == DispositionCode.APPROVED_ACTION
    calls = to_wayland_portal_calls(a_click, d_click, session_handle=session, stream_node_id=9)
    assert [c["method"] for c in calls] == [
        "NotifyPointerMotionAbsolute",
        "NotifyPointerButton",
        "NotifyPointerButton",
    ]
    assert calls[0]["params"]["stream"] == 9
    assert calls[1]["params"]["button"] == 272
    assert calls[1]["params"]["state"] == 1
    assert calls[2]["params"]["state"] == 0

    # Right click uses evdev 273
    a_rclick = ProposedAction(
        action_id="wl-rclick",
        bound_obs_id="wl-1",
        kind=ActionKind.RIGHT_CLICK,
        target_ref=run_btn.ref,
    )
    d_rclick = ctrl.evaluate(a_rclick)
    rcalls = to_wayland_portal_calls(a_rclick, d_rclick, session_handle=session)
    assert rcalls[1]["params"]["button"] == 273

    # Scroll, keypress, type, move, drag
    a_scroll = ProposedAction(
        action_id="wl-scroll",
        bound_obs_id="wl-1",
        kind=ActionKind.SCROLL,
        target_ref=run_btn.ref,
        scroll_y=3,
        scroll_x=-1,
    )
    d_scroll = ctrl.evaluate(a_scroll)
    assert len(to_wayland_portal_calls(a_scroll, d_scroll, session_handle=session)) == 2

    a_key = ProposedAction(
        action_id="wl-key", bound_obs_id="wl-1", kind=ActionKind.KEYPRESS, keys=("Ctrl", "Enter")
    )
    d_key = ctrl.evaluate(a_key)
    kcalls = to_wayland_portal_calls(a_key, d_key, session_handle=session)
    assert [c["params"]["state"] for c in kcalls] == [1, 1, 0, 0]
    assert kcalls[0]["params"]["keysym"] == 0xFFE3
    assert kcalls[1]["params"]["keysym"] == 0xFF0D

    a_type = ProposedAction(
        action_id="wl-type", bound_obs_id="wl-1", kind=ActionKind.TYPE, text="ok"
    )
    d_type = ctrl.evaluate(a_type)
    assert len(to_wayland_portal_calls(a_type, d_type, session_handle=session)) == 4

    a_move = ProposedAction(
        action_id="wl-move", bound_obs_id="wl-1", kind=ActionKind.MOVE, x=50, y=60
    )
    d_move = ctrl.evaluate(a_move)
    assert len(to_wayland_portal_calls(a_move, d_move, session_handle=session)) == 1

    a_drag = ProposedAction(
        action_id="wl-drag",
        bound_obs_id="wl-1",
        kind=ActionKind.DRAG,
        x=50,
        y=60,
        end_x=150,
        end_y=160,
    )
    d_drag = ctrl.evaluate(a_drag)
    assert len(to_wayland_portal_calls(a_drag, d_drag, session_handle=session)) == 4

    # Fail-closed: Guidance downgrade emits []
    a_del = ProposedAction(
        action_id="wl-del",
        bound_obs_id="wl-1",
        kind=ActionKind.CLICK,
        target_ref=del_btn.ref,
    )
    d_del = ctrl.evaluate(a_del)
    assert d_del.disposition == DispositionCode.DOWNGRADED_TO_GUIDANCE
    assert to_wayland_portal_calls(a_del, d_del, session_handle=session) == []

    # Fail-closed: Dry-run emits []
    a_dry = ProposedAction(
        action_id="wl-dry",
        bound_obs_id="wl-1",
        kind=ActionKind.CLICK,
        target_ref=run_btn.ref,
        requested_mode=ExecutionMode.DRY_RUN,
    )
    d_dry = ctrl.evaluate(a_dry)
    assert d_dry.disposition == DispositionCode.APPROVED_DRY_RUN
    assert to_wayland_portal_calls(a_dry, d_dry, session_handle=session) == []
