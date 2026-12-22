"""Core Pydantic v2 data models for SkyGate streaming Computer-Use Agent control."""

from __future__ import annotations

import math
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class Rect(BaseModel):
    """Axis-aligned screen rectangle in logical viewport pixels."""

    model_config = ConfigDict(frozen=True)

    x: int
    y: int
    width: int = Field(..., ge=0)
    height: int = Field(..., ge=0)

    @property
    def right(self) -> int:
        return self.x + self.width

    @property
    def bottom(self) -> int:
        return self.y + self.height

    @property
    def area(self) -> int:
        return self.width * self.height

    @property
    def center(self) -> tuple[int, int]:
        return (self.x + self.width // 2, self.y + self.height // 2)

    def contains(self, px: int, py: int) -> bool:
        """Return True if pixel coordinate ``(px, py)`` lies within this rectangle."""
        return self.x <= px <= self.right and self.y <= py <= self.bottom

    def iou(self, other: Rect) -> float:
        """Compute Intersection-over-Union with another rectangle."""
        ix1 = max(self.x, other.x)
        iy1 = max(self.y, other.y)
        ix2 = min(self.right, other.right)
        iy2 = min(self.bottom, other.bottom)
        inter_w = max(0, ix2 - ix1)
        inter_h = max(0, iy2 - iy1)
        inter = inter_w * inter_h
        union = self.area + other.area - inter
        if union <= 0:
            return 0.0
        return inter / union

    def center_distance(self, other: Rect) -> float:
        """Compute Euclidean distance in pixels between rectangle centroids."""
        cx1, cy1 = self.center
        cx2, cy2 = other.center
        return math.hypot(cx1 - cx2, cy1 - cy2)

    def distance_to_point(self, px: int, py: int) -> float:
        """Compute Euclidean distance from ``(px, py)`` to the nearest point of this rectangle."""
        dx = max(self.x - px, 0, px - self.right)
        dy = max(self.y - py, 0, py - self.bottom)
        return math.hypot(dx, dy)


class AXNode(BaseModel):
    """Structured UI accessibility node compatible with OS AX/UIA/AT-SPI and CDP trees."""

    model_config = ConfigDict(frozen=True)

    ref: str = Field(
        ...,
        min_length=1,
        description="Scoped or local element reference (e.g., '@s8f3k2p9:e4' or '@e4').",
    )
    role: str = Field(
        ..., min_length=1, description="Accessibility role (e.g., 'button', 'textbox', 'link')."
    )
    name: str = ""
    value: str = ""
    bounds: Rect
    enabled: bool = True
    focused: bool = False
    interactive: bool = True
    attributes: dict[str, Any] = Field(default_factory=dict)

    @property
    def local_ref(self) -> str:
        """Return the unscoped tail reference (e.g., '@s8f3k2p9:e4' -> '@e4')."""
        if ":" in self.ref:
            return "@" + self.ref.rsplit(":", 1)[1].lstrip("@")
        return self.ref if self.ref.startswith("@") else f"@{self.ref}"

    @property
    def snapshot_prefix(self) -> str | None:
        """Return the snapshot scope prefix when the ref is ETag-scoped (e.g., '@s8f3k2p9')."""
        if ":" in self.ref:
            return self.ref.split(":", 1)[0]
        return None


class ObservationFrame(BaseModel):
    """Immutable versioned desktop/browser observation frame for OCC validation."""

    model_config = ConfigDict(frozen=True)

    obs_id: str = Field(..., min_length=1)
    timestamp_ms: int = Field(..., ge=0)
    sequence_no: int = Field(default=0, ge=0)
    app_name: str = Field(..., min_length=1)
    window_title: str = ""
    url_origin: str | None = None
    viewport_width: int = Field(default=1920, ge=1)
    viewport_height: int = Field(default=1080, ge=1)
    ax_nodes: tuple[AXNode, ...] = ()
    visual_hash: str | None = None
    roi_patches: dict[str, str] = Field(
        default_factory=dict,
        description="Optional map of ROI keys (e.g. 'x,y', 'target', or 'canvas') to 128-bit perceptual dHash hex strings.",
    )
    state_digest: str = ""


class ExecutionMode(str, Enum):
    """Dual-mode execution control mirroring Skydive Action vs. Guidance modes plus Dry-Run."""

    ACTION = "action"
    GUIDANCE = "guidance"
    DRY_RUN = "dry_run"


class ActionKind(str, Enum):
    """Canonical computer-use action primitive."""

    CLICK = "click"
    DOUBLE_CLICK = "double_click"
    RIGHT_CLICK = "right_click"
    MOVE = "move"
    TYPE = "type"
    KEYPRESS = "keypress"
    SCROLL = "scroll"
    DRAG = "drag"
    WAIT = "wait"


class ProposedAction(BaseModel):
    """An observation-bound computer-use action proposed by a VLM or streaming agent."""

    model_config = ConfigDict(frozen=True)

    action_id: str = Field(..., min_length=1)
    bound_obs_id: str = Field(..., min_length=1)
    kind: ActionKind
    target_ref: str | None = None
    x: int | None = None
    y: int | None = None
    end_x: int | None = None
    end_y: int | None = None
    text: str | None = None
    keys: tuple[str, ...] = ()
    scroll_x: int = 0
    scroll_y: int = 0
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    intent: str = ""
    via_stdin: bool = False
    requested_mode: ExecutionMode | None = None


class DispositionCode(str, Enum):
    """Deterministic machine-readable outcome emitted by SkyGateController."""

    APPROVED_ACTION = "APPROVED_ACTION"
    APPROVED_DRY_RUN = "APPROVED_DRY_RUN"
    DOWNGRADED_TO_GUIDANCE = "DOWNGRADED_TO_GUIDANCE"
    BLOCKED_STALE_OBSERVATION = "BLOCKED_STALE_OBSERVATION"
    BLOCKED_UNKNOWN_OBSERVATION = "BLOCKED_UNKNOWN_OBSERVATION"
    BLOCKED_STALE_REF = "BLOCKED_STALE_REF"
    BLOCKED_ELEMENT_DISPLACED = "BLOCKED_ELEMENT_DISPLACED"
    BLOCKED_VISUAL_PATCH_DRIFT = "BLOCKED_VISUAL_PATCH_DRIFT"
    BLOCKED_WINDOW_FOCUS_DRIFT = "BLOCKED_WINDOW_FOCUS_DRIFT"
    BLOCKED_APP_POLICY = "BLOCKED_APP_POLICY"
    BLOCKED_ORIGIN_POLICY = "BLOCKED_ORIGIN_POLICY"
    BLOCKED_DESTRUCTIVE_UNANCHORED = "BLOCKED_DESTRUCTIVE_UNANCHORED"
    BLOCKED_AMBIGUOUS_TARGET = "BLOCKED_AMBIGUOUS_TARGET"
    BLOCKED_LOW_CONFIDENCE = "BLOCKED_LOW_CONFIDENCE"
    PREEMPTED_HUMAN_CURSOR = "PREEMPTED_HUMAN_CURSOR"
    PREEMPTED_ESCAPE_CHORD = "PREEMPTED_ESCAPE_CHORD"
    PREEMPTED_VOICE_BARGE_IN = "PREEMPTED_VOICE_BARGE_IN"
    ABORTED_SPECULATIVE_TAIL = "ABORTED_SPECULATIVE_TAIL"


class FusedTarget(BaseModel):
    """Result of fusing a VLM coordinate or semantic ref against the live AX tree."""

    model_config = ConfigDict(frozen=True)

    matched_ref: str | None = None
    role: str | None = None
    name: str | None = None
    resolved_x: int
    resolved_y: int
    anchor_bounds: Rect | None = None
    fusion_method: str
    anchor_confidence: float = Field(..., ge=0.0, le=1.0)


class GuidanceOverlay(BaseModel):
    """Skydive-style interactive visual tutor HUD specification."""

    model_config = ConfigDict(frozen=True)

    step_title: str
    instruction: str
    spotlight_bounds: Rect | None = None
    target_point: tuple[int, int] | None = None
    badge_label: str = "GUIDANCE"
    safety_reason: str = ""

    def to_hud_json(self) -> dict[str, Any]:
        """Serialize overlay instructions for native Swift/Electron/WebSocket HUD renderers."""
        return self.model_dump(mode="json")


class HumanSignal(BaseModel):
    """Real-time human-in-the-loop preemption telemetry from the host OS."""

    model_config = ConfigDict(frozen=True)

    cursor_velocity_px_s: float = Field(default=0.0, ge=0.0)
    escape_presses_last_sec: int = Field(default=0, ge=0)
    voice_barge_in: bool = False
    timestamp_ms: int = Field(default=0, ge=0)


class GatePolicy(BaseModel):
    """Tunable safety, concurrency, preemption, and dual-mode escalation policy."""

    max_observation_age_ms: int = Field(default=450, ge=0)
    max_element_displacement_px: float = Field(default=16.0, ge=0.0)
    max_visual_patch_drift: float = Field(
        default=0.22,
        ge=0.0,
        le=1.0,
        description="Maximum normalized 128-bit dHash Hamming drift allowed on canvas/ROI patches.",
    )
    ambiguity_radius_px: float = Field(default=8.0, ge=0.0)
    snap_radius_px: float = Field(default=20.0, ge=0.0)
    human_cursor_preempt_px_s: float = Field(default=180.0, ge=0.0)
    escape_chord_threshold: int = Field(default=2, ge=1)
    min_autonomous_confidence: float = Field(default=0.78, ge=0.0, le=1.0)
    min_guidance_confidence: float = Field(default=0.45, ge=0.0, le=1.0)
    default_mode: ExecutionMode = ExecutionMode.ACTION
    downgrade_destructive_to_guidance: bool = True
    downgrade_low_confidence_to_guidance: bool = True
    require_ax_anchor_for_destructive: bool = True
    allowed_origins: tuple[str, ...] = ()
    blocked_apps: tuple[str, ...] = ("Keychain Access", "1Password", "Bitwarden")
    destructive_keywords: tuple[str, ...] = (
        "delete",
        "remove",
        "drop",
        "destroy",
        "wipe",
        "transfer",
        "wire",
        "pay",
        "publish",
        "revoke",
        "terminate",
        "rm -rf",
    )


class GateDecision(BaseModel):
    """Deterministic audit decision returned by SkyGateController.evaluate."""

    model_config = ConfigDict(frozen=True)

    action_id: str
    approved: bool
    effective_mode: ExecutionMode
    disposition: DispositionCode
    bound_obs_id: str
    live_obs_id: str
    fused_target: FusedTarget | None = None
    guidance_overlay: GuidanceOverlay | None = None
    latency_us: float = Field(default=0.0, ge=0.0)
    rationale: str = ""
    retry_hint: str | None = None
