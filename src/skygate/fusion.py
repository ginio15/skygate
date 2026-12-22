"""Hybrid semantic @ref + visual pixel coordinate fusion engine."""

from __future__ import annotations

from skygate.models import (
    ActionKind,
    AXNode,
    DispositionCode,
    FusedTarget,
    ObservationFrame,
    ProposedAction,
)

_KEYBOARD_ONLY_KINDS: frozenset[ActionKind] = frozenset(
    {ActionKind.TYPE, ActionKind.KEYPRESS, ActionKind.WAIT}
)


def _find_by_ref(target_ref: str, frame: ObservationFrame) -> tuple[AXNode | None, str]:
    """Resolve an ETag-scoped ('@s8f3k2p9:e4') or local ('@e4') reference against ``frame``."""
    cleaned = target_ref.strip()
    if ":" in cleaned:
        req_prefix, req_tail = cleaned.split(":", 1)
        req_local = "@" + req_tail.lstrip("@")
        # Exact scoped match first
        for node in frame.ax_nodes:
            if node.ref == cleaned:
                return node, "exact_scoped"
        # Check whether the snapshot prefix matches the live frame's digest scope
        live_prefixes = {n.snapshot_prefix for n in frame.ax_nodes if n.snapshot_prefix}
        if live_prefixes and req_prefix not in live_prefixes:
            return (
                None,
                f"Scoped ref '{cleaned}' does not match live snapshot scope {sorted(live_prefixes)}.",
            )
        for node in frame.ax_nodes:
            if node.local_ref == req_local:
                return node, "local_match"
        return (
            None,
            f"Scoped ref '{cleaned}' no longer exists in live observation '{frame.obs_id}'.",
        )

    req_local = cleaned if cleaned.startswith("@") else f"@{cleaned}"
    for node in frame.ax_nodes:
        if node.local_ref == req_local:
            return node, "local_match"
    return None, f"Element ref '{cleaned}' not found in live observation '{frame.obs_id}'."


