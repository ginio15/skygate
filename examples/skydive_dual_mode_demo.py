"""Skydive-style Dual-Mode example: autonomous execution vs. Guidance Mode SVG HUD."""

from __future__ import annotations

from skygate import (
    ActionKind,
    AXNode,
    ProposedAction,
    Rect,
    SkyGateController,
    build_observation_frame,
    render_guidance_svg,
)


def main() -> None:
    controller = SkyGateController()
    frame = build_observation_frame(
        obs_id="stream-42",
        timestamp_ms=1000,
        app_name="Chrome",
        window_title="Production Console",
        url_origin="https://console.example.com",
        ax_nodes=[
            AXNode(
                ref="@e1",
                role="button",
                name="Restart Worker",
                bounds=Rect(x=120, y=200, width=160, height=40),
            ),
            AXNode(
                ref="@e2",
                role="button",
                name="Delete Production Database",
                bounds=Rect(x=320, y=200, width=240, height=40),
            ),
        ],
    )
    controller.ingest_frame(frame)

    safe_dec = controller.evaluate(
        ProposedAction(
            action_id="act-1", bound_obs_id="stream-42", kind=ActionKind.CLICK, target_ref="@e1"
        )
    )
    print("Safe action:", safe_dec.disposition.value, "mode=", safe_dec.effective_mode.value)

    risky_dec = controller.evaluate(
        ProposedAction(
            action_id="act-2", bound_obs_id="stream-42", kind=ActionKind.CLICK, target_ref="@e2"
        )
    )
    print("Risky action:", risky_dec.disposition.value, "mode=", risky_dec.effective_mode.value)
    assert risky_dec.guidance_overlay is not None
    svg = render_guidance_svg(risky_dec.guidance_overlay)
    print(f"Rendered Guidance SVG overlay ({len(svg)} bytes)")


if __name__ == "__main__":
    main()
