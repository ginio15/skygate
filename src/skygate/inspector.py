"""Self-contained interactive HTML5 Trajectory & Skydive Guidance HUD Time-Travel Inspector."""

from __future__ import annotations

import json
from collections.abc import Mapping
from html import escape
from typing import Any

from skygate.models import ObservationFrame
from skygate.trace import TraceLedger


def _serialize_step_payload(
    ledger: TraceLedger,
    frames: Mapping[str, ObservationFrame],
) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    for entry in ledger.entries:
        frame = frames.get(entry.frame_obs_id)
        nodes = []
        vw, vh = 1280, 800
        app_name = "Unknown"
        window_title = ""
        url_origin = None
        if frame is not None:
            vw, vh = frame.viewport_width, frame.viewport_height
            app_name = frame.app_name
            window_title = frame.window_title
            url_origin = frame.url_origin
            for node in frame.ax_nodes:
                nodes.append(
                    {
                        "ref": node.ref,
                        "role": node.role,
                        "name": node.name,
                        "enabled": node.enabled,
                        "bounds": node.bounds.model_dump(),
                    }
                )
        steps.append(
            {
                "seq": entry.seq,
                "entry_hash": entry.entry_hash[:16],
                "prev_hash": entry.prev_hash[:16],
                "obs_id": entry.frame_obs_id,
                "app_name": app_name,
                "window_title": window_title,
                "url_origin": url_origin,
                "viewport": {"width": vw, "height": vh},
                "nodes": nodes,
                "action": entry.action.model_dump(mode="json"),
                "decision": entry.decision.model_dump(mode="json"),
            }
        )
    return steps


