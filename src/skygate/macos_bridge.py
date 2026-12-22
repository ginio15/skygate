"""Native macOS Accessibility (JXA / System Events) probe generator and JSON UI dump ingester."""

from __future__ import annotations

import json
import platform
import subprocess
import time
from typing import Any

from skygate.models import AXNode, ObservationFrame, Rect
from skygate.snapshot import build_observation_frame

_MACOS_ROLE_NORMALIZE: dict[str, str] = {
    "AXButton": "button",
    "AXTextField": "textbox",
    "AXTextArea": "textbox",
    "AXCheckBox": "checkbox",
    "AXRadioButton": "radio",
    "AXPopUpButton": "combobox",
    "AXMenuItem": "menuitem",
    "AXLink": "link",
    "AXTab": "tab",
    "AXSlider": "slider",
    "AXRow": "treeitem",
}


def build_jxa_ax_probe_script(*, max_elements: int = 120) -> str:
    """Return a JavaScript for Automation (osascript -l JavaScript) accessibility probe script."""
    return f"""
(() => {{
  const se = Application("System Events");
  const procs = se.applicationProcesses.whose({{ frontmost: true }})();
  if (!procs || procs.length === 0) {{
    return JSON.stringify({{ app_name: "Unknown", window_title: "", elements: [] }});
  }}
  const proc = procs[0];
  const appName = proc.name();
  let winTitle = "";
  const elements = [];
  try {{
    const wins = proc.windows();
    if (wins && wins.length > 0) {{
      const win = wins[0];
      winTitle = win.name() || "";
      const raw = win.entireContents();
      const limit = Math.min(raw.length, {int(max_elements)});
      for (let i = 0; i < limit; i++) {{
        try {{
          const el = raw[i];
          const role = el.role();
          const pos = el.position();
          const sz = el.size();
          if (!pos || !sz || sz[0] <= 0 || sz[1] <= 0) continue;
          elements.push({{
            role: String(role || ""),
            name: String(el.title() || el.description() || ""),
            value: String(el.value() || ""),
            enabled: Boolean(el.enabled()),
            focused: Boolean(el.focused()),
            bounds: {{ x: pos[0], y: pos[1], width: sz[0], height: sz[1] }}
          }});
        }} catch (_inner) {{}}
      }}
    }}
  }} catch (_err) {{}}
  return JSON.stringify({{ app_name: appName, window_title: winTitle, elements }});
}})();
""".strip()


def parse_macos_ui_dump(
    dump: dict[str, Any],
    *,
    obs_id: str,
    timestamp_ms: int,
    viewport_width: int = 1920,
    viewport_height: int = 1080,
) -> ObservationFrame:
    """Convert a macOS System Events / AXUIElement JSON dump into an ETag-scoped ObservationFrame."""
    app_name = str(dump.get("app_name") or "macOSApp")
    window_title = str(dump.get("window_title") or "")
    raw_elements = dump.get("elements") or []

    ax_nodes: list[AXNode] = []
    for idx, el in enumerate(raw_elements, start=1):
        b = el.get("bounds") or {}
        width = max(0, int(b.get("width", 0)))
        height = max(0, int(b.get("height", 0)))
        if width == 0 or height == 0:
            continue
        raw_role = str(el.get("role", "generic"))
        norm_role = _MACOS_ROLE_NORMALIZE.get(
            raw_role, raw_role.removeprefix("AX").lower() or "generic"
        )
        ax_nodes.append(
            AXNode(
                ref=f"@e{idx}",
                role=norm_role,
                name=str(el.get("name", "")),
                value=str(el.get("value", "")),
                bounds=Rect(x=int(b.get("x", 0)), y=int(b.get("y", 0)), width=width, height=height),
                enabled=bool(el.get("enabled", True)),
                focused=bool(el.get("focused", False)),
                interactive=norm_role in set(_MACOS_ROLE_NORMALIZE.values()),
                attributes={"ax_role": raw_role},
            )
        )

    return build_observation_frame(
        obs_id=obs_id,
        timestamp_ms=timestamp_ms,
        app_name=app_name,
        window_title=window_title,
        url_origin=None,
        viewport_width=viewport_width,
        viewport_height=viewport_height,
        ax_nodes=ax_nodes,
        scope_refs=True,
    )


def capture_macos_frontmost_window(
    *,
    obs_id: str = "macos-live",
    max_elements: int = 120,
    timeout_sec: float = 3.0,
) -> ObservationFrame:
    """Capture the frontmost macOS window via JXA System Events (requires macOS Accessibility permission)."""
    if platform.system() != "Darwin":
        raise RuntimeError("capture_macos_frontmost_window is only supported on macOS (Darwin).")
    script = build_jxa_ax_probe_script(max_elements=max_elements)
    proc = subprocess.run(
        ["osascript", "-l", "JavaScript", "-e", script],
        capture_output=True,
        text=True,
        timeout=timeout_sec,
        check=True,
    )
    dump = json.loads(proc.stdout.strip() or "{}")
    return parse_macos_ui_dump(dump, obs_id=obs_id, timestamp_ms=int(time.time() * 1000))
