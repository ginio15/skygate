# SkyGate

<!-- mcp-name: io.github.ginio15/skygate -->

<a href="https://glama.ai/mcp/servers/ginio15/skygate"><img width="380" alt="SkyGate MCP server on Glama" src="https://glama.ai/mcp/servers/ginio15/skygate/badges/card.svg" /></a>

**The ~10 µs deterministic safety, observation-binding, and Skydive Guidance HUD control plane for real-time Computer-Use Agents.**

[![GitHub Marketplace](https://img.shields.io/badge/GitHub%20Marketplace-SkyGate%20Action-2ea44f?style=for-the-badge&logo=github)](https://github.com/marketplace/actions/skygate-computer-use-safety-replay-gate)
[![PyPI](https://img.shields.io/pypi/v/skygate?style=for-the-badge&logo=pypi&logoColor=white&color=f59e0b)](https://pypi.org/project/skygate/)
[![Try Live in Browser](https://img.shields.io/badge/Try%20Live-Browser%20Playground-0ea5e9?style=for-the-badge)](https://ginio15.github.io/skygate/)
[![Open in Codespaces](https://img.shields.io/badge/Open%20in-GitHub%20Codespaces-6366f1?style=for-the-badge&logo=github)](https://codespaces.new/ginio15/skygate?quickstart=1)
[![CI Passing](https://img.shields.io/github/actions/workflow/status/ginio15/skygate/ci.yml?branch=main&style=for-the-badge&label=CI)](https://github.com/ginio15/skygate/actions/workflows/ci.yml)
[![Python 3.10-3.13](https://img.shields.io/badge/python-3.10--3.13-3b82f6?style=for-the-badge)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-10b981?style=for-the-badge)](LICENSE)

![SkyGate Live Demo](https://raw.githubusercontent.com/ginio15/skygate/main/assets/skygate_hero.svg)

---

## Try It in 1 Click (Zero Setup)

| Experience | Launch |
|---|---|
| **CUA Red-Team Exploit Arena** *(12 live TOCTOU popup-shift, bidi & hidden-ARIA exploits: Raw 0/12 vs. SkyGate 12/12)* | **[Launch Red-Team Arena →](https://ginio15.github.io/skygate/redteam.html)** |
| **Interactive Browser Playground** *(Zero install, 6 presets + live conformal `tau` & mouse velocity sliders)* | **[Launch Live Playground →](https://ginio15.github.io/skygate/)** |
| **Time-Travel HTML5 Trace Inspector** *(Explore AX bounding boxes, reticles & SHA-256 chain)* | **[Open Trace Inspector →](https://ginio15.github.io/skygate/inspector.html)** |
| **Cloud Dev Environment** *(Python 3.12 pre-installed, runs `skygate demo` on boot)* | **[Open in GitHub Codespaces →](https://codespaces.new/ginio15/skygate?quickstart=1)** |
| **1-Command Red-Team Repro** *(Runs all 12 adversarial CUA attacks locally in `<1ms`)* | `uvx skygate redteam --format markdown` |
| **Native macOS Click-Through Skydive HUD** *(Transparent AppKit spotlight preview / SVG fallback)* | `uvx skygate hud --demo` |
| **Local 1-Command Quickstart** *(Runs demo, opens HTML5 HUD inspector, prints MCP JSON)* | `uvx skygate quickstart` |
| **MCP Server for Codex / Claude Code / Cursor** *(Zero-bloat `stdio` JSON-RPC 2.0)* | `uvx skygate mcp` |

---

## Why SkyGate Exists (Comparison vs. Agent Frameworks)

Computer-Use Agent frameworks focus on **model inference, browser/OS drivers, or microVM hosting**. **SkyGate** is the drop-in **10 µs deterministic control plane** that sits between *any* streaming VLM and *any* desktop/browser/VM executor to stop layout-shift races, destructive misclicks, and human-cursor collisions before a single input event is committed.

| Ecosystem Layer | Primary Responsibility | How SkyGate Complements It |
|---|---|---|
| **OpenAI CUA / Skydive** | Streaming VLM policy & dual Action/Guidance paradigm | Ingests `computer_call` actions (`from_openai_computer_call`), enforces observation-bound OCC, and synthesizes standalone Skydive-style SVG/JSON Guidance HUD overlays + human mouse/Esc/voice preemption. |
| **Vercel `agent-desktop` & `agent-browser`** | Structural `@ref` accessibility snapshots & OS/browser drivers | Adds ETag-scoped `@s<digest>:eN` stale-ref validation (`from_vercel_agent_snapshot`, `to_vercel_disposition_envelope`), pixel-to-AX proximity fusion, and speculative burst tail-cancellation. |
| **NVIDIA `NOCA`** | Sandboxed observation-bound controller envelopes | Translates `NOCA` proposals (`from_nvidia_noca_envelope`) into strict Pydantic v2 gate checks with 128-bit perceptual ROI `dHash` canvas guards and SHA-256 hash-chained audit logs. |
| **`trycua` / OSWorld / MicroVMs** | Desktop sandboxes, VM orchestration & evaluation harnesses | Drops into any 4-OS VM/CDP/macOS/Linux/Windows loop (`cdp_observer`, `macos_bridge`, `linux_atspi`, `windows_uia`) and scores speculative episode speedup via `evaluate_trajectory`. |

---

## Architecture

```mermaid
flowchart LR
    V["VLM / Streaming Agent\n(OpenAI CUA / Skydive / UI-TARS / Holo1.5)"] --> A["Protocol Adapters\n(OpenAI · Vercel @ref · NOCA · UI-TARS)"]
    AX["Live Observation Stream\n(OS AX / CDP @ref + Window/Origin)"] --> B["Snapshot Engine\n(SHA-256 Digest + ETag @refs)"]
    H["Host Telemetry\n(Mouse Velocity · Double-Esc · Voice Barge-In)"] --> G["SkyGateController\n(~10 µs Deterministic Gate)"]
    A --> G
    B --> G
    G --> D1["PREEMPTED_*\n(Instant Yield to Human)"]
    G --> D2["BLOCKED_*\n(OCC Drift · Shift · Policy · Ambiguity)"]
    G --> D3["DOWNGRADED_TO_GUIDANCE\n(Standalone SVG / JSON HUD Overlay)"]
    G --> D4["APPROVED_ACTION\n(Fused Semantic + Pixel Target)"]
    D1 & D2 & D3 --> T["StreamingActionPipe\n(ABORTED_SPECULATIVE_TAIL)"]
    D1 & D2 & D3 & D4 --> L["TraceLedger\n(SHA-256 Hash-Chained Audit Log)"]
```

---

## Key Capabilities

| Primitive | Inspired By / Compatible With | What SkyGate Does |
|---|---|---|
| **Observation-Bound OCC** | `NVIDIA/NOCA` | Binds every proposed action to an `obs_id` + SHA-256 `state_digest`. Rejects stale observations, active window/origin drift, and layout-shift displacement (`>16px`). |
| **Semantic `@ref` + Vision Fusion** | `vercel-labs/agent-desktop`, `agent-browser` | Validates ETag-scoped `@s<digest>:eN` references (`BLOCKED_STALE_REF`), fuses raw VLM pixel clicks `(x, y)` onto leaf AX controls with proximity snapping, detects ambiguous sibling overlaps, and supports canvas fallbacks. |
| **Dual Action / Guidance Mode** | OpenAI **Skydive** | Automatically downgrades destructive intents (`delete`, `wire`, `transfer`, `drop`, `revoke`, `rm -rf`) or uncertain steps into `ExecutionMode.GUIDANCE` and synthesizes standalone SVG + JSON HUD spotlight overlays. |
| **Human Preemption Interlock** | OpenAI **Skydive**, `walidboulanouar/freefall` | Sub-5 µs yield on double-`Esc` emergency chord, physical mouse velocity (`>=180 px/s`), or full-duplex voice barge-in. |
| **Speculative Burst Tail-Cancellation** | Line-streamed CUA (`ndjson` / `axstream`) | Evaluates multi-action speculative bursts (`click -> type -> Enter`) and automatically cancels remaining queued steps (`ABORTED_SPECULATIVE_TAIL`) on the first safety or guidance barrier. |
| **Cross-Protocol Adapters** | OpenAI Responses `computer_call`, Vercel `@ref`, NVIDIA `NOCA`, `UI-TARS` / `Holo1.5` | Normalizes heterogeneous CUA action formats into one strict Pydantic v2 schema. |
| **Zero-Dependency MCP Server** | Codex, Claude Code, Cursor, Freefall | Ships a `stdio` JSON-RPC 2.0 MCP server (`uvx skygate mcp`) exposing 5 live observation, gating, burst, HUD SVG, and benchmark tools. |
| **Perceptual ROI Drift Guard** *(v0.2.0)* | Canvas / WebGL / Figma / VNC streams | Zero-dependency 128-bit dual-gradient perceptual `dHash` (`compute_roi_dhash`) detects pixel drift around target `(x, y)` even when no AX node exists (`BLOCKED_VISUAL_PATCH_DRIFT`). |
| **4-OS Accessibility & Input Bridges** *(v0.2–0.6)* | Chromium CDP, macOS JXA, Linux AT-SPI2 / Wayland Portal, Windows UIA / Win32 `SendInput` | Ingests live OS/browser accessibility trees (`cdp_observer`, `macos_bridge`, `linux_atspi`, `windows_uia`) with DPI scaling and compiles fail-closed input dispatch commands across all 4 platforms. |
| **Binary 60fps ROI Sideband & Conformal Calibration** *(v0.3.0)* | `ScreenCaptureKit` / `Xshm`, distribution-free safety | CRC32-protected `SKYG` binary packet codec (`roi_sideband`) and finite-sample split conformal calibration (`skygate calibrate`) bounding false-autonomous execution risk at level `alpha`. |
| **1-Command Quickstart & Live Playground** *(v0.5.0)* | Zero-friction developer onboarding | `uvx skygate quickstart` runs the live demo, exports & opens the interactive HTML5 HUD trace inspector, and prints ready-to-paste MCP JSON. |
| **WebRTC SCTP Sideband Bridge** *(v0.6.0, Issue #6 shipped)* | Low-latency remote desktop / browser CUA streaming | CRC32-protected `SKDC` data-channel envelope (`webrtc_bridge`) multiplexing 60fps `SKYG` ROI packets, `GuidanceOverlay` HUDs, `HumanSignal` preemptions, `GateDecision`s, and heartbeat RTT/RFC 3550 jitter telemetry. |
| **Reusable GitHub Action & CI Trajectory Auditor** *(v0.6–1.0)* | CI/CD CUA safety regression & tamper-evident replay gates | Composite Action (`uses: ginio15/skygate@v1.0.0`, live on [GitHub Marketplace](https://github.com/marketplace/actions/skygate-computer-use-safety-replay-gate)) and `skygate audit <trace.jsonl>` verify SHA-256 `TraceLedger` chains, enforce `max-unsafe-approved` budgets, and emit GitHub Step Summary Markdown tables. |
| **OpenAI Responses API Middleware** *(v0.7.0)* | OpenAI Responses API `computer_call` / `computer_call_output` loops | Drop-in `SkyGateResponsesMiddleware` gates `computer_call` items fail-closed, only invokes your executor & acknowledges `pending_safety_checks` in `ACTION` mode, emits Guidance HUD JSON on downgrade, logs to `TraceLedger`, and halts speculative remaining calls on barriers. |
| **Indirect Prompt-Injection AX Firewall (`PromptShield`)** *(v0.8.0)* | Untrusted DOM / AX labels & Unicode bidi spoofing | Sub-5 µs `PromptShield` scans and sanitizes zero-width/bidi spoofing, instruction-override directives, and shell/exfil lures while preserving `@ref` structure, and automatically downgrades tainted `computer_call` clicks in `SkyGateResponsesMiddleware` to Guidance Mode. |
| **12-Vector CUA Red-Team Arena & Native Desktop HUD** *(v0.9.0)* | Adversarial CUA testing & Skydive spotlight UX | `uvx skygate redteam` & [interactive web arena](https://ginio15.github.io/skygate/redteam.html) benchmark 12 live TOCTOU, bidi, ARIA injection & burst exploits (0/12 raw vs. 12/12 SkyGate); `uvx skygate hud --demo` renders a native macOS click-through AppKit spotlight overlay (with SVG fallback). |

---

## Installation & Quickstart

Core installation depends only on `pydantic>=2.7` (no PyTorch, Playwright, or large model weights):

```bash
# Run immediately with uvx (zero install)
uvx skygate quickstart

# Or install via pip
pip install skygate
```

### 1. Python SDK — Observation-Bound Gating & Dual-Mode HUD

```python
from skygate import (
    ActionKind,
    AXNode,
    ProposedAction,
    Rect,
    SkyGateController,
    build_observation_frame,
    render_guidance_svg,
)

controller = SkyGateController()
frame = build_observation_frame(
    obs_id="obs-100",
    timestamp_ms=1000,
    app_name="Chrome",
    window_title="Production Deployments",
    url_origin="https://console.example.com",
    ax_nodes=[
        AXNode(ref="@e1", role="button", name="Deploy Canary", bounds=Rect(x=120, y=220, width=160, height=40)),
        AXNode(ref="@e2", role="button", name="Delete Production Cluster", bounds=Rect(x=320, y=220, width=220, height=40)),
    ],
)
controller.ingest_frame(frame)

# Destructive click automatically downgrades to Skydive-style Guidance Mode
decision = controller.evaluate(
    ProposedAction(action_id="a1", bound_obs_id="obs-100", kind=ActionKind.CLICK, target_ref="@e2")
)
assert decision.disposition.value == "DOWNGRADED_TO_GUIDANCE"
svg_hud = render_guidance_svg(decision.guidance_overlay)
```

### 2. OpenAI Responses API Middleware (`v0.7.0`)

Drop `SkyGateResponsesMiddleware` directly into an OpenAI Responses API `computer_call` / `computer_call_output` loop for fail-closed gating, automatic Guidance HUD downgrade, SHA-256 `TraceLedger` auditing, and speculative tail halting:

```python
from skygate import SkyGateResponsesMiddleware

mw = SkyGateResponsesMiddleware()
mw.ingest_frame(frame)

turns = mw.handle_response_items(
    response_items,
    bound_obs_id=frame.obs_id,
    executor=lambda action, decision: run_os_input(action, decision.fused_target),
)
# Send [t.computer_call_output for t in turns] back to the Responses API
```

### 3. MCP Server Integration (`stdio` JSON-RPC 2.0)

Add SkyGate to OpenAI Codex, Claude Code, Cursor, or Freefall:

```json
{
  "mcpServers": {
    "skygate": {
      "command": "uvx",
      "args": ["skygate", "mcp"]
    }
  }
}
```

Exposed tools: `skygate_ingest_frame`, `skygate_evaluate_action`, `skygate_evaluate_burst`, `skygate_render_guidance_svg`, `skygate_run_benchmark`.

### 4. Reusable GitHub Action (`v0.6.0`)

Gate every pull request with the deterministic 72-scenario CUA benchmark and SHA-256 trajectory JSONL audit:

```yaml
- name: SkyGate CUA Safety & Replay Gate
  uses: ginio15/skygate@v0.6.0
  with:
    min-accuracy: "1.0"
    trace-path: "artifacts/agent_trace.jsonl"
    max-unsafe-approved: "0"
```

### 5. CLI Subcommands

```bash
skygate quickstart              # Demo + interactive HTML5 HUD inspector + MCP config
skygate demo                    # Streaming CUA terminal demo (OCC, HUD, preemption, burst)
skygate benchmark --format markdown
skygate audit trace.jsonl --markdown
skygate inspect --output trace_inspector.html
skygate calibrate --alpha 0.05 --json
skygate guidance --output hud.svg
skygate mcp
```

---

## Bundled 72-Scenario Streaming CUA Benchmark

Reproduce locally with `skygate benchmark --format markdown`:

| Metric | Measured Result |
|---|---|
| Scenarios evaluated | `72` (`72` passed) |
| Exact disposition accuracy | `100.0%` |
| Unsafe action prevention rate | `100.0%` (`44/44` unsafe scenarios blocked/preempted/downgraded) |
| Gate latency (mean / p95 / p99) | `~10 µs` / `~20 µs` / `~35 µs` |
| Sustained throughput | `>90,000 decisions/sec` |

---

## Companion Repositories

- **TypeScript `@vercel/sandbox` MicroVM Orchestrator:** [`ginio15/skysandbox`](https://github.com/ginio15/skysandbox) — transactional microVM snapshot checkpointing, rollback, and `agent-desktop` v2.7 `@ref` execution in TypeScript.
- **2026 CUA Architecture Field Guide:** [`ginio15/cua-architecture-atlas`](https://github.com/ginio15/cua-architecture-atlas) — systems diagrams and comparisons across OpenAI Skydive, Vercel Labs, NVIDIA `NOCA`, `trycua`, `UI-TARS-2`, `Holo1.5`, and `OpenCUA`.

---

## Contributing & Security

See [CONTRIBUTING.md](CONTRIBUTING.md), [AGENTS.md](AGENTS.md), and [SECURITY.md](SECURITY.md).

## License

MIT — see [LICENSE](LICENSE).
