# AGENTS.md

Instructions for AI coding agents (including OpenAI Codex) and contributors working on `skygate`.

## Project Overview

`skygate` is a deterministic, microsecond-latency control plane for real-time streaming Computer-Use Agents (CUAs). It combines NVIDIA NOCA-style observation-bound Optimistic Concurrency Control (OCC), Vercel `agent-desktop`/`agent-browser`-compatible ETag-scoped `@ref` + visual pixel fusion, Skydive-style Dual-Mode Action/Guidance SVG HUD overlays, human-in-the-loop preemption interlocks, speculative streaming burst tail-cancellation, a `stdio` MCP server, and a SHA-256 hash-chained `TraceLedger`.

## Repository Layout

- `src/skygate/models.py`: Strict frozen Pydantic v2 models (`Rect`, `AXNode`, `ObservationFrame`, `ProposedAction`, `DispositionCode`, `GatePolicy`, `GateDecision`, `GuidanceOverlay`, `HumanSignal`).
- `src/skygate/snapshot.py`: Deterministic SHA-256 `state_digest`, ETag-scoped `@s<digest>:eN` assignment, and structural `diff_frames`.
- `src/skygate/fusion.py`: Hybrid `@ref` + raw pixel coordinate hit-testing, proximity snapping, sibling ambiguity detection, and canvas fallback.
- `src/skygate/guard.py`: `SkyGateController` — human preemption, app/origin policy firewall, OCC drift/displacement checks, and dual-mode Guidance escalation.
- `src/skygate/guidance.py`: Skydive-style Guidance Mode HUD builder and zero-dependency SVG renderer.
- `src/skygate/stream.py`: `StreamingActionPipe` for speculative NDJSON bursts with fail-fast `ABORTED_SPECULATIVE_TAIL` cancellation.
- `src/skygate/adapters.py`: Translators for OpenAI Responses `computer_call`, Vercel `agent-desktop`/`agent-browser`, NVIDIA `NOCA`, and ByteDance `UI-TARS` / `Holo1.5`.
- `src/skygate/perceptual.py`: Zero-dependency 128-bit dual-gradient perceptual `dHash` ROI drift detector (`BLOCKED_VISUAL_PATCH_DRIFT`) for canvas/WebGL/VNC surfaces.
- `src/skygate/cdp_observer.py`: Chromium CDP `Accessibility.getFullAXTree` ingester and fail-closed `Input.dispatchMouseEvent` / `Input.insertText` compiler.
- `src/skygate/macos_bridge.py`: Native macOS JXA (`System Events`) accessibility probe script and dump parser.
- `src/skygate/osworld_eval.py`: OSWorld 2.0 trajectory replay evaluator and *Eidolon* (`arXiv:2612.21689`) speculative speedup scorer.
- `src/skygate/inspector.py`: Self-contained zero-CDN HTML5 time-travel trajectory and Skydive HUD inspector (`skygate inspect`).
- `src/skygate/trace.py` & `src/skygate/bench_data.py`: SHA-256 `TraceLedger` and 48-scenario streaming CUA safety benchmark.
- `src/skygate/mcp_server.py`: Zero-dependency `stdio` JSON-RPC 2.0 MCP server.
- `src/skygate/cli.py`: `skygate` CLI (`demo`, `benchmark`, `guidance`, `mcp`).
- `tests/`: Comprehensive unit, integration, MCP, CLI, and benchmark accuracy tests.

## Development Commands

```bash
ruff check src tests examples
ruff format --check src tests examples
uv run --with mypy --with pydantic mypy src
uv run --with pytest --with pytest-cov pytest -v --cov=skygate --cov-report=term-missing
PYTHONPATH=src python3 -m skygate.cli demo
PYTHONPATH=src python3 -m skygate.cli benchmark --min-accuracy 1.0
uv build
```

## Coding Rules

1. **Zero heavy core dependencies:** Keep runtime dependencies limited to `pydantic>=2.7`.
2. **Deterministic microsecond fast path:** No blocking I/O or network calls inside `SkyGateController.evaluate` or `StreamingActionPipe`.
3. **Fail-closed safety invariants:** Human preemption always runs before observation checks; destructive actions on unanchored pixels must be hard-blocked; speculative bursts must cancel remaining tail actions after any barrier.
4. **Strict typing:** Preserve `mypy --strict` across all modules in `src/skygate/` and keep `py.typed` intact.
5. **Regression tests for every safety rule:** Any new policy or adapter rule requires unit tests in `tests/` and a benchmark scenario in `src/skygate/bench_data.py`.
