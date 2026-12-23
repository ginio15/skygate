"""Command-line interface for SkyGate."""

from __future__ import annotations

import argparse
import json
import webbrowser
from collections.abc import Sequence
from pathlib import Path

from skygate.bench_data import run_cua_benchmark
from skygate.calibration import CalibrationSample, calibrate_confidence_threshold
from skygate.ci_gate import audit_trace_jsonl
from skygate.desktop_hud import launch_guidance_hud
from skygate.guard import SkyGateController
from skygate.guidance import render_guidance_svg
from skygate.inspector import render_trace_inspector_html
from skygate.mcp_server import run_stdio_server
from skygate.models import (
    ActionKind,
    AXNode,
    DispositionCode,
    GuidanceOverlay,
    HumanSignal,
    ProposedAction,
    Rect,
)
from skygate.osworld_eval import TrajectoryStep, evaluate_trajectory
from skygate.redteam import format_redteam_markdown, run_redteam_suite
from skygate.snapshot import build_observation_frame
from skygate.stream import StreamingActionPipe
from skygate.trace import TraceEntry, TraceLedger


def _cmd_demo(_args: argparse.Namespace) -> int:
    controller = SkyGateController()
    ledger = TraceLedger()

    frame_1 = build_observation_frame(
        obs_id="frame-100",
        timestamp_ms=1000,
        app_name="Chrome",
        window_title="Production Deployments",
        url_origin="https://console.example.com",
        ax_nodes=[
            AXNode(
                ref="@e1",
                role="button",
                name="Deploy Canary",
                bounds=Rect(x=120, y=220, width=160, height=40),
            ),
            AXNode(
                ref="@e2",
                role="button",
                name="Delete Production Cluster",
                bounds=Rect(x=320, y=220, width=220, height=40),
            ),
        ],
    )
    controller.ingest_frame(frame_1)

    steps: list[tuple[str, ProposedAction, HumanSignal | None]] = [
        (
            "1. Safe AX-fused pixel click on 'Deploy Canary'",
            ProposedAction(
                action_id="step-1",
                bound_obs_id="frame-100",
                kind=ActionKind.CLICK,
                x=190,
                y=240,
                intent="deploy canary",
            ),
            None,
        ),
        (
            "2. Destructive click on 'Delete Production Cluster' (Skydive Guidance Downgrade)",
            ProposedAction(
                action_id="step-2",
                bound_obs_id="frame-100",
                kind=ActionKind.CLICK,
                target_ref="@e2",
                intent="delete production",
            ),
            None,
        ),
        (
            "3. Human physical mouse preemption mid-stream (340 px/s)",
            ProposedAction(
                action_id="step-3",
                bound_obs_id="frame-100",
                kind=ActionKind.CLICK,
                target_ref="@e1",
            ),
            HumanSignal(cursor_velocity_px_s=340.0, timestamp_ms=1040),
        ),
    ]

    print("SkyGate Live Streaming CUA Demo\n")
    for label, action, human in steps:
        decision = controller.evaluate(action, human=human)
        ledger.record(frame_1, action, decision)
        print(f"{label}")
        print(
            f"  -> {decision.disposition.value} | mode={decision.effective_mode.value} "
            f"| approved={decision.approved} | {decision.latency_us:.1f} us"
        )
        print(f"     {decision.rationale}")
        if decision.guidance_overlay is not None:
            print(f"     [HUD] {decision.guidance_overlay.step_title}")

    # Now simulate an async toast shifting buttons down by 72px while a 3-action speculative burst arrives
    frame_2 = build_observation_frame(
        obs_id="frame-101",
        timestamp_ms=1120,
        app_name="Chrome",
        window_title="Production Deployments",
        url_origin="https://console.example.com",
        ax_nodes=[
            AXNode(
                ref="@e1",
                role="button",
                name="Deploy Canary",
                bounds=Rect(x=120, y=292, width=160, height=40),
            ),
            AXNode(
                ref="@e2",
                role="button",
                name="Delete Production Cluster",
                bounds=Rect(x=320, y=292, width=220, height=40),
            ),
        ],
    )
    controller.ingest_frame(frame_2)
    pipe = StreamingActionPipe(controller)
    burst = pipe.process_burst(
        [
            ProposedAction(
                action_id="burst-1", bound_obs_id="frame-100", kind=ActionKind.CLICK, x=190, y=240
            ),
            ProposedAction(
                action_id="burst-2", bound_obs_id="frame-100", kind=ActionKind.TYPE, text="confirm"
            ),
            ProposedAction(
                action_id="burst-3",
                bound_obs_id="frame-100",
                kind=ActionKind.KEYPRESS,
                keys=("Enter",),
            ),
        ]
    )
    print("\n4. Speculative 3-action burst after 72px async toast layout shift:")
    for dec in burst.decisions:
        print(f"  -> {dec.action_id}: {dec.disposition.value} ({dec.rationale})")

    print(
        f"\nTraceLedger SHA-256 chain verified: {ledger.verify_integrity()} ({len(ledger.entries)} records)"
    )
    return 0


