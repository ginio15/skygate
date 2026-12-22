"""Deterministic AX snapshot hashing, ETag-scoped @ref assignment, and structural UI diffing."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict

from skygate.models import AXNode, ObservationFrame


def compute_state_digest(
    *,
    app_name: str,
    window_title: str,
    url_origin: str | None,
    ax_nodes: Sequence[AXNode],
) -> str:
    """Compute a deterministic SHA-256 digest over active window identity and interactive AX geometry."""
    normalized_nodes = [
        {
            "local_ref": node.local_ref,
            "role": node.role.lower(),
            "name": node.name.strip(),
            "enabled": node.enabled,
            "interactive": node.interactive,
            "bounds": [node.bounds.x, node.bounds.y, node.bounds.width, node.bounds.height],
        }
        for node in ax_nodes
    ]
    payload = {
        "app_name": app_name,
        "window_title": window_title,
        "url_origin": url_origin or "",
        "nodes": normalized_nodes,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def build_observation_frame(
    *,
    obs_id: str,
    timestamp_ms: int,
    app_name: str,
    window_title: str = "",
    url_origin: str | None = None,
    ax_nodes: Sequence[AXNode] = (),
    sequence_no: int = 0,
    viewport_width: int = 1920,
    viewport_height: int = 1080,
    visual_hash: str | None = None,
    scope_refs: bool = True,
) -> ObservationFrame:
    """Build an immutable ObservationFrame with deterministic state_digest and ETag-scoped @refs."""
    digest = compute_state_digest(
        app_name=app_name,
        window_title=window_title,
        url_origin=url_origin,
        ax_nodes=ax_nodes,
    )
    prefix = f"@s{digest[:8]}"

    scoped_nodes: list[AXNode] = []
    for idx, node in enumerate(ax_nodes, start=1):
        if scope_refs and ":" not in node.ref:
            tail = node.ref.lstrip("@") or f"e{idx}"
            scoped_nodes.append(node.model_copy(update={"ref": f"{prefix}:{tail}"}))
        else:
            scoped_nodes.append(node)

    return ObservationFrame(
        obs_id=obs_id,
        timestamp_ms=timestamp_ms,
        sequence_no=sequence_no,
        app_name=app_name,
        window_title=window_title,
        url_origin=url_origin,
        viewport_width=viewport_width,
        viewport_height=viewport_height,
        ax_nodes=tuple(scoped_nodes),
        visual_hash=visual_hash,
        state_digest=digest,
    )


class SnapshotDiff(BaseModel):
    """Structural diff between a bound observation frame and the live observation frame."""

    model_config = ConfigDict(frozen=True)

    bound_obs_id: str
    live_obs_id: str
    window_changed: bool
    origin_changed: bool
    vanished_refs: tuple[str, ...] = ()
    added_refs: tuple[str, ...] = ()
    displaced_refs: dict[str, float] = {}


def _index_by_identity(frame: ObservationFrame) -> dict[str, AXNode]:
    """Index nodes by local_ref for cross-frame geometric continuity tracking."""
    return {node.local_ref: node for node in frame.ax_nodes}


def diff_frames(bound: ObservationFrame, live: ObservationFrame) -> SnapshotDiff:
    """Compute window, origin, membership, and pixel-displacement diffs between two frames."""
    bound_map = _index_by_identity(bound)
    live_map = _index_by_identity(live)

    vanished = tuple(sorted(set(bound_map) - set(live_map)))
    added = tuple(sorted(set(live_map) - set(bound_map)))

    displaced: dict[str, float] = {}
    for local_ref, b_node in bound_map.items():
        l_node = live_map.get(local_ref)
        if l_node is None:
            continue
        dist = round(b_node.bounds.center_distance(l_node.bounds), 2)
        if dist > 0.0:
            displaced[local_ref] = dist

    return SnapshotDiff(
        bound_obs_id=bound.obs_id,
        live_obs_id=live.obs_id,
        window_changed=(bound.app_name != live.app_name or bound.window_title != live.window_title),
        origin_changed=(bound.url_origin != live.url_origin),
        vanished_refs=vanished,
        added_refs=added,
        displaced_refs=displaced,
    )
