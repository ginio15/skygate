"""Tests for Rect geometry, snapshot hashing/diffing, and hybrid AX + visual fusion."""

from __future__ import annotations

from skygate import (
    ActionKind,
    AXNode,
    DispositionCode,
    ProposedAction,
    Rect,
    build_observation_frame,
    diff_frames,
    fuse_target,
)


class TestGeometryAndSnapshots:
    def test_rect_metrics_and_iou(self) -> None:
        a = Rect(x=0, y=0, width=100, height=100)
        b = Rect(x=50, y=0, width=100, height=100)
        assert a.center == (50, 50)
        assert a.contains(50, 50) is True
        assert a.contains(101, 50) is False
        assert round(a.iou(b), 4) == round(5000 / 15000, 4)
        assert a.center_distance(b) == 50.0
        assert a.distance_to_point(110, 50) == 10.0

    def test_snapshot_scoping_and_diff(self) -> None:
        f1 = build_observation_frame(
            obs_id="f1",
            timestamp_ms=1000,
            app_name="Chrome",
            window_title="Console",
            url_origin="https://app.example.com",
            ax_nodes=[
                AXNode(
                    ref="@e1",
                    role="button",
                    name="Save",
                    bounds=Rect(x=10, y=10, width=80, height=30),
                ),
                AXNode(
                    ref="@e2",
                    role="button",
                    name="Cancel",
                    bounds=Rect(x=100, y=10, width=80, height=30),
                ),
            ],
        )
        assert f1.state_digest
        assert f1.ax_nodes[0].ref.startswith(f"@s{f1.state_digest[:8]}:")
        assert f1.ax_nodes[0].local_ref == "@e1"

        f2 = build_observation_frame(
            obs_id="f2",
            timestamp_ms=1100,
            app_name="Chrome",
            window_title="Console",
            url_origin="https://app.example.com",
            ax_nodes=[
                AXNode(
                    ref="@e1",
                    role="button",
                    name="Save",
                    bounds=Rect(x=10, y=50, width=80, height=30),
                ),
                AXNode(
                    ref="@e3",
                    role="button",
                    name="Retry",
                    bounds=Rect(x=200, y=50, width=80, height=30),
                ),
            ],
        )
        diff = diff_frames(f1, f2)
        assert diff.window_changed is False
        assert diff.origin_changed is False
        assert diff.vanished_refs == ("@e2",)
        assert diff.added_refs == ("@e3",)
        assert diff.displaced_refs["@e1"] == 40.0


class TestHybridFusion:
    def test_exact_ref_and_stale_ref(self) -> None:
        frame = build_observation_frame(
            obs_id="f1",
            timestamp_ms=1000,
            app_name="Arc",
            ax_nodes=[
                AXNode(
                    ref="@e1",
                    role="button",
                    name="Run",
                    bounds=Rect(x=100, y=100, width=100, height=40),
                ),
                AXNode(
                    ref="@e2",
                    role="button",
                    name="Locked",
                    bounds=Rect(x=220, y=100, width=100, height=40),
                    enabled=False,
                ),
            ],
        )
        ok_act = ProposedAction(
            action_id="a1",
            bound_obs_id="f1",
            kind=ActionKind.CLICK,
            target_ref=frame.ax_nodes[0].ref,
        )
        fused, err, _ = fuse_target(ok_act, frame)
        assert err is None and fused is not None
        assert fused.fusion_method == "exact_ref"
        assert (fused.resolved_x, fused.resolved_y) == (150, 120)

        stale_scope = ProposedAction(
            action_id="a2", bound_obs_id="f1", kind=ActionKind.CLICK, target_ref="@sdeadbeef:e1"
        )
        _, err_scope, _ = fuse_target(stale_scope, frame)
        assert err_scope == DispositionCode.BLOCKED_STALE_REF

        disabled_act = ProposedAction(
            action_id="a3", bound_obs_id="f1", kind=ActionKind.CLICK, target_ref="@e2"
        )
        _, err_dis, _ = fuse_target(disabled_act, frame)
        assert err_dis == DispositionCode.BLOCKED_STALE_REF

    def test_pixel_hit_test_snap_canvas_and_ambiguity(self) -> None:
        frame = build_observation_frame(
            obs_id="f1",
            timestamp_ms=1000,
            app_name="Chrome",
            ax_nodes=[
                AXNode(
                    ref="@e1",
                    role="group",
                    name="Panel",
                    bounds=Rect(x=0, y=0, width=400, height=300),
                ),
                AXNode(
                    ref="@e2",
                    role="button",
                    name="Submit",
                    bounds=Rect(x=50, y=50, width=100, height=40),
                ),
            ],
        )
        # Nested hit selects smallest leaf control ("Submit"), not outer container ("Panel")
        hit_act = ProposedAction(
            action_id="p1", bound_obs_id="f1", kind=ActionKind.CLICK, x=80, y=65
        )
        fused, err, _ = fuse_target(hit_act, frame)
        assert err is None and fused is not None
        assert fused.name == "Submit"
        assert fused.fusion_method == "point_hit_test"

        # Canvas fallback outside all nodes
        canvas_act = ProposedAction(
            action_id="p2", bound_obs_id="f1", kind=ActionKind.CLICK, x=900, y=700
        )
        fused_c, err_c, _ = fuse_target(canvas_act, frame)
        assert err_c is None and fused_c is not None
        assert fused_c.matched_ref is None
        assert fused_c.fusion_method == "raw_pixel_fallback"

        # Pointer action with neither ref nor coords rejected
        missing_act = ProposedAction(action_id="p3", bound_obs_id="f1", kind=ActionKind.CLICK)
        _, err_m, _ = fuse_target(missing_act, frame)
        assert err_m == DispositionCode.BLOCKED_AMBIGUOUS_TARGET
