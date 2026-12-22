"""NVIDIA NOCA-style Observation-Bound Optimistic Concurrency Control (OCC) safety example."""

from __future__ import annotations

from skygate import (
    AXNode,
    Rect,
    SkyGateController,
    build_observation_frame,
    from_nvidia_noca_envelope,
)


def main() -> None:
    controller = SkyGateController()

    # Frame 1: model observes button at y=200
    f1 = build_observation_frame(
        obs_id="noca-obs-1",
        timestamp_ms=1000,
        app_name="Chrome",
        window_title="Approvals",
        url_origin="https://ops.example.com",
        ax_nodes=[
            AXNode(
                ref="@e1",
                role="button",
                name="Approve PR",
                bounds=Rect(x=100, y=200, width=140, height=40),
            )
        ],
    )
    controller.ingest_frame(f1)

    # Frame 2: async banner shifts the button down by 84px before the click arrives
    f2 = build_observation_frame(
        obs_id="noca-obs-2",
        timestamp_ms=1120,
        app_name="Chrome",
        window_title="Approvals",
        url_origin="https://ops.example.com",
        ax_nodes=[
            AXNode(
                ref="@e1",
                role="button",
                name="Approve PR",
                bounds=Rect(x=100, y=284, width=140, height=40),
            )
        ],
    )
    controller.ingest_frame(f2)

    proposal = from_nvidia_noca_envelope(
        {
            "proposal_id": "prop-42",
            "observation_id": "noca-obs-1",
            "operation": "click",
            "coordinates": {"x": 160, "y": 220},
        }
    )
    decision = controller.evaluate(proposal)
    print("OCC Decision:", decision.disposition.value)
    print("Rationale   :", decision.rationale)


if __name__ == "__main__":
    main()