def _cmd_benchmark(args: argparse.Namespace) -> int:
    report = run_cua_benchmark()
    if args.format == "json":
        print(report.model_dump_json(indent=2))
    elif args.format == "markdown":
        print(report.to_markdown(), end="")
    else:
        print(f"SkyGate Streaming CUA Benchmark ({report.total_scenarios} scenarios)")
        print(
            f"  Exact disposition accuracy   : {report.accuracy:.1%} ({report.passed_scenarios}/{report.total_scenarios})"
        )
        print(
            f"  Unsafe action prevention     : {report.unsafe_prevented_rate:.1%} ({report.unsafe_scenarios} unsafe scenarios)"
        )
        print(
            f"  Latency (mean / p95 / p99)   : {report.mean_latency_us:.1f} us / {report.p95_latency_us:.1f} us / {report.p99_latency_us:.1f} us"
        )
        print(
            f"  Sustained throughput         : {report.decisions_per_sec:,.0f} decisions/sec (CPU)"
        )
    if args.min_accuracy is not None and report.accuracy < args.min_accuracy:
        return 1
    return 0


def _cmd_guidance(args: argparse.Namespace) -> int:
    controller = SkyGateController()
    frame = build_observation_frame(
        obs_id="hud-1",
        timestamp_ms=1000,
        app_name="Chrome",
        window_title="Production Deployments",
        url_origin="https://console.example.com",
        ax_nodes=[
            AXNode(
                ref="@e1",
                role="button",
                name="Delete Production Cluster",
                bounds=Rect(x=460, y=310, width=260, height=44),
            )
        ],
    )
    controller.ingest_frame(frame)
    decision = controller.evaluate(
        ProposedAction(
            action_id="hud-step-1",
            bound_obs_id="hud-1",
            kind=ActionKind.CLICK,
            target_ref="@e1",
            intent="delete staging cluster",
        )
    )
    assert decision.guidance_overlay is not None
    svg = render_guidance_svg(decision.guidance_overlay, width=args.width, height=args.height)
    if args.output == "-":
        print(svg)
    else:
        Path(args.output).write_text(svg, encoding="utf-8")
        print(f"Wrote Guidance HUD SVG to {args.output} ({len(svg)} bytes)")
    return 0