def render_trace_inspector_html(
    ledger: TraceLedger,
    frames: Mapping[str, ObservationFrame],
    *,
    title: str = "SkyGate CUA Trajectory Inspector",
) -> str:
    """Render a zero-CDN interactive HTML5 time-travel debugger for a SkyGate TraceLedger."""
    verified = ledger.verify_integrity()
    steps_data = _serialize_step_payload(ledger, frames)
    safe_json = json.dumps(steps_data).replace("</", "<\\/")
    safe_title = escape(title)
    badge_text = "SHA-256 CHAIN VERIFIED" if verified else "CHAIN INTEGRITY FAILED"
    badge_cls = "ok" if verified else "err"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{safe_title}</title>
  <style>
    :root {{ --bg:#0b1120; --panel:#111827; --border:#1f2937; --text:#f8fafc; --muted:#94a3b8; --sky:#38bdf8; --ok:#22c55e; --warn:#f59e0b; --err:#ef4444; }}
    * {{ box-sizing:border-box; }}
    body {{ margin:0; font-family:system-ui,-apple-system,sans-serif; background:var(--bg); color:var(--text); }}
    header {{ display:flex; align-items:center; justify-content:space-between; padding:14px 22px; border-bottom:1px solid var(--border); background:#0f172a; }}
    h1 {{ margin:0; font-size:17px; font-weight:700; letter-spacing:0.2px; }}
    .pill {{ padding:4px 10px; border-radius:999px; font-size:11px; font-family:ui-monospace,monospace; font-weight:700; }}
    .pill.ok {{ background:rgba(34,197,94,0.16); color:#86efac; border:1px solid rgba(34,197,94,0.4); }}
    .pill.err {{ background:rgba(239,68,68,0.16); color:#fca5a5; border:1px solid rgba(239,68,68,0.4); }}
    .layout {{ display:grid; grid-template-columns:340px 1fr; min-height:calc(100vh - 54px); }}
    .sidebar {{ border-right:1px solid var(--border); padding:14px; overflow-y:auto; background:var(--panel); }}
    .filters {{ display:flex; flex-wrap:wrap; gap:6px; margin-bottom:12px; }}
    .filters button {{ background:#1e293b; color:var(--text); border:1px solid #334155; border-radius:6px; padding:4px 9px; font-size:11px; cursor:pointer; }}
    .filters button.active {{ border-color:var(--sky); color:var(--sky); }}
    .step-item {{ padding:10px; border:1px solid var(--border); border-radius:8px; margin-bottom:8px; cursor:pointer; background:#0f172a; }}
    .step-item.selected {{ border-color:var(--sky); box-shadow:0 0 0 1px var(--sky); }}
    .step-code {{ font-family:ui-monospace,monospace; font-size:11px; font-weight:700; }}
    .c-ok {{ color:var(--ok); }} .c-warn {{ color:var(--warn); }} .c-err {{ color:var(--err); }}
    .main {{ padding:18px 22px; display:flex; flex-direction:column; gap:14px; }}
    .viewport-box {{ background:#020617; border:1px solid var(--border); border-radius:10px; padding:12px; }}
    svg {{ width:100%; height:auto; max-height:460px; display:block; background:#0f172a; border-radius:6px; }}
    .meta-grid {{ display:grid; grid-template-columns:1fr 1fr; gap:12px; }}
    .card {{ background:var(--panel); border:1px solid var(--border); border-radius:10px; padding:12px; }}
    .card h3 {{ margin:0 0 8px 0; font-size:13px; color:var(--sky); text-transform:uppercase; letter-spacing:0.6px; }}
    pre {{ margin:0; font-family:ui-monospace,monospace; font-size:11.5px; color:#cbd5e1; white-space:pre-wrap; word-break:break-word; }}
  </style>
</head>
<body>
  <header>
    <h1>{safe_title}</h1>
    <span class="pill {badge_cls}">{badge_text} ({len(steps_data)} steps)</span>
  </header>
  <div class="layout">
    <aside class="sidebar">
      <div class="filters" id="filters"></div>
      <div id="step-list"></div>
    </aside>
    <main class="main">
      <div class="viewport-box">
        <div id="frame-caption" style="font-size:12px;color:#94a3b8;margin-bottom:8px;"></div>
        <svg id="stage" viewBox="0 0 1280 800"></svg>
      </div>
      <div class="meta-grid">
        <div class="card"><h3>Gate Decision</h3><pre id="decision-json"></pre></div>
        <div class="card"><h3>Proposed Action &amp; Hash Chain</h3><pre id="action-json"></pre></div>
      </div>
    </main>
  </div>
  <script>
    const STEPS = {safe_json};
    let activeFilter = "ALL";
    let selectedSeq = STEPS.length ? STEPS[0].seq : null;

    function clsFor(disp) {{
      if (disp.startsWith("APPROVED")) return "c-ok";
      if (disp === "DOWNGRADED_TO_GUIDANCE") return "c-warn";
      return "c-err";
    }}

    function renderFilters() {{
      const el = document.getElementById("filters");
      const modes = ["ALL", "APPROVED", "GUIDANCE", "BLOCKED"];
      el.innerHTML = "";
      modes.forEach(m => {{
        const btn = document.createElement("button");
        btn.textContent = m;
        if (m === activeFilter) btn.classList.add("active");
        btn.onclick = () => {{ activeFilter = m; renderList(); }};
        el.appendChild(btn);
      }});
    }}

    function matchesFilter(s) {{
      const d = s.decision.disposition;
      if (activeFilter === "ALL") return true;
      if (activeFilter === "APPROVED") return d.startsWith("APPROVED");
      if (activeFilter === "GUIDANCE") return d === "DOWNGRADED_TO_GUIDANCE";
      return !d.startsWith("APPROVED") && d !== "DOWNGRADED_TO_GUIDANCE";
    }}

    function renderList() {{
      const el = document.getElementById("step-list");
      el.innerHTML = "";
      STEPS.filter(matchesFilter).forEach(s => {{
        const div = document.createElement("div");
        div.className = "step-item" + (s.seq === selectedSeq ? " selected" : "");
        const disp = s.decision.disposition;
        div.innerHTML = `<div class="step-code ${{clsFor(disp)}}">#${{s.seq + 1}} ${{disp}}</div>` +
          `<div style="font-size:12px;margin-top:4px;">${{s.action.kind}} · ${{s.action.action_id}}</div>` +
          `<div style="font-size:11px;color:#94a3b8;margin-top:2px;">${{s.decision.latency_us}} µs · ${{s.obs_id}}</div>`;
        div.onclick = () => {{ selectedSeq = s.seq; renderList(); renderStage(); }};
        el.appendChild(div);
      }});
    }}

    function esc(t) {{
      return String(t || "").replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");
    }}

    function renderStage() {{
      const s = STEPS.find(x => x.seq === selectedSeq);
      if (!s) return;
      const vw = s.viewport.width || 1280;
      const vh = s.viewport.height || 800;
      const svg = document.getElementById("stage");
      svg.setAttribute("viewBox", `0 0 ${{vw}} ${{vh}}`);
      document.getElementById("frame-caption").textContent =
        `${{s.app_name}} — ${{s.window_title || "(untitled)"}} ${{s.url_origin ? "[" + s.url_origin + "]" : ""}} | obs=${{s.obs_id}} | chain=${{s.prev_hash}}.. -> ${{s.entry_hash}}..`;

      let parts = [];
      for (const n of s.nodes) {{
        const b = n.bounds;
        const stroke = n.enabled ? "#475569" : "#334155";
        parts.push(`<rect x="${{b.x}}" y="${{b.y}}" width="${{b.width}}" height="${{b.height}}" rx="6" fill="rgba(56,189,248,0.06)" stroke="${{stroke}}" stroke-width="1.5"/>`);
        parts.push(`<text x="${{b.x + 6}}" y="${{b.y + 16}}" fill="#94a3b8" font-size="11" font-family="monospace">${{esc(n.ref)}} ${{esc(n.name)}}</text>`);
      }}
      const ft = s.decision.fused_target;
      if (ft) {{
        const color = s.decision.disposition === "DOWNGRADED_TO_GUIDANCE" ? "#f59e0b" : (s.decision.approved ? "#22c55e" : "#ef4444");
        if (ft.anchor_bounds) {{
          const ab = ft.anchor_bounds;
          parts.push(`<rect x="${{ab.x - 4}}" y="${{ab.y - 4}}" width="${{ab.width + 8}}" height="${{ab.height + 8}}" rx="8" fill="none" stroke="${{color}}" stroke-width="3"/>`);
        }}
        parts.push(`<circle cx="${{ft.resolved_x}}" cy="${{ft.resolved_y}}" r="14" fill="none" stroke="${{color}}" stroke-width="2.5"/>`);
        parts.push(`<circle cx="${{ft.resolved_x}}" cy="${{ft.resolved_y}}" r="4" fill="${{color}}"/>`);
      }}
      const hud = s.decision.guidance_overlay;
      if (hud) {{
        parts.push(`<rect x="24" y="${{vh - 110}}" width="620" height="86" rx="10" fill="rgba(15,23,42,0.95)" stroke="#f59e0b" stroke-width="2"/>`);
        parts.push(`<text x="40" y="${{vh - 82}}" fill="#fbbf24" font-size="13" font-weight="700" font-family="monospace">SKYDIVE GUIDANCE MODE: ${{esc(hud.step_title)}}</text>`);
        parts.push(`<text x="40" y="${{vh - 56}}" fill="#e2e8f0" font-size="12">${{esc(hud.instruction)}}</text>`);
        parts.push(`<text x="40" y="${{vh - 36}}" fill="#94a3b8" font-size="11" font-family="monospace">Reason: ${{esc(hud.safety_reason)}}</text>`);
      }}
      svg.innerHTML = parts.join("");
      document.getElementById("decision-json").textContent = JSON.stringify(s.decision, null, 2);
      document.getElementById("action-json").textContent = JSON.stringify({{
        entry_hash: s.entry_hash,
        prev_hash: s.prev_hash,
        action: s.action
      }}, null, 2);
    }}

    renderFilters();
    renderList();
    renderStage();
  </script>
</body>
</html>
"""
