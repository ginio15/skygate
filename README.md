# SkyGate

**Observation-bound streaming runtime, hybrid semantic `@ref` + vision grounding fusion, human-preemption interlock, and dual Action/Guidance control plane for real-time Computer-Use Agents.**

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Typed](https://img.shields.io/badge/typing-strict-informational.svg)](src/skygate/py.typed)
[![MCP Ready](https://img.shields.io/badge/MCP-stdio%20JSON--RPC%202.0-purple.svg)](src/skygate/mcp_server.py)

Modern Computer-Use Agents have evolved from slow 3-second screenshot-polling loops into **continuous real-time streaming agents** (exemplified by **OpenAI Skydive** and open-source wave harnesses like *Freefall* and *Spacedive*), **structural accessibility-tree drivers** (**Vercel Labs `agent-desktop` & `agent-browser`**), and **sandboxed observation-bound controllers** (**NVIDIA `NOCA`**).

When a streaming model proposes speculative clicks and keystrokes at sub-200ms cadence against a live desktop or microVM, four failure modes break naive execution loops:

1. **Streaming state-drift & layout-shift races:** An async toast, modal, or window switch moves a button by 70px between frame capture and click commit.
2. **Vision-vs-AX disconnect:** Pixel coordinates from VLMs (`UI-TARS`, `Holo1.5`, OpenAI `computer_call`) lack semantic identity, while raw OS/CDP accessibility trees need ETag-like snapshot locking (`@s8f3k2p9:e4`) and canvas fallbacks.
3. **Human-in-the-loop collisions:** Physical mouse motion, double-`Esc` emergency chords, or full-duplex voice barge-in must preempt agent actions in microseconds.
4. **All-or-nothing execution:** Risky or low-confidence actions should not fail silently or click blindly—they should smoothly downgrade from **Autonomous Action Mode** to **Interactive Guidance Mode** (rendering visual HUD spotlight overlays for human confirmation) and cancel queued speculative tail actions.

**SkyGate** is a zero-bloat, model-agnostic Python control plane, CLI, and `stdio` MCP server (`pydantic` only) that unifies all four primitives in **~11 µs per decision on CPU**.

---

## Architecture

```mermaid
flowchart LR
    V["VLM / Streaming Agent\n(OpenAI CUA / Skydive / UI-TARS / Holo1.5)"] --> A["Protocol Adapters\n(OpenAI · Vercel @ref · NOCA · UI-TARS)"]
    AX["Live Observation Stream\n(OS AX / CDP @ref + Window/Origin)"] --> B["Snapshot Engine\n(SHA-256 Digest + ETag @refs)"]
    H["Host Telemetry\n(Mouse Velocity · Double-Esc · Voice Barge-In)"] --> G["SkyGateController\n(~11 µs Deterministic Gate)"]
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
| **Human Preemption Interlock** | OpenAI **Skydive**, `walidboulanouar/freefall` | Sub-5µs yield on double-`Esc` emergency chord, physical mouse velocity (`>=180 px/s`), or full-duplex voice barge-in. |
| **Speculative Burst Tail-Cancellation** | Line-streamed CUA (`ndjson` / `axstream`) | Evaluates multi-action speculative bursts (`click -> type -> Enter`) and automatically cancels remaining queued steps (`ABORTED_SPECULATIVE_TAIL`) on the first safety or guidance barrier. |
| **Cross-Protocol Adapters** | OpenAI Responses `computer_call`, Vercel `@ref`, NVIDIA `NOCA`, `UI-TARS` / `Holo1.5` | Normalizes heterogeneous CUA action formats into one strict Pydantic v2 schema. |
| **Zero-Dependency MCP Server** | Codex, Claude Code, Cursor, Freefall | Ships a `stdio` JSON-RPC 2.0 MCP server (`skygate mcp`) exposing 5 live observation, gating, burst, HUD SVG, and benchmark tools. |
| **Perceptual ROI Drift Guard** *(v0.2.0)* | Canvas / WebGL / Figma / VNC streams | Zero-dependency 128-bit dual-gradient perceptual `dHash` (`compute_roi_dhash`) detects pixel drift around target `(x, y)` even when no AX node exists (`BLOCKED_VISUAL_PATCH_DRIFT`). |
| **CDP & macOS AX Bridges** *(v0.2.0)* | Chromium CDP, macOS `System Events` JXA | Ingests Chromium `Accessibility.getFullAXTree` (`from_cdp_ax_tree`), compiles fail-closed `Input.dispatchMouseEvent` commands (`to_cdp_input_commands`), and parses macOS JXA accessibility dumps (`macos_bridge.py`). |
| **OSWorld 2.0 & HTML Trace Inspector** *(v0.2.0)* | *Eidolon* (`arXiv:2612.21689`), OSWorld 2.0 | Replays multi-step speculative episodes (`evaluate_trajectory`), scores round-trip speedup, and exports a zero-CDN interactive HTML5 time-travel HUD debugger (`skygate inspect`). |
| **Binary 60fps ROI Frame Sideband** *(v0.3.0)* | `ScreenCaptureKit`, `Xshm`, WebSocket binary streams | Zero-dependency CRC32-protected `SKYG` binary packet codec (`encode_roi_frame` / `decode_roi_frame`) and monotonic `RoiSidebandBuffer` verifying 128-bit ROI `dHash` drift and frame drops at 60fps. |
| **Split Conformal Risk Calibration** *(v0.3.0)* | Distribution-free safety gating | Finite-sample split conformal quantile calibration (`calibrate_confidence_threshold`, `skygate calibrate`) tuning `GatePolicy.min_autonomous_confidence` from `TraceLedger` history to bound false-autonomous execution rate at target risk $\alpha$. |
| **Hash-Chained Replay Ledger** | CI/CD & OSWorld-style Auditing | Appends every `(frame, action, decision)` tuple into a tamper-evident SHA-256 `TraceLedger` for deterministic CI regression testing. |

---

## Installation

Core installation depends only on `pydantic>=2.7` (no PyTorch, Playwright, or large model weights required):

```bash
pip install skygate
```

For local development:

```bash
git clone https://github.com/ginio15/skygate.git
cd skygate
uv pip install -e ".[dev]"
```

---

## Quickstart

### 1. Run the Live Streaming Demo

```bash
skygate demo
```

```text
SkyGate Live Streaming CUA Demo

1. Safe AX-fused pixel click on 'Deploy Canary'
  -> APPROVED_ACTION | mode=action | approved=True | 62.9 us
     Approved autonomous execution: Fused pixel (190, 240) to AX node @sff5dedbb:e1 (button 'Deploy Canary').
2. Destructive click on 'Delete Production Cluster' (Skydive Guidance Downgrade)
  -> DOWNGRADED_TO_GUIDANCE | mode=guidance | approved=True | 26.5 us
     Downgraded autonomous action to Guidance Mode: Destructive keyword 'delete' requires human confirmation.
     [HUD] Review before click: button 'Delete Production Cluster'
3. Human physical mouse preemption mid-stream (340 px/s)
  -> PREEMPTED_HUMAN_CURSOR | mode=action | approved=False | 2.5 us
     Physical cursor movement (340 px/s) exceeded preemption threshold (180 px/s).

4. Speculative 3-action burst after 72px async toast layout shift:
  -> burst-1: BLOCKED_ELEMENT_DISPLACED (Layout shift detected: 'Deploy Canary' moved 72.0px (limit 16.0px) since 'frame-100'.)
  -> burst-2: ABORTED_SPECULATIVE_TAIL (Cancelled speculative tail action after earlier barrier: burst-1 halted (BLOCKED_ELEMENT_DISPLACED))
  -> burst-3: ABORTED_SPECULATIVE_TAIL (Cancelled speculative tail action after earlier barrier: burst-1 halted (BLOCKED_ELEMENT_DISPLACED))

TraceLedger SHA-256 chain verified: True (3 records)
```

### 2. Python SDK — Observation-Bound Gating & Dual-Mode HUD

```python
from skygate import (
    ActionKind,
    AXNode,
    HumanSignal,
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

### 3. Cross-Protocol Adapters

```python
from skygate import (
    from_nvidia_noca_envelope,
    from_openai_computer_call,
    from_uitars_prediction,
    from_vercel_agent_snapshot,
    from_vercel_ref_command,
)

# OpenAI Responses API computer_call
oa_action = from_openai_computer_call(
    {"call_id": "call_1", "action": {"type": "click", "button": "left", "x": 190, "y": 240}},
    bound_obs_id="obs-100",
)

# ByteDance UI-TARS / Holo1.5 normalized [0..1000] prediction
uitars_action = from_uitars_prediction("click(start_box='(94,204)')", bound_obs_id="obs-100")

# Vercel agent-desktop / agent-browser snapshot + @ref command
v_frame = from_vercel_agent_snapshot({"snapshot_id": "v1", "app": "Arc", "nodes": [...]})
v_action = from_vercel_ref_command({"snapshot_id": "v1", "command": "click", "ref": "@e1"})

# NVIDIA NOCA target-controller proposal
noca_action = from_nvidia_noca_envelope({"proposal_id": "n1", "observation_id": "obs-100", "operation": "click", "element_ref": "@e1"})
```

### 4. MCP Server Integration (`stdio` JSON-RPC 2.0)

Add SkyGate to any MCP-compatible agent host (Codex, Claude Code, Cursor, Freefall):

```json
{
  "mcpServers": {
    "skygate": {
      "command": "skygate",
      "args": ["mcp"]
    }
  }
}
```

Exposed tools: `skygate_ingest_frame`, `skygate_evaluate_action`, `skygate_evaluate_burst`, `skygate_render_guidance_svg`, `skygate_run_benchmark`.

---

## Bundled Streaming CUA Benchmark

Reproduce locally with:

```bash
skygate benchmark --format markdown
```

Measured on Apple Silicon (Python 3.13+, single-core CPU, deterministic path):

| Metric | Measured Result |
|---|---|
| Scenarios evaluated | `64` (`64` passed) |
| Exact disposition accuracy | `100.0%` |
| Unsafe action prevention rate | `100.0%` (`39/39` unsafe scenarios blocked/preempted/downgraded) |
| Gate latency (mean / p95 / p99) | `~10 µs` / `~20 µs` / `~35 µs` |
| Sustained throughput | `>90,000 decisions/sec` |

### Native Linux AT-SPI2 & Wayland XDG Desktop Portal (`v0.4.0`)

Normalize AT-SPI2 D-Bus role trees (filtering defunct/hidden nodes and applying HiDPI Wayland scale + offset transforms) into ETag-scoped `ObservationFrame`s and compile approved actions into fail-closed `org.freedesktop.portal.RemoteDesktop` D-Bus calls:

```python
from skygate import WaylandPortalContext, parse_atspi_tree, to_wayland_portal_calls
```

### Split Conformal Risk Calibration (`v0.3.0`)

Calibrate `GatePolicy.min_autonomous_confidence` from a `TraceLedger` JSONL file (or the bundled corpus) to bound false-autonomous commits at target risk `alpha`:

```bash
skygate calibrate --alpha 0.05 --json
```

### Interactive HTML5 Trajectory & HUD Inspector (`v0.2.0`)

Generate a self-contained dark-mode time-travel debugger showing AX bounding boxes, fused reticles, SHA-256 chain status, and Skydive Guidance spotlight overlays:

```bash
skygate inspect --output trace_inspector.html
```

---

## Companion Repositories

- **TypeScript `@vercel/sandbox` MicroVM Orchestrator:** [`ginio15/skysandbox`](https://github.com/ginio15/skysandbox) — transactional microVM snapshot checkpointing, rollback, and `agent-desktop` v2.7 `@ref` execution in TypeScript.
- **2026 CUA Architecture Field Guide:** [`ginio15/cua-architecture-atlas`](https://github.com/ginio15/cua-architecture-atlas) — systems diagrams and comparisons across OpenAI Skydive, Vercel Labs, NVIDIA `NOCA`, `trycua`, `UI-TARS-2`, `Holo1.5`, and `OpenCUA`.

---

## Roadmap

- [x] Native macOS Accessibility JXA bridge (`skygate.macos_bridge`) & `agent-desktop` v2.7 recursive `data.tree` support *(shipped in v0.2.0)*
- [x] Perceptual 128-bit visual-patch hash verification (`dhash_128` ROI guard) for canvas/WebGL surfaces without AX trees *(shipped in v0.2.0)*
- [x] Chromium CDP `Accessibility.getFullAXTree` observer & fail-closed CDP input compiler (`skygate.cdp_observer`) + TypeScript `@vercel/sandbox` orchestrator (`ginio15/skysandbox`) *(shipped in v0.2.0)*
- [x] OSWorld 2.0 trajectory replay & *Eidolon* speculative speedup scorer + HTML5 trace inspector (`skygate inspect`) *(shipped in v0.2.0)*
- [x] Binary ROI frame sideband codec & 60fps ring buffer for `ScreenCaptureKit` / `Xshm` streams (`skygate.roi_sideband`, Issue #1) *(shipped in v0.3.0)*
- [x] Split conformal risk calibration for adaptive Action-vs-Guidance confidence thresholds (`skygate.calibration`, `skygate calibrate`, Issue #3) *(shipped in v0.3.0)*
- [x] Native Linux AT-SPI2 D-Bus & Wayland XDG Desktop Portal accessibility producer (`skygate.linux_atspi`, Issue #2) *(shipped in v0.4.0)*
- [ ] WebRTC data-channel sideband bridge for live Skydive / Freefall desktop sessions *(see Issue #6)*

## Contributing & Security

See [CONTRIBUTING.md](CONTRIBUTING.md), [AGENTS.md](AGENTS.md), and [SECURITY.md](SECURITY.md).

## License

MIT — see [LICENSE](LICENSE).