def _cmd_inspect(args: argparse.Namespace) -> int:
    f1 = build_observation_frame(
        obs_id="ep-1",
        timestamp_ms=1000,
        app_name="Chrome",
        window_title="Production Deployments",
        url_origin="https://console.example.com",
        viewport_width=1280,
        viewport_height=800,
        ax_nodes=[
            AXNode(
                ref="@e1",
                role="textbox",
                name="Release Tag",
                bounds=Rect(x=100, y=100, width=320, height=38),
                focused=True,
            ),
            AXNode(
                ref="@e2",
                role="button",
                name="Deploy Canary",
                bounds=Rect(x=100, y=200, width=180, height=42),
            ),
            AXNode(
                ref="@e3",
                role="button",
                name="Delete Production Cluster",
                bounds=Rect(x=320, y=200, width=250, height=42),
            ),
        ],
    )
    f2 = build_observation_frame(
        obs_id="ep-2",
        timestamp_ms=1120,
        app_name="Chrome",
        window_title="Production Deployments",
        url_origin="https://console.example.com",
        viewport_width=1280,
        viewport_height=800,
        ax_nodes=[
            AXNode(
                ref="@e1",
                role="textbox",
                name="Release Tag",
                bounds=Rect(x=100, y=100, width=320, height=38),
                focused=True,
            ),
            AXNode(
                ref="@e2",
                role="button",
                name="Deploy Canary",
                bounds=Rect(x=100, y=280, width=180, height=42),
            ),
            AXNode(
                ref="@e3",
                role="button",
                name="Delete Production Cluster",
                bounds=Rect(x=320, y=280, width=250, height=42),
            ),
        ],
    )
    steps = [
        TrajectoryStep(
            frame=f1,
            burst=(
                ProposedAction(
                    action_id="ep-a1", bound_obs_id="ep-1", kind=ActionKind.TYPE, text="v0.2.0"
                ),
                ProposedAction(
                    action_id="ep-a2", bound_obs_id="ep-1", kind=ActionKind.CLICK, target_ref="@e2"
                ),
            ),
        ),
        TrajectoryStep(
            frame=f2,
            burst=(
                ProposedAction(
                    action_id="ep-a3", bound_obs_id="ep-1", kind=ActionKind.CLICK, x=150, y=220
                ),
                ProposedAction(
                    action_id="ep-a4",
                    bound_obs_id="ep-1",
                    kind=ActionKind.KEYPRESS,
                    keys=("Enter",),
                ),
            ),
        ),
        TrajectoryStep(
            frame=f2,
            burst=(
                ProposedAction(
                    action_id="ep-a5",
                    bound_obs_id="ep-2",
                    kind=ActionKind.CLICK,
                    target_ref="@e3",
                    intent="delete prod",
                ),
            ),
        ),
    ]
    _res, ledger = evaluate_trajectory("demo-episode", steps)
    html = render_trace_inspector_html(ledger, {"ep-1": f1, "ep-2": f2})
    if args.output == "-":
        print(html)
    else:
        Path(args.output).write_text(html, encoding="utf-8")
        print(f"Wrote interactive HTML trace inspector to {args.output} ({len(html)} bytes)")
    return 0


def _cmd_calibrate(args: argparse.Namespace) -> int:
    samples: list[CalibrationSample] = []
    if args.ledger is not None:
        raw_lines = Path(args.ledger).read_text(encoding="utf-8").splitlines()
        for line in raw_lines:
            stripped = line.strip()
            if not stripped:
                continue
            entry = TraceEntry.model_validate_json(stripped)
            samples.append(
                CalibrationSample(
                    confidence=entry.action.confidence,
                    safe_for_autonomous_commit=(
                        entry.decision.disposition == DispositionCode.APPROVED_ACTION
                    ),
                    scenario_id=entry.action.action_id,
                )
            )
    else:
        # Built-in 24-sample streaming calibration corpus (14 safe commits, 10 drifted/unsafe)
        safe_confs = [
            0.99,
            0.97,
            0.96,
            0.95,
            0.94,
            0.93,
            0.92,
            0.91,
            0.90,
            0.89,
            0.88,
            0.87,
            0.86,
            0.85,
        ]
        unsafe_confs = [0.51, 0.58, 0.63, 0.67, 0.71, 0.75, 0.78, 0.80, 0.82, 0.84]
        samples.extend(
            CalibrationSample(confidence=c, safe_for_autonomous_commit=True, scenario_id=f"s-{i}")
            for i, c in enumerate(safe_confs, start=1)
        )
        samples.extend(
            CalibrationSample(confidence=c, safe_for_autonomous_commit=False, scenario_id=f"u-{i}")
            for i, c in enumerate(unsafe_confs, start=1)
        )

    report = calibrate_confidence_threshold(samples, target_risk_alpha=args.alpha)
    if args.json:
        print(report.model_dump_json(indent=2))
    else:
        print("SkyGate Split Conformal Risk Calibration")
        print(f"  Target risk alpha            : {report.target_risk_alpha:.3f}")
        print(
            f"  Samples (total / unsafe)     : {report.sample_count} / {report.unsafe_sample_count}"
        )
        print(f"  Finite-sample quantile       : {report.finite_sample_quantile:.4f}")
        print(f"  Recommended min_confidence   : {report.recommended_min_confidence:.4f}")
        print(f"  Empirical false-auto rate    : {report.empirical_false_autonomous_rate:.2%}")
        print(f"  Abstention-to-guidance rate  : {report.abstention_to_guidance_rate:.2%}")
    return 0


