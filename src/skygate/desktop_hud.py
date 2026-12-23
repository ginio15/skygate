"""Native macOS click-through Skydive Spotlight HUD launcher with cross-platform SVG/HTML fallback."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import webbrowser
from pathlib import Path

from skygate.guidance import render_guidance_svg
from skygate.models import GuidanceOverlay


def build_macos_swift_hud_script(
    overlay: GuidanceOverlay,
    *,
    duration_sec: float = 3.5,
) -> str:
    """Build a self-contained AppKit Swift script that renders a click-through floating HUD on macOS."""
    bounds = overlay.spotlight_bounds
    rx = bounds.x if bounds is not None else 420
    ry = bounds.y if bounds is not None else 240
    rw = bounds.width if bounds is not None else 220
    rh = bounds.height if bounds is not None else 44

    badge_json = json.dumps(overlay.badge_label)
    title_json = json.dumps(overlay.step_title)
    instr_json = json.dumps(overlay.instruction)
    clamped_duration = max(0.5, min(float(duration_sec), 30.0))

    return f"""import AppKit
import Foundation

final class SpotlightView: NSView {{
    let targetRect: NSRect
    let badge: String
    let titleText: String
    let instrText: String

    init(frame: NSRect, targetRect: NSRect, badge: String, titleText: String, instrText: String) {{
        self.targetRect = targetRect
        self.badge = badge
        self.titleText = titleText
        self.instrText = instrText
        super.init(frame: frame)
    }}

    required init?(coder: NSCoder) {{ fatalError() }}

    override func draw(_ dirtyRect: NSRect) {{
        NSColor(calibratedRed: 0.03, green: 0.05, blue: 0.10, alpha: 0.42).setFill()
        let backdrop = NSBezierPath(rect: bounds)
        let cutout = NSBezierPath(roundedRect: targetRect.insetBy(dx: -8, dy: -8), xRadius: 10, yRadius: 10)
        backdrop.append(cutout)
        backdrop.windingRule = .evenOdd
        backdrop.fill()

        NSColor(calibratedRed: 0.96, green: 0.62, blue: 0.04, alpha: 0.95).setStroke()
        cutout.lineWidth = 3.0
        cutout.stroke()

        let bannerY = max(24.0, targetRect.minY - 86.0)
        let bannerRect = NSRect(x: max(24.0, targetRect.minX - 8.0), y: bannerY, width: 460.0, height: 70.0)
        NSColor(calibratedRed: 0.06, green: 0.09, blue: 0.17, alpha: 0.94).setFill()
        let bannerPath = NSBezierPath(roundedRect: bannerRect, xRadius: 10, yRadius: 10)
        bannerPath.fill()
        NSColor(calibratedRed: 0.96, green: 0.62, blue: 0.04, alpha: 0.85).setStroke()
        bannerPath.lineWidth = 1.5
        bannerPath.stroke()

        let badgeAttrs: [NSAttributedString.Key: Any] = [
            .font: NSFont.boldSystemFont(ofSize: 11),
            .foregroundColor: NSColor(calibratedRed: 0.98, green: 0.75, blue: 0.14, alpha: 1.0),
        ]
        let titleAttrs: [NSAttributedString.Key: Any] = [
            .font: NSFont.boldSystemFont(ofSize: 13),
            .foregroundColor: NSColor.white,
        ]
        let instrAttrs: [NSAttributedString.Key: Any] = [
            .font: NSFont.systemFont(ofSize: 11),
            .foregroundColor: NSColor(calibratedWhite: 0.82, alpha: 1.0),
        ]
        ("[ " + badge + " ]").draw(at: NSPoint(x: bannerRect.minX + 12, y: bannerRect.maxY - 20), withAttributes: badgeAttrs)
        titleText.draw(at: NSPoint(x: bannerRect.minX + 12, y: bannerRect.maxY - 40), withAttributes: titleAttrs)
        instrText.draw(at: NSPoint(x: bannerRect.minX + 12, y: bannerRect.maxY - 58), withAttributes: instrAttrs)
    }}
}}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let screenFrame = NSScreen.main?.frame ?? NSRect(x: 0, y: 0, width: 1280, height: 800)
let flippedY = max(20.0, screenFrame.height - {ry + rh}.0)
let targetRect = NSRect(x: {rx}.0, y: flippedY, width: {rw}.0, height: {rh}.0)

let window = NSWindow(
    contentRect: screenFrame,
    styleMask: [.borderless],
    backing: .buffered,
    defer: false
)
window.level = .floating
window.isOpaque = false
window.backgroundColor = .clear
window.ignoresMouseEvents = true
window.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
window.contentView = SpotlightView(
    frame: screenFrame,
    targetRect: targetRect,
    badge: {badge_json},
    titleText: {title_json},
    instrText: {instr_json}
)
window.orderFrontRegardless()

DispatchQueue.main.asyncAfter(deadline: .now() + {clamped_duration}) {{
    app.terminate(nil)
}}
app.run()
"""


def launch_guidance_hud(
    overlay: GuidanceOverlay,
    *,
    duration_sec: float = 3.5,
    svg_out: Path | None = None,
    launch: bool = True,
    prefer_native_macos: bool = True,
) -> dict[str, str]:
    """Render a Guidance HUD overlay as SVG and optionally launch a native macOS click-through HUD."""
    svg = render_guidance_svg(overlay)
    svg_path_str = ""
    if svg_out is not None:
        svg_out.parent.mkdir(parents=True, exist_ok=True)
        svg_out.write_text(svg, encoding="utf-8")
        svg_path_str = str(svg_out.resolve())

    if not launch:
        return {"backend": "dry_run", "svg_path": svg_path_str}

    swift_bin = shutil.which("swift")
    if prefer_native_macos and sys.platform == "darwin" and swift_bin is not None:
        script = build_macos_swift_hud_script(overlay, duration_sec=duration_sec)
        with tempfile.NamedTemporaryFile("w", suffix=".swift", delete=False, encoding="utf-8") as f:
            f.write(script)
            script_path = Path(f.name)
        try:
            subprocess.run(
                [swift_bin, str(script_path)],
                check=False,
                timeout=max(10.0, duration_sec + 15.0),
            )
            return {"backend": "macos_appkit_swift", "svg_path": svg_path_str}
        finally:
            script_path.unlink(missing_ok=True)

    target_svg = svg_out if svg_out is not None else Path(tempfile.gettempdir()) / "skygate_hud.svg"
    if svg_out is None:
        target_svg.write_text(svg, encoding="utf-8")
        svg_path_str = str(target_svg.resolve())
    webbrowser.open(target_svg.resolve().as_uri())
    return {"backend": "browser_svg_fallback", "svg_path": svg_path_str}
