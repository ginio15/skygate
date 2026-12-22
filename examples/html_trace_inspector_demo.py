"""Generate an interactive HTML5 Trajectory & Skydive Guidance HUD Time-Travel Inspector report."""

from __future__ import annotations

from pathlib import Path

from skygate import (
    ActionKind,
    AXNode,
    ProposedAction,
    Rect,
    TrajectoryStep,
    build_observation_frame,
    evaluate_trajectory,
    render_trace_inspector_html,
)


def main() -> None:
    f1 = build_observation_frame(
        obs_id="obs-100",
        timestamp_ms=1000,
        app_name="Chrome",
        window_title="Production Deployments",
        url_origin="https://console.example.com",
        viewport_width=1280,
        viewport_height=800,
        ax_nodes=[
            AXNode(
                ref="@e1",
                role="textbox",
                name="Version",
                bounds=Rect(x=100, y=100, width=280, height=38),
                focused=True,
            ),
            AXNode(
                ref="@e2",
                role="button",
                name="Deploy Canary",
                bounds=Rect(x=100, y=200, width=180, height=40),
            ),
            AXNode(
                ref="@e3",
                role="button",
                name="Delete Production",
                bounds=Rect(x=320, y=200, width=210, height=40),
            ),
        ],
    )
    steps = [
        TrajectoryStep(
            frame=f1,
            burst=(
                ProposedAction(
                    action_id="a1", bound_obs_id="obs-100", kind=ActionKind.TYPE, text="v0.2.0"
                ),
                ProposedAction(
                    action_id="a2", bound_obs_id="obs-100", kind=ActionKind.CLICK, target_ref="@e2"
                ),
            ),
        ),
        TrajectoryStep(
            frame=f1,
            burst=(
                ProposedAction(
                    action_id="a3", bound_obs_id="obs-100", kind=ActionKind.CLICK, target_ref="@e3"
                ),
            ),
        ),
    ]
    result, ledger = evaluate_trajectory("release-pipeline-01", steps)
    print(result.to_markdown())
    html = render_trace_inspector_html(ledger, {"obs-100": f1})
    out = Path("skygate_trace_inspector.html")
    out.write_text(html, encoding="utf-8")
    print(f"Generated {out} ({len(html)} bytes)")
    out.unlink()


if __name__ == "__main__":
    main()
