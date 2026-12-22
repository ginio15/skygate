# Changelog

All notable changes to `skygate` will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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
