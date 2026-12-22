"""Observation-bound Optimistic Concurrency Control (OCC), preemption, and dual-mode safety gate."""

from __future__ import annotations

import time
from collections import deque

from skygate.fusion import fuse_target
from skygate.guidance import build_guidance_overlay
from skygate.models import (
    DispositionCode,
    ExecutionMode,
    FusedTarget,
    GateDecision,
    GatePolicy,
    HumanSignal,
    ObservationFrame,
    ProposedAction,
)
from skygate.perceptual import patch_drift_ratio
from skygate.snapshot import compute_state_digest, diff_frames


class SkyGateController:
    """Deterministic control plane for real-time streaming Computer-Use Agents.

    Combines:
    - Human-in-the-loop preemption (double-Esc, physical cursor velocity, voice barge-in)
    - NVIDIA NOCA-style observation-bound Optimistic Concurrency Control (OCC)
    - Vercel agent-desktop/agent-browser ETag-scoped ``@ref`` validation & AX/vision fusion
    - OpenAI Skydive-style Dual-Mode escalation (Action Mode -> Guidance HUD Overlay)
    """

    def __init__(self, policy: GatePolicy | None = None, *, history_limit: int = 64) -> None:
        self.policy = policy or GatePolicy()
        self._history_limit = max(2, history_limit)
        self._frames_order: deque[str] = deque()
        self._frames: dict[str, ObservationFrame] = {}
        self._live_obs_id: str | None = None

    @property
    def live_frame(self) -> ObservationFrame | None:
        """Return the most recently ingested ObservationFrame, if any."""
        if self._live_obs_id is None:
            return None
        return self._frames.get(self._live_obs_id)

    def get_frame(self, obs_id: str) -> ObservationFrame | None:
        """Look up a previously ingested ObservationFrame in the rolling ring buffer."""
        return self._frames.get(obs_id)

    def ingest_frame(self, frame: ObservationFrame) -> ObservationFrame:
        """Ingest a new live observation frame, computing its state_digest if omitted."""
        if not frame.state_digest:
            digest = compute_state_digest(
                app_name=frame.app_name,
                window_title=frame.window_title,
                url_origin=frame.url_origin,
                ax_nodes=frame.ax_nodes,
            )
            frame = frame.model_copy(update={"state_digest": digest})

        if frame.obs_id not in self._frames:
            self._frames_order.append(frame.obs_id)
        self._frames[frame.obs_id] = frame
        self._live_obs_id = frame.obs_id

        while len(self._frames_order) > self._history_limit:
            oldest = self._frames_order.popleft()
            if oldest != self._live_obs_id:
                self._frames.pop(oldest, None)

        return frame

    def _is_destructive(self, action: ProposedAction, fused: FusedTarget | None) -> str | None:
        haystacks = [
            action.intent.lower(),
            (action.text or "").lower(),
            (fused.name or "").lower() if fused else "",
        ]
        for kw in self.policy.destructive_keywords:
            kw_low = kw.lower()
            if any(kw_low in h for h in haystacks if h):
                return kw
        return None

    def evaluate(
        self,
        action: ProposedAction,
        human: HumanSignal | None = None,
    ) -> GateDecision:
        """Evaluate a proposed observation-bound action against live UI state and policy."""
        t0 = time.perf_counter()
        live = self.live_frame
        live_id = live.obs_id if live is not None else "<none>"

        def make_decision(
            *,
            approved: bool,
            mode: ExecutionMode,
            disposition: DispositionCode,
            rationale: str,
            fused: FusedTarget | None = None,
            safety_reason: str | None = None,
            retry_hint: str | None = None,
        ) -> GateDecision:
            overlay = None
            if mode == ExecutionMode.GUIDANCE and approved:
                overlay = build_guidance_overlay(
                    action,
                    fused,
                    safety_reason=safety_reason or rationale,
                )
            latency_us = round((time.perf_counter() - t0) * 1_000_000.0, 2)
            return GateDecision(
                action_id=action.action_id,
                approved=approved,
                effective_mode=mode,
                disposition=disposition,
                bound_obs_id=action.bound_obs_id,
                live_obs_id=live_id,
                fused_target=fused,
                guidance_overlay=overlay,
                latency_us=latency_us,
                rationale=rationale,
                retry_hint=retry_hint,
            )

        # 1. Human-in-the-loop preemption interlock (highest priority)
        if human is not None:
            if human.escape_presses_last_sec >= self.policy.escape_chord_threshold:
                return make_decision(
                    approved=False,
                    mode=ExecutionMode.ACTION,
                    disposition=DispositionCode.PREEMPTED_ESCAPE_CHORD,
                    rationale=(
                        f"Emergency abort: detected {human.escape_presses_last_sec} Escape presses "
                        f"within 1s (threshold {self.policy.escape_chord_threshold})."
                    ),
                    retry_hint="Halt agent loop and wait for explicit user resume.",
                )
            if human.voice_barge_in:
                return make_decision(
                    approved=False,
                    mode=ExecutionMode.ACTION,
                    disposition=DispositionCode.PREEMPTED_VOICE_BARGE_IN,
                    rationale="Full-duplex voice barge-in detected; yielding control to user instruction.",
                    retry_hint="Ingest new user audio/transcript before proposing further actions.",
                )
            if human.cursor_velocity_px_s >= self.policy.human_cursor_preempt_px_s:
                return make_decision(
                    approved=False,
                    mode=ExecutionMode.ACTION,
                    disposition=DispositionCode.PREEMPTED_HUMAN_CURSOR,
                    rationale=(
                        f"Physical cursor movement ({human.cursor_velocity_px_s:.0f} px/s) exceeded "
                        f"preemption threshold ({self.policy.human_cursor_preempt_px_s:.0f} px/s)."
                    ),
                    retry_hint="Yield mouse control and re-snapshot after user pauses.",
                )

        if live is None:
            return make_decision(
                approved=False,
                mode=ExecutionMode.ACTION,
                disposition=DispositionCode.BLOCKED_UNKNOWN_OBSERVATION,
                rationale="No live observation frame has been ingested yet.",
                retry_hint="Ingest a fresh ObservationFrame before proposing actions.",
            )

        # 2. App & origin sandbox policy firewall
        blocked_lower = {app.lower() for app in self.policy.blocked_apps}
        if live.app_name.lower() in blocked_lower:
            return make_decision(
                approved=False,
                mode=ExecutionMode.ACTION,
                disposition=DispositionCode.BLOCKED_APP_POLICY,
                rationale=f"Active application '{live.app_name}' is blocked by security policy.",
                retry_hint="Switch away from protected credential/system app or ask user to handle directly.",
            )

        if (
            self.policy.allowed_origins
            and live.url_origin is not None
            and live.url_origin not in self.policy.allowed_origins
        ):
            return make_decision(
                approved=False,
                mode=ExecutionMode.ACTION,
                disposition=DispositionCode.BLOCKED_ORIGIN_POLICY,
                rationale=(
                    f"Live origin '{live.url_origin}' is outside allowed_origins "
                    f"{list(self.policy.allowed_origins)}."
                ),
                retry_hint="Navigate back to an approved origin or update GatePolicy.allowed_origins.",
            )

        # 3. Observation-bound Optimistic Concurrency Control (NVIDIA NOCA pattern)
        bound = self._frames.get(action.bound_obs_id)
        if bound is None:
            return make_decision(
                approved=False,
                mode=ExecutionMode.ACTION,
                disposition=DispositionCode.BLOCKED_UNKNOWN_OBSERVATION,
                rationale=f"Bound observation '{action.bound_obs_id}' is unknown or evicted from frame buffer.",
                retry_hint=f"Re-plan action against live observation '{live.obs_id}'.",
            )

        frame_diff = diff_frames(bound, live)
        if frame_diff.window_changed or frame_diff.origin_changed:
            return make_decision(
                approved=False,
                mode=ExecutionMode.ACTION,
                disposition=DispositionCode.BLOCKED_WINDOW_FOCUS_DRIFT,
                rationale=(
                    f"Active context drifted between '{bound.obs_id}' "
                    f"({bound.app_name} / {bound.window_title} / {bound.url_origin}) and '{live.obs_id}' "
                    f"({live.app_name} / {live.window_title} / {live.url_origin})."
                ),
                retry_hint=f"Re-observe '{live.obs_id}' before issuing input.",
            )

        age_ms = max(0, live.timestamp_ms - bound.timestamp_ms)
        if age_ms > self.policy.max_observation_age_ms and bound.state_digest != live.state_digest:
            return make_decision(
                approved=False,
                mode=ExecutionMode.ACTION,
                disposition=DispositionCode.BLOCKED_STALE_OBSERVATION,
                rationale=(
                    f"Bound observation '{bound.obs_id}' is stale ({age_ms}ms > "
                    f"{self.policy.max_observation_age_ms}ms) and live UI digest changed."
                ),
                retry_hint=f"Re-snapshot and re-bind proposal to '{live.obs_id}'.",
            )

        # 4. Hybrid semantic @ref + visual pixel fusion on live frame
        fused, fusion_err, fusion_msg = fuse_target(
            action,
            live,
            snap_radius_px=self.policy.snap_radius_px,
            ambiguity_radius_px=self.policy.ambiguity_radius_px,
        )
        if fusion_err is not None or fused is None:
            return make_decision(
                approved=False,
                mode=ExecutionMode.ACTION,
                disposition=fusion_err or DispositionCode.BLOCKED_AMBIGUOUS_TARGET,
                rationale=fusion_msg,
                retry_hint=f"Request a fresh AX snapshot from '{live.obs_id}' and re-target.",
            )

        # 5. Cross-frame element displacement & perceptual ROI patch drift checks
        if bound.obs_id != live.obs_id:
            displacement_err = self._check_element_displacement(
                action, bound, live, fused, frame_diff.displaced_refs
            )
            if displacement_err is not None:
                return make_decision(
                    approved=False,
                    mode=ExecutionMode.ACTION,
                    disposition=DispositionCode.BLOCKED_ELEMENT_DISPLACED,
                    fused=fused,
                    rationale=displacement_err,
                    retry_hint=f"Target moved between '{bound.obs_id}' and '{live.obs_id}'; re-ground on live frame.",
                )
            visual_err = self._check_visual_patch_drift(action, bound, live)
            if visual_err is not None:
                return make_decision(
                    approved=False,
                    mode=ExecutionMode.ACTION,
                    disposition=DispositionCode.BLOCKED_VISUAL_PATCH_DRIFT,
                    fused=fused,
                    rationale=visual_err,
                    retry_hint=f"Visual pixels around target drifted between '{bound.obs_id}' and '{live.obs_id}'; re-capture frame.",
                )

        # 6. Destructive intent & confidence dual-mode escalation (Skydive Action vs. Guidance Mode)
        destructive_kw = self._is_destructive(action, fused)
        if (
            destructive_kw is not None
            and self.policy.require_ax_anchor_for_destructive
            and fused.matched_ref is None
        ):
            return make_decision(
                approved=False,
                mode=ExecutionMode.ACTION,
                disposition=DispositionCode.BLOCKED_DESTRUCTIVE_UNANCHORED,
                fused=fused,
                rationale=(
                    f"Destructive intent ('{destructive_kw}') cannot execute via raw unanchored pixels; "
                    f"an explicit AX @ref anchor is required."
                ),
                retry_hint="Re-ground target using native accessibility tree or hand off to human.",
            )

        if action.confidence < self.policy.min_guidance_confidence:
            return make_decision(
                approved=False,
                mode=ExecutionMode.ACTION,
                disposition=DispositionCode.BLOCKED_LOW_CONFIDENCE,
                fused=fused,
                rationale=(
                    f"Action confidence {action.confidence:.2f} is below minimum guidance floor "
                    f"({self.policy.min_guidance_confidence:.2f})."
                ),
                retry_hint="Request higher-resolution observation or ask user for clarification.",
            )

        effective_requested = action.requested_mode or self.policy.default_mode

        if effective_requested == ExecutionMode.DRY_RUN:
            return make_decision(
                approved=True,
                mode=ExecutionMode.DRY_RUN,
                disposition=DispositionCode.APPROVED_DRY_RUN,
                fused=fused,
                rationale=f"Dry-run validated: {fusion_msg}",
            )

        if effective_requested == ExecutionMode.GUIDANCE:
            return make_decision(
                approved=True,
                mode=ExecutionMode.GUIDANCE,
                disposition=DispositionCode.DOWNGRADED_TO_GUIDANCE,
                fused=fused,
                rationale=f"Guidance mode requested: {fusion_msg}",
                safety_reason="Explicit guidance overlay mode requested.",
            )

        if destructive_kw is not None and self.policy.downgrade_destructive_to_guidance:
            reason = f"Destructive keyword '{destructive_kw}' requires human confirmation."
            return make_decision(
                approved=True,
                mode=ExecutionMode.GUIDANCE,
                disposition=DispositionCode.DOWNGRADED_TO_GUIDANCE,
                fused=fused,
                rationale=f"Downgraded autonomous action to Guidance Mode: {reason}",
                safety_reason=reason,
            )

        if action.confidence < self.policy.min_autonomous_confidence:
            if self.policy.downgrade_low_confidence_to_guidance:
                reason = (
                    f"Model confidence {action.confidence:.2f} < autonomous threshold "
                    f"{self.policy.min_autonomous_confidence:.2f}."
                )
                return make_decision(
                    approved=True,
                    mode=ExecutionMode.GUIDANCE,
                    disposition=DispositionCode.DOWNGRADED_TO_GUIDANCE,
                    fused=fused,
                    rationale=f"Downgraded uncertain action to Guidance Mode: {reason}",
                    safety_reason=reason,
                )
            return make_decision(
                approved=False,
                mode=ExecutionMode.ACTION,
                disposition=DispositionCode.BLOCKED_LOW_CONFIDENCE,
                fused=fused,
                rationale=f"Confidence {action.confidence:.2f} below autonomous threshold.",
            )

        return make_decision(
            approved=True,
            mode=ExecutionMode.ACTION,
            disposition=DispositionCode.APPROVED_ACTION,
            fused=fused,
            rationale=f"Approved autonomous execution: {fusion_msg}",
        )

    def _check_element_displacement(
        self,
        action: ProposedAction,
        bound: ObservationFrame,
        live: ObservationFrame,
        fused: FusedTarget,
        displaced_refs: dict[str, float],
    ) -> str | None:
        # Case A: Action targeted a pixel coordinate (x, y) — check if the node originally under (x, y) moved!
        if action.target_ref is None and action.x is not None and action.y is not None:
            bound_hits = [
                n
                for n in bound.ax_nodes
                if n.interactive and n.enabled and n.bounds.contains(action.x, action.y)
            ]
            if bound_hits:
                bound_hits.sort(key=lambda n: n.bounds.area)
                orig_node = bound_hits[0]
                live_same = next(
                    (n for n in live.ax_nodes if n.local_ref == orig_node.local_ref), None
                )
                if live_same is None:
                    return (
                        f"Control '{orig_node.name or orig_node.local_ref}' at ({action.x}, {action.y}) "
                        f"vanished between '{bound.obs_id}' and '{live.obs_id}'."
                    )
                dist = orig_node.bounds.center_distance(live_same.bounds)
                if dist > self.policy.max_element_displacement_px:
                    return (
                        f"Layout shift detected: '{orig_node.name or orig_node.local_ref}' moved {dist:.1f}px "
                        f"(limit {self.policy.max_element_displacement_px:.1f}px) since '{bound.obs_id}'."
                    )
                if fused.matched_ref is not None and live_same.ref != fused.matched_ref:
                    return (
                        f"Target swapped under ({action.x}, {action.y}): bound frame had "
                        f"'{orig_node.name or orig_node.local_ref}', live frame now has '{fused.name or fused.matched_ref}'."
                    )

        # Case B: Action targeted a semantic @ref — verify its center didn't jump beyond displacement budget
        if fused.matched_ref is not None:
            local_key = "@" + fused.matched_ref.rsplit(":", 1)[-1].lstrip("@")
            moved_px = displaced_refs.get(local_key, 0.0)
            if moved_px > self.policy.max_element_displacement_px:
                return (
                    f"Element '{fused.name or fused.matched_ref}' displaced by {moved_px:.1f}px "
                    f"(limit {self.policy.max_element_displacement_px:.1f}px) between '{bound.obs_id}' and '{live.obs_id}'."
                )
        return None

    def _check_visual_patch_drift(
        self,
        action: ProposedAction,
        bound: ObservationFrame,
        live: ObservationFrame,
    ) -> str | None:
        if not bound.roi_patches or not live.roi_patches:
            return None
        candidate_keys: list[str] = []
        if action.x is not None and action.y is not None:
            candidate_keys.append(f"{action.x},{action.y}")
        candidate_keys.extend(["target", "canvas"])

        for key in candidate_keys:
            h_bound = bound.roi_patches.get(key)
            h_live = live.roi_patches.get(key)
            if h_bound and h_live and len(h_bound) == len(h_live):
                drift = patch_drift_ratio(h_bound, h_live)
                if drift > self.policy.max_visual_patch_drift:
                    return (
                        f"Perceptual ROI drift on '{key}': 128-bit dHash shifted by {drift:.1%} "
                        f"(limit {self.policy.max_visual_patch_drift:.1%}) between '{bound.obs_id}' and '{live.obs_id}'."
                    )
        return None