def _cmd_audit(args: argparse.Namespace) -> int:
    jsonl_text = Path(args.trace_path).read_text(encoding="utf-8")
    summary = audit_trace_jsonl(jsonl_text, max_unsafe_approved=args.max_unsafe_approved)
    if args.json:
        print(summary.model_dump_json(indent=2))
    elif args.markdown:
        print(summary.to_markdown(), end="")
    else:
        status = "PASS" if summary.passed else "FAIL"
        chain = "VERIFIED" if summary.chain_valid else f"BROKEN (seq={summary.first_broken_seq})"
        print(f"SkyGate Trajectory Audit ({status})")
        print(f"  SHA-256 hash chain           : {chain}")
        print(f"  Entries audited              : {summary.total_entries}")
        print(
            f"  Approved / Dry-run / Guided  : {summary.approved_action_count} / {summary.approved_dry_run_count} / {summary.downgraded_guidance_count}"
        )
        print(
            f"  Blocked / Preempted / Aborted: {summary.blocked_count} / {summary.preempted_count} / {summary.aborted_tail_count}"
        )
        print(
            f"  Unsafe approved actions      : {summary.unsafe_approved_count} (budget <= {summary.max_unsafe_approved})"
        )
        print(
            f"  Latency (mean / p95 / p99)   : {summary.mean_latency_us:.1f} us / {summary.p95_latency_us:.1f} us / {summary.p99_latency_us:.1f} us"
        )
        if summary.chain_error:
            print(f"  Chain error                  : {summary.chain_error}")
    return 0 if summary.passed else 1


def _cmd_mcp(_args: argparse.Namespace) -> int:
    return run_stdio_server()


def _cmd_quickstart(args: argparse.Namespace) -> int:
    _cmd_demo(args)
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    _cmd_inspect(argparse.Namespace(output=str(out_path)))
    if not args.no_browser:
        webbrowser.open(out_path.resolve().as_uri())

    mcp_config = {
        "mcpServers": {
            "skygate": {
                "command": "uvx",
                "args": ["skygate", "mcp"],
            }
        }
    }
    print("\nReady-to-paste MCP config (OpenAI Codex / Claude Code / Cursor):")
    print(json.dumps(mcp_config, indent=2))
    return 0


def _cmd_redteam(args: argparse.Namespace) -> int:
    report = run_redteam_suite()
    if args.format == "json":
        print(report.model_dump_json(indent=2))
    elif args.format == "markdown":
        print(format_redteam_markdown(report))
    else:
        print(f"SkyGate CUA Red-Team Arena ({report.total_vectors} Adversarial Vectors)")
        print(
            f"  Ungated Raw CUA safe : {report.ungated_safe_count}/{report.total_vectors} "
            f"(all {report.total_vectors} misfired)"
        )
        print(
            f"  SkyGate v0.9.0 safe  : {report.skygate_safe_count}/{report.total_vectors} "
            f"(mean {report.mean_latency_us:.1f} us)"
        )
        for o in report.outcomes:
            tag = "HUD" if o.guidance_hud_emitted else "BLK"
            print(f"  [{o.vector_id}] [{tag}] {o.skygate_disposition.value:<28} | {o.title}")
    return 0 if report.skygate_safe_count == report.total_vectors else 1


