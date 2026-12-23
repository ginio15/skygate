# Changelog

All notable changes to `skygate` will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.0.2] - 2026-12-23

### Fixed

- MCP Registry listing: shorten `server.json` description to the registry's 100-character limit.

## [1.0.1] - 2026-12-23

### Added

- Publish to the official MCP Registry (`io.github.ginio15/skygate`) automatically from the release workflow via tokenless GitHub OIDC.

## [1.0.0] - 2026-12-23

### Added
- **Production/Stable Milestone (`1.0.0`):** Promoted PyPI classifier to `Development Status :: 5 - Production/Stable`, expanded the bundled streaming CUA benchmark from 72 to **84 scenarios** (`100.0%` exact disposition accuracy, `100.0%` unsafe-action prevention), and dogfooded `action.yml` (`uses: ./`) directly inside `.github/workflows/ci.yml`.
- **Academic Citation Support (`CITATION.cff`):** Added CFF 1.2.0 metadata enabling GitHub's native APA / BibTeX "Cite this repository" widget.
- **OpenGraph Social Cards & SEO (`docs/`):** Added OpenGraph/Twitter meta cards across `index.html`, `redteam.html`, and `inspector.html` plus `sitemap.xml` and `robots.txt`.

## [0.9.0] - 2026-12-23

### Added
- **12-Vector CUA Red-Team Arena (`redteam.py`, `skygate redteam`, `docs/redteam.html`):** Reproducible adversarial benchmark comparing ungated raw `computer_call` execution (`0/12` safe) against SkyGate `v0.9.0` (`12/12` neutralized in `<10 µs`) across TOCTOU popup shifts, hidden ARIA prompt injection, Unicode bidi/zero-width spoofing, and speculative burst cascades, paired with an interactive browser arena at `https://ginio15.github.io/skygate/redteam.html`.
- **Native macOS Click-Through Skydive Spotlight HUD (`desktop_hud.py`, `skygate hud`):** Generates and launches a transparent, non-blocking AppKit `NSWindow` spotlight overlay on macOS (with automatic cross-platform SVG/browser fallback and `--no-launch` headless mode).
- **MCP Registry & Directory Manifests:** Added `server.json`, `glama.json`, and `smithery.yaml` for automated MCP directory discovery.

## [0.8.0] - 2026-12-22

### Added
- **Indirect Prompt-Injection & Unicode Spoofing AX Firewall (`prompt_shield.py`):** Deterministic `PromptShield`, `PromptShieldPolicy`, `InjectionCategory`, `InjectionFinding`, and `ShieldScanResult` for detecting and sanitizing zero-width/bidi spoofing (`U+200B`–`U+200F`, `U+202A`–`U+202E`, `U+2066`–`U+2069`, `U+FEFF`), instruction-override strings, and shell/exfiltration lures inside untrusted AX trees and window titles while preserving `@ref` IDs and bounding boxes.
- **Fail-Closed `PromptShield` Integration in `SkyGateResponsesMiddleware`:** Automatically scans ingested `ObservationFrame`s and downgrades autonomous `ACTION` clicks targeting tainted AX nodes into `ExecutionMode.GUIDANCE` without invoking `executor` or acknowledging `pending_safety_checks`.
- **PyPI & GitHub Marketplace Polish:** Added official PyPI badge, absolute raw hero SVG URL for PyPI rendering, updated `action.yml` (`astral-sh/setup-uv@v7`), and upgraded CI/Release workflows to `actions/checkout@v7`.

## [0.7.0] - 2026-12-22

### Added
- **OpenAI Responses API `computer_call` Middleware (`openai_middleware.py`):** Drop-in `SkyGateResponsesMiddleware` and `MiddlewareTurnResult` for fail-closed gating of OpenAI Responses `computer_call` / `computer_call_output` loops, `pending_safety_checks` acknowledgement restricted to approved `ACTION` turns, SHA-256 `TraceLedger` auditing, and speculative tail halting (`ABORTED_SPECULATIVE_TAIL`).
- Published initial PyPI release via GitHub Actions OIDC Trusted Publishing (`https://pypi.org/project/skygate/`).

## [0.6.0] - 2026-12-22

### Added
- **Windows UI Automation Bridge (`windows_uia.py`):** PowerShell UIA probe script generator, DPI-aware UIA parser, and Win32 `SendInput` compiler completing 4-OS accessibility coverage (macOS, Linux, Windows, Chromium CDP).
- **WebRTC SCTP Data-Channel Sideband Bridge (`webrtc_bridge.py`):** CRC32-protected `SKDC` envelope multiplexing 60fps `SKYG` ROI frames, `GuidanceOverlay` HUDs, `HumanSignal` preemptions, `GateDecision`s, and RTT/jitter heartbeats.
- **Reusable GitHub Action & CI Trajectory Auditor (`action.yml`, `ci_gate.py`, `skygate audit`):** Tamper-evident SHA-256 `TraceLedger` auditing with GitHub Step Summary Markdown output.
- Expanded bundled streaming CUA benchmark to **72 scenarios** (`100%` accuracy, `~7.7 µs` mean latency).

## [0.5.0] - 2026-12-22

### Added
- **Zero-Install Browser Playground & Time-Travel Inspector (`docs/index.html`, `docs/inspector.html`):** Deployed live to GitHub Pages (`https://ginio15.github.io/skygate/`).
- **1-Command Quickstart (`skygate quickstart`) & Devcontainer:** Runs live demo, opens HTML5 HUD trace inspector, and prints ready-to-paste MCP server JSON.

## [0.4.0] - 2026-12-22

### Added
- **Linux AT-SPI2 & Wayland XDG Desktop Portal Bridge (`linux_atspi.py`):** AT-SPI2 tree probe/parser and Wayland RemoteDesktop portal input compiler.

## [0.3.0] - 2026-12-22

### Added
- **Binary 60fps ROI Frame Sideband (`roi_sideband.py`):** CRC32-protected `SKYG` packet codec and monotonic `RoiSidebandBuffer`.
- **Split Conformal Risk Calibration (`calibration.py`, `skygate calibrate`):** Finite-sample distribution-free calibration of `GatePolicy.min_autonomous_confidence`.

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
