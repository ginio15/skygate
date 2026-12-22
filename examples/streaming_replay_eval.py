"""Speculative streaming burst tail-cancellation and SHA-256 TraceLedger replay example."""

from __future__ import annotations

from skygate import (
    ActionKind,
    AXNode,
    ProposedAction,
    Rect,
    SkyGateController,
    StreamingActionPipe,
    TraceLedger,
    build_observation_frame,
    run_cua_benchmark,
)


def main() -> None:
    controller = SkyGateController()
    frame = build_observation_frame(
        obs_id="obs-1",
        timestamp_ms=1000,
        app_name="Chrome",
        ax_nodes=[
            AXNode(
                ref="@e1",
                role="button",
                name="Open Settings",
                bounds=Rect(x=80, y=100, width=140, height=36),
            ),
            AXNode(
                ref="@e2",
                role="button",
                name="Revoke API Keys",
                bounds=Rect(x=240, y=100, width=160, height=36),
            ),
        ],
    )
    controller.ingest_frame(frame)

    pipe = StreamingActionPipe(controller)
    batch = pipe.process_burst(
        [
            ProposedAction(
                action_id="b1", bound_obs_id="obs-1", kind=ActionKind.CLICK, target_ref="@e1"
            ),
            ProposedAction(
                action_id="b2", bound_obs_id="obs-1", kind=ActionKind.CLICK, target_ref="@e2"
            ),
            ProposedAction(
                action_id="b3", bound_obs_id="obs-1", kind=ActionKind.KEYPRESS, keys=("Enter",)
            ),
        ]
    )

    ledger = TraceLedger()
    for decision in batch.decisions:
        print(f"{decision.action_id}: {decision.disposition.value}")
        ledger.record(
            frame,
            ProposedAction(
                action_id=decision.action_id, bound_obs_id="obs-1", kind=ActionKind.WAIT
            ),
            decision,
        )
    print("Ledger hash-chain valid:", ledger.verify_integrity())

    bench = run_cua_benchmark()
    print(
        f"Benchmark accuracy: {bench.accuracy:.1%} ({bench.decisions_per_sec:,.0f} decisions/sec)"
    )


if __name__ == "__main__":
    main()