def fuse_target(
    action: ProposedAction,
    frame: ObservationFrame,
    *,
    snap_radius_px: float = 20.0,
    ambiguity_radius_px: float = 8.0,
) -> tuple[FusedTarget | None, DispositionCode | None, str]:
    """Fuse an action's semantic ``@ref`` or raw pixel ``(x, y)`` against the live AX tree."""
    # Case 1: Explicit semantic @ref (Vercel agent-desktop / agent-browser style)
    if action.target_ref is not None:
        node, reason = _find_by_ref(action.target_ref, frame)
        if node is None:
            return None, DispositionCode.BLOCKED_STALE_REF, reason
        if not node.enabled:
            return (
                None,
                DispositionCode.BLOCKED_STALE_REF,
                f"Target element '{node.ref}' ({node.name or node.role}) is disabled in live observation.",
            )
        cx, cy = node.bounds.center
        return (
            FusedTarget(
                matched_ref=node.ref,
                role=node.role,
                name=node.name or None,
                resolved_x=cx,
                resolved_y=cy,
                anchor_bounds=node.bounds,
                fusion_method="exact_ref",
                anchor_confidence=1.0,
            ),
            None,
            f"Anchored exact AX ref {node.ref} ({node.role} '{node.name}') at ({cx}, {cy}).",
        )

    # Case 2: Visual coordinate grounding (OpenAI CUA / Skydive / UI-TARS / Holo1.5 style)
    if action.x is not None and action.y is not None:
        px, py = action.x, action.y
        interactive_nodes = [n for n in frame.ax_nodes if n.interactive and n.enabled]

        # 2a. Direct hit-test: all interactive enabled nodes containing (px, py)
        containing = [n for n in interactive_nodes if n.bounds.contains(px, py)]
        if containing:
            # Prefer smallest area (leaf widget inside container)
            containing.sort(key=lambda n: n.bounds.area)
            smallest = containing[0]
            # Check for sibling overlap ambiguity (two distinct controls of comparable area both hit)
            overlapping_siblings = [
                n
                for n in containing[1:]
                if n.bounds.area <= max(1, smallest.bounds.area) * 2
                and not (
                    n.bounds.x <= smallest.bounds.x
                    and n.bounds.y <= smallest.bounds.y
                    and n.bounds.right >= smallest.bounds.right
                    and n.bounds.bottom >= smallest.bounds.bottom
                )
            ]
            if overlapping_siblings:
                names = [
                    smallest.name or smallest.ref,
                    overlapping_siblings[0].name or overlapping_siblings[0].ref,
                ]
                return (
                    None,
                    DispositionCode.BLOCKED_AMBIGUOUS_TARGET,
                    f"Ambiguous coordinate ({px}, {py}) overlaps multiple sibling interactive controls: {names}.",
                )
            return (
                FusedTarget(
                    matched_ref=smallest.ref,
                    role=smallest.role,
                    name=smallest.name or None,
                    resolved_x=px,
                    resolved_y=py,
                    anchor_bounds=smallest.bounds,
                    fusion_method="point_hit_test",
                    anchor_confidence=0.96,
                ),
                None,
                f"Fused pixel ({px}, {py}) to AX node {smallest.ref} ({smallest.role} '{smallest.name}').",
            )

        # 2b. Proximity snap when a VLM click lands slightly off a button border
        near: list[tuple[float, AXNode]] = []
        for node in interactive_nodes:
            dist = node.bounds.distance_to_point(px, py)
            if dist <= snap_radius_px:
                near.append((dist, node))
        near.sort(key=lambda pair: (pair[0], pair[1].bounds.area))

        if near:
            best_dist, best_node = near[0]
            if (
                len(near) >= 2
                and (near[1][0] - best_dist) <= ambiguity_radius_px
                and near[1][0] <= ambiguity_radius_px
            ):
                return (
                    None,
                    DispositionCode.BLOCKED_AMBIGUOUS_TARGET,
                    (
                        f"Coordinate ({px}, {py}) is equidistant between controls "
                        f"'{best_node.name or best_node.ref}' and '{near[1][1].name or near[1][1].ref}'."
                    ),
                )
            cx, cy = best_node.bounds.center
            snap_conf = round(max(0.65, 0.95 - (best_dist / max(1.0, snap_radius_px)) * 0.25), 3)
            return (
                FusedTarget(
                    matched_ref=best_node.ref,
                    role=best_node.role,
                    name=best_node.name or None,
                    resolved_x=cx,
                    resolved_y=cy,
                    anchor_bounds=best_node.bounds,
                    fusion_method="proximity_snap",
                    anchor_confidence=snap_conf,
                ),
                None,
                f"Snapped pixel ({px}, {py}) by {best_dist:.1f}px to AX node {best_node.ref} ({best_node.name or best_node.role}).",
            )

        # 2c. Canvas / WebGL / non-AX surface fallback
        return (
            FusedTarget(
                matched_ref=None,
                role=None,
                name=None,
                resolved_x=px,
                resolved_y=py,
                anchor_bounds=None,
                fusion_method="raw_pixel_fallback",
                anchor_confidence=0.55,
            ),
            None,
            f"No AX anchor near ({px}, {py}); proceeding with raw pixel surface coordinates.",
        )

    # Case 3: Keyboard-only or WAIT action -> bind to focused node if present
    if action.kind in _KEYBOARD_ONLY_KINDS:
        focused = next((n for n in frame.ax_nodes if n.focused and n.enabled), None)
        if focused is not None:
            cx, cy = focused.bounds.center
            return (
                FusedTarget(
                    matched_ref=focused.ref,
                    role=focused.role,
                    name=focused.name or None,
                    resolved_x=cx,
                    resolved_y=cy,
                    anchor_bounds=focused.bounds,
                    fusion_method="focused_node",
                    anchor_confidence=0.95,
                ),
                None,
                f"Bound keyboard action to focused AX node {focused.ref} ({focused.name or focused.role}).",
            )
        return (
            FusedTarget(
                matched_ref=None,
                role=None,
                name=None,
                resolved_x=0,
                resolved_y=0,
                anchor_bounds=None,
                fusion_method="unanchored_keyboard",
                anchor_confidence=0.8,
            ),
            None,
            "Keyboard/wait action has no explicit coordinate target.",
        )

    return (
        None,
        DispositionCode.BLOCKED_AMBIGUOUS_TARGET,
        f"Pointer action '{action.kind.value}' requires either target_ref or (x, y) coordinates.",
    )
