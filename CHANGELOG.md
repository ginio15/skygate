# Changelog

All notable changes to `skygate` will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.0] - 2026-12-22

### Added
- **Perceptual ROI Patch Hashing (`perceptual.py`):** Zero-dependency 128-bit dual-gradient perceptual `dHash` (`dhash_128`, `compute_roi_dhash`, `patch_drift_ratio`) integrated into `SkyGateController` (`DispositionCode.BLOCKED_VISUAL_PATCH_DRIFT`) to guard `<canvas>`, WebGL, Figma, and VNC surfaces without AX trees.
- **Chromium CDP Observer & Fail-Closed Input Compiler (`cdp_observer.py`):** Converts live CDP `Accessibility.getFullAXTree` snapshots into ETag-scoped `ObservationFrame`s (`from_cdp_ax_tree`) and compiles approved actions into `Input.dispatchMouseEvent` / `Input.insertText` / `Input.dispatchKeyEvent` payloads (`to_cdp_input_commands`).
- **Native macOS JXA Accessibility Bridge (`macos_bridge.py`):** `build_jxa_ax_probe_script`, `parse_macos_ui_dump`, and `capture_macos_frontmost_window`.
- **`vercel-labs/agent-desktop` v2.7 Recursive Tree & Disposition Support (`adapters.py`):** Parses recursive `data.tree` (`ref_id`, `available_actions`, `children`) snapshots and emits v2.7 `{ delivery, retry }` envelopes (`to_vercel_disposition_envelope`).
- **OSWorld 2.0 Trajectory Replay & *Eidolon* Speculative Speedup Scorer (`osworld_eval.py`):** `evaluate_trajectory` scores safety barriers, Guidance handoffs, tail-cancellations, and speculative round-trip speedup (`arXiv:2612.21689`).
- **Interactive HTML5 Trajectory & Skydive HUD Time-Travel Inspector (`inspector.py`, `skygate inspect`):** Self-contained, zero-CDN interactive debugger visualizing `AXNode` bounding boxes, fused reticles, SHA-256 hash-chain status, and Guidance overlays.
- Expanded bundled streaming CUA benchmark from 36 to **48 scenarios** (`100%` accuracy, `100%` unsafe-action prevention).

## [0.1.0] - 2026-12-22

### Added
- `SkyGateController`: deterministic observation-bound Optimistic Concurrency Control (OCC), app/origin sandbox firewall, human-in-the-loop preemption interlocks (double-`Esc`, cursor velocity, full-duplex voice barge-in), and Skydive-style Dual-Mode escalation (`ExecutionMode.ACTION` -> `ExecutionMode.GUIDANCE`).
- `snapshot.py` & `fusion.py`: deterministic SHA-256 `state_digest`, ETag-scoped `@s<digest>:eN` ref assignment, structural UI diffing, leaf-node pixel hit-testing, proximity snapping, sibling ambiguity blocking, and canvas fallback.
- `guidance.py`: standalone zero-dependency SVG & JSON HUD overlay renderer for interactive visual guidance.
- `stream.py`: `StreamingActionPipe` for speculative NDJSON bursts with fail-fast `ABORTED_SPECULATIVE_TAIL` cancellation.
- `adapters.py`: protocol translators for OpenAI Responses `computer_call`, Vercel `agent-desktop`/`agent-browser`, NVIDIA `NOCA`, and ByteDance `UI-TARS` / `Holo1.5`.
- `mcp_server.py`: zero-dependency `stdio` JSON-RPC 2.0 MCP server exposing 5 computer-use safety and HUD tools.
- `trace.py` & `bench_data.py`: SHA-256 hash-chained `TraceLedger` and bundled 36-scenario streaming CUA safety & latency benchmark (`100%` accuracy, `100%` unsafe-action prevention, `~11 µs` mean latency).
- `skygate` CLI (`demo`, `benchmark`, `guidance`, `mcp`).
