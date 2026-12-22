"""Bridge example showing Vercel agent-desktop / agent-browser @ref snapshots through SkyGate."""

from __future__ import annotations

from skygate import SkyGateController, from_vercel_agent_snapshot, from_vercel_ref_command


def main() -> None:
    controller = SkyGateController()
    frame = from_vercel_agent_snapshot(
        {
            "snapshot_id": "snap-9a21",
            "app": "Arc",
            "title": "Vercel Deployments",
            "origin": "https://vercel.com",
            "nodes": [
                {
                    "ref": "@e1",
                    "role": "button",
                    "name": "Promote to Staging",
                    "bounds": {"x": 200, "y": 260, "w": 180, "h": 40},
                },
                {
                    "ref": "@e2",
                    "role": "button",
                    "name": "Remove Project",
                    "bounds": {"x": 420, "y": 260, "w": 160, "h": 40},
                },
            ],
        },
        timestamp_ms=1000,
    )
    controller.ingest_frame(frame)

    promote = from_vercel_ref_command(
        {
            "id": "cmd-1",
            "snapshot_id": "snap-9a21",
            "command": "click",
            "ref": frame.ax_nodes[0].ref,
        }
    )
    remove = from_vercel_ref_command(
        {
            "id": "cmd-2",
            "snapshot_id": "snap-9a21",
            "command": "click",
            "ref": frame.ax_nodes[1].ref,
        }
    )

    print("Promote decision:", controller.evaluate(promote).disposition.value)
    print("Remove decision :", controller.evaluate(remove).disposition.value)


if __name__ == "__main__":
    main()
