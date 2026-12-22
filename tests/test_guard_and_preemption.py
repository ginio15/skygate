"""Tests for SkyGateController OCC safety, policy firewall, and human preemption interlocks."""

from __future__ import annotations

from skygate import (
    ActionKind,
    AXNode,
    DispositionCode,
    ExecutionMode,
    GatePolicy,
    HumanSignal,
    ProposedAction,
    Rect,
    SkyGateController,
    build_observation_frame,
)


def _make_frame(
    obs_id: str,
    ts: int,
    *,
    app: str = "Chrome",
    title: str = "Deployments",
    origin: str | None = "https://console.example.com",
    y_pos: int = 200,
) -> object:
    return build_observation_frame(
        obs_id=obs_id,
        timestamp_ms=ts,
        app_name=app,
        window_title=title,
        url_origin=origin,
        ax_nodes=[
            AXNode(
                ref="@e1",
                role="button",
                name="Deploy Canary",
                bounds=Rect(x=100, y=y_pos, width=160, height=40),
            ),
            AXNode(
                ref="@e2",
                role="button",
                name="Delete Cluster",
                bounds=Rect(x=300, y=y_pos, width=160, height=40),
            ),
        ],
    )


class TestPreemptionAndPolicy:
    def test_human_preemption_signals(self) -> None:
        ctrl = SkyGateController()
        ctrl.ingest_frame(_make_frame("f1", 1000))  # type: ignore[arg-type]
        act = ProposedAction(
            action_id="a1", bound_obs_id="f1", kind=ActionKind.CLICK, target_ref="@e1"
        )

        d_esc = ctrl.evaluate(act, human=HumanSignal(escape_presses_last_sec=2))
        assert d_esc.approved is False
        assert d_esc.disposition == DispositionCode.PREEMPTED_ESCAPE_CHORD

        d_voice = ctrl.evaluate(act, human=HumanSignal(voice_barge_in=True))
        assert d_voice.disposition == DispositionCode.PREEMPTED_VOICE_BARGE_IN

        d_mouse = ctrl.evaluate(act, human=HumanSignal(cursor_velocity_px_s=260.0))
        assert d_mouse.disposition == DispositionCode.PREEMPTED_HUMAN_CURSOR

    def test_blocked_app_and_origin_allowlist(self) -> None:
        ctrl = SkyGateController(
            policy=GatePolicy(allowed_origins=("https://console.example.com",))
        )
        ctrl.ingest_frame(_make_frame("f_kc", 1000, app="Keychain Access", origin=None))  # type: ignore[arg-type]
        d_app = ctrl.evaluate(
            ProposedAction(action_id="a1", bound_obs_id="f_kc", kind=ActionKind.CLICK, x=150, y=220)
        )
        assert d_app.disposition == DispositionCode.BLOCKED_APP_POLICY

        ctrl.ingest_frame(_make_frame("f_bad", 1100, origin="https://untrusted.example.org"))  # type: ignore[arg-type]
        d_org = ctrl.evaluate(
            ProposedAction(
                action_id="a2", bound_obs_id="f_bad", kind=ActionKind.CLICK, target_ref="@e1"
            )
        )
        assert d_org.disposition == DispositionCode.BLOCKED_ORIGIN_POLICY


class TestOCCAndDualMode:
    def test_layout_shift_and_window_drift_blocked(self) -> None:
        ctrl = SkyGateController()
        ctrl.ingest_frame(_make_frame("f1", 1000, y_pos=200))  # type: ignore[arg-type]
        ctrl.ingest_frame(_make_frame("f2", 1100, y_pos=280))  # type: ignore[arg-type]

        d_shift = ctrl.evaluate(
            ProposedAction(action_id="a1", bound_obs_id="f1", kind=ActionKind.CLICK, x=150, y=220)
        )
        assert d_shift.approved is False
        assert d_shift.disposition == DispositionCode.BLOCKED_ELEMENT_DISPLACED

        ctrl.ingest_frame(_make_frame("f3", 1200, app="Slack", title="DM", origin=None))  # type: ignore[arg-type]
        d_win = ctrl.evaluate(
            ProposedAction(
                action_id="a2", bound_obs_id="f1", kind=ActionKind.CLICK, target_ref="@e1"
            )
        )
        assert d_win.disposition == DispositionCode.BLOCKED_WINDOW_FOCUS_DRIFT

    def test_destructive_and_low_confidence_downgrade_to_guidance(self) -> None:
        ctrl = SkyGateController()
        ctrl.ingest_frame(_make_frame("f1", 1000))  # type: ignore[arg-type]

        d_dest = ctrl.evaluate(
            ProposedAction(
                action_id="a1", bound_obs_id="f1", kind=ActionKind.CLICK, target_ref="@e2"
            )
        )
        assert d_dest.approved is True
        assert d_dest.effective_mode == ExecutionMode.GUIDANCE
        assert d_dest.disposition == DispositionCode.DOWNGRADED_TO_GUIDANCE
        assert d_dest.guidance_overlay is not None
        assert "Delete Cluster" in d_dest.guidance_overlay.step_title

        d_low = ctrl.evaluate(
            ProposedAction(
                action_id="a2",
                bound_obs_id="f1",
                kind=ActionKind.CLICK,
                target_ref="@e1",
                confidence=0.60,
            )
        )
        assert d_low.disposition == DispositionCode.DOWNGRADED_TO_GUIDANCE

        d_very_low = ctrl.evaluate(
            ProposedAction(
                action_id="a3",
                bound_obs_id="f1",
                kind=ActionKind.CLICK,
                target_ref="@e1",
                confidence=0.25,
            )
        )
        assert d_very_low.approved is False
        assert d_very_low.disposition == DispositionCode.BLOCKED_LOW_CONFIDENCE

    def test_ring_buffer_evicts_old_frames(self) -> None:
        ctrl = SkyGateController(history_limit=2)
        ctrl.ingest_frame(_make_frame("f1", 1000))  # type: ignore[arg-type]
        ctrl.ingest_frame(_make_frame("f2", 1100))  # type: ignore[arg-type]
        ctrl.ingest_frame(_make_frame("f3", 1200))  # type: ignore[arg-type]
        assert ctrl.get_frame("f1") is None
        d = ctrl.evaluate(
            ProposedAction(
                action_id="a1", bound_obs_id="f1", kind=ActionKind.CLICK, target_ref="@e1"
            )
        )
        assert d.disposition == DispositionCode.BLOCKED_UNKNOWN_OBSERVATION
