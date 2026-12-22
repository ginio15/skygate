"""Skydive-style Dual-Mode Guidance Overlay builder and standalone SVG HUD renderer."""

from __future__ import annotations

from html import escape

from skygate.models import FusedTarget, GuidanceOverlay, ProposedAction


def build_guidance_overlay(
    action: ProposedAction,
    fused: FusedTarget | None,
    *,
    safety_reason: str,
    badge_label: str = "GUIDANCE MODE",
) -> GuidanceOverlay:
    """Synthesize an interactive human-in-the-loop guidance callout instead of executing autonomously."""
    target_desc = "target control"
    if fused is not None:
        if fused.name and fused.role:
            target_desc = f"{fused.role} '{fused.name}'"
        elif fused.name:
            target_desc = f"'{fused.name}'"
        elif fused.matched_ref:
            target_desc = fused.matched_ref
        else:
            target_desc = f"point ({fused.resolved_x}, {fused.resolved_y})"

    step_title = f"Review before {action.kind.value.replace('_', ' ')}: {target_desc}"
    if action.intent:
        instruction = (
            f"Proposed step: {action.intent}. Verify {target_desc} and perform the action manually."
        )
    else:
        instruction = f"Verify {target_desc} and confirm the {action.kind.value.replace('_', ' ')} action manually."

    target_point = (fused.resolved_x, fused.resolved_y) if fused is not None else None
    spotlight = fused.anchor_bounds if fused is not None else None

    return GuidanceOverlay(
        step_title=step_title,
        instruction=instruction,
        spotlight_bounds=spotlight,
        target_point=target_point,
        badge_label=badge_label,
        safety_reason=safety_reason,
    )


def render_guidance_svg(
    overlay: GuidanceOverlay,
    *,
    width: int = 1280,
    height: int = 800,
) -> str:
    """Render a standalone, zero-dependency SVG HUD overlay for Skydive-style visual guidance."""
    pad = 8
    spotlight_cutout = ""
    spotlight_ring = ""

    if overlay.spotlight_bounds is not None:
        b = overlay.spotlight_bounds
        sx = max(0, b.x - pad)
        sy = max(0, b.y - pad)
        sw = min(width - sx, b.width + pad * 2)
        sh = min(height - sy, b.height + pad * 2)
        spotlight_cutout = (
            f'<rect x="{sx}" y="{sy}" width="{sw}" height="{sh}" rx="10" fill="black"/>'
        )
        spotlight_ring = (
            f'<rect x="{sx}" y="{sy}" width="{sw}" height="{sh}" rx="10" '
            f'fill="none" stroke="#38BDF8" stroke-width="3"/>'
        )
        anchor_x = sx
        anchor_y = sy + sh + 16
    elif overlay.target_point is not None:
        anchor_x, anchor_y = overlay.target_point
        anchor_y += 28
    else:
        anchor_x, anchor_y = 40, 40

    reticle = ""
    if overlay.target_point is not None:
        tx, ty = overlay.target_point
        reticle = (
            f'<circle cx="{tx}" cy="{ty}" r="16" fill="none" stroke="#38BDF8" stroke-width="2.5" opacity="0.85"/>'
            f'<circle cx="{tx}" cy="{ty}" r="5" fill="#38BDF8"/>'
        )

    card_w = 460
    card_h = 128
    card_x = max(16, min(width - card_w - 16, anchor_x))
    card_y = anchor_y
    if card_y + card_h + 16 > height:
        card_y = max(16, height - card_h - 24)

    badge = escape(overlay.badge_label)
    title = escape(overlay.step_title[:72])
    instr = escape(overlay.instruction[:92])
    reason = escape(overlay.safety_reason[:92])

    return "\n".join(
        [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}">',
            "  <defs>",
            '    <mask id="skygate-spotlight">',
            f'      <rect width="{width}" height="{height}" fill="white"/>',
            f"      {spotlight_cutout}" if spotlight_cutout else "",
            "    </mask>",
            "  </defs>",
            f'  <rect width="{width}" height="{height}" fill="rgba(15, 23, 42, 0.45)" mask="url(#skygate-spotlight)"/>',
            f"  {spotlight_ring}" if spotlight_ring else "",
            f"  {reticle}" if reticle else "",
            f'  <g transform="translate({card_x}, {card_y})">',
            f'    <rect width="{card_w}" height="{card_h}" rx="12" fill="#0F172A" stroke="#38BDF8" stroke-width="1.5"/>',
            '    <rect x="14" y="12" width="132" height="22" rx="6" fill="#0369A1"/>',
            f'    <text x="24" y="27" fill="#E0F2FE" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="11" font-weight="700">{badge}</text>',
            f'    <text x="14" y="56" fill="#F8FAFC" font-family="system-ui, -apple-system, sans-serif" font-size="14" font-weight="600">{title}</text>',
            f'    <text x="14" y="80" fill="#CBD5E1" font-family="system-ui, -apple-system, sans-serif" font-size="12">{instr}</text>',
            f'    <text x="14" y="106" fill="#7DD3FC" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="11">Reason: {reason}</text>',
            "  </g>",
            "</svg>",
        ]
    )