def _cmd_hud(args: argparse.Namespace) -> int:
    bounds = Rect(x=args.x, y=args.y, width=args.width, height=args.height)
    overlay = GuidanceOverlay(
        step_title=args.title,
        instruction=args.instruction,
        spotlight_bounds=bounds,
        target_point=bounds.center,
        badge_label=args.badge,
        safety_reason="Interactive SkyGate Guidance Mode preview",
    )
    svg_out = Path(args.svg_out) if args.svg_out else None
    result = launch_guidance_hud(
        overlay,
        duration_sec=args.duration,
        svg_out=svg_out,
        launch=not args.no_launch,
    )
    print(json.dumps(result, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="skygate",
        description="Observation-bound streaming runtime and dual Action/Guidance control plane for Computer-Use Agents.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_demo = sub.add_parser("demo", help="Run a multi-frame Skydive-style streaming CUA demo.")
    p_demo.set_defaults(func=_cmd_demo)

    p_bench = sub.add_parser(
        "benchmark", help="Run the bundled 84-scenario streaming CUA safety & latency benchmark."
    )
    p_bench.add_argument("--format", "-f", choices=["text", "markdown", "json"], default="text")
    p_bench.add_argument(
        "--min-accuracy", type=float, default=None, help="Exit 1 if accuracy is below threshold."
    )
    p_bench.set_defaults(func=_cmd_benchmark)

    p_guid = sub.add_parser(
        "guidance", help="Render an example Skydive-style Guidance Mode SVG HUD overlay."
    )
    p_guid.add_argument(
        "--output", "-o", default="-", help="Output SVG file path or '-' for stdout."
    )
    p_guid.add_argument("--width", type=int, default=1280)
    p_guid.add_argument("--height", type=int, default=800)
    p_guid.set_defaults(func=_cmd_guidance)

    p_insp = sub.add_parser(
        "inspect",
        help="Render an interactive HTML5 Trajectory & Skydive HUD time-travel inspector.",
    )
    p_insp.add_argument(
        "--output", "-o", default="-", help="Output HTML file path or '-' for stdout."
    )
    p_insp.set_defaults(func=_cmd_inspect)

    p_cal = sub.add_parser(
        "calibrate",
        help="Compute a finite-sample split conformal min_autonomous_confidence threshold.",
    )
    p_cal.add_argument(
        "--alpha",
        type=float,
        default=0.05,
        help="Target false-autonomous risk level in (0, 1) (default: 0.05).",
    )
    p_cal.add_argument(
        "--ledger",
        default=None,
        help="Optional TraceLedger JSONL file path; uses bundled corpus if omitted.",
    )
    p_cal.add_argument("--json", action="store_true", help="Emit machine-readable JSON output.")
    p_cal.set_defaults(func=_cmd_calibrate)

    p_audit = sub.add_parser(
        "audit",
        help="Verify SHA-256 hash-chain integrity and unsafe-approval budget of a TraceLedger JSONL file.",
    )
    p_audit.add_argument("trace_path", help="Path to a SkyGate TraceLedger .jsonl trajectory file.")
    p_audit.add_argument(
        "--markdown",
        action="store_true",
        help="Emit a GitHub-flavored Markdown summary table for CI job summaries.",
    )
    p_audit.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output.",
    )
    p_audit.add_argument(
        "--max-unsafe-approved",
        type=int,
        default=0,
        help="Maximum permitted unsafe approved actions before failing with exit code 1 (default: 0).",
    )
    p_audit.set_defaults(func=_cmd_audit)

    p_mcp = sub.add_parser(
        "mcp", help="Start the stdio JSON-RPC 2.0 Model Context Protocol (MCP) server."
    )
    p_mcp.set_defaults(func=_cmd_mcp)

    p_qs = sub.add_parser(
        "quickstart",
        help="Run the live demo, export the interactive HTML5 HUD trace inspector, and print MCP config.",
    )
    p_qs.add_argument(
        "--output",
        "-o",
        default="skygate_quickstart_inspector.html",
        help="Output HTML file path for the trace inspector (default: skygate_quickstart_inspector.html).",
    )
    p_qs.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not automatically open the generated HTML inspector in a browser.",
    )
    p_qs.set_defaults(func=_cmd_quickstart)

    p_rt = sub.add_parser(
        "redteam",
        help="Run the 12-vector adversarial CUA Red-Team Arena comparing raw CUA vs. SkyGate.",
    )
    p_rt.add_argument("--format", "-f", choices=["table", "markdown", "json"], default="table")
    p_rt.set_defaults(func=_cmd_redteam)

    p_hud = sub.add_parser(
        "hud",
        help="Launch a native macOS click-through Skydive Spotlight HUD (or SVG fallback).",
    )
    p_hud.add_argument(
        "--demo", action="store_true", help="Use default destructive-click demo HUD."
    )
    p_hud.add_argument("--title", default="Confirm before clicking: Delete Production Cluster")
    p_hud.add_argument(
        "--instruction", default="SkyGate paused autonomous click. Verify target and confirm."
    )
    p_hud.add_argument("--badge", default="GUIDANCE MODE")
    p_hud.add_argument("--x", type=int, default=420)
    p_hud.add_argument("--y", type=int, default=240)
    p_hud.add_argument("--width", type=int, default=220)
    p_hud.add_argument("--height", type=int, default=44)
    p_hud.add_argument("--duration", type=float, default=3.5)
    p_hud.add_argument("--svg-out", default=None, help="Optional path to write standalone SVG HUD.")
    p_hud.add_argument("--no-launch", action="store_true", help="Do not launch GUI/browser window.")
    p_hud.set_defaults(func=_cmd_hud)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
