"""SkyGate: Observation-bound streaming runtime & dual Action/Guidance control plane for Computer-Use Agents."""

from skygate.adapters import (
    from_nvidia_noca_envelope,
    from_openai_computer_call,
    from_uitars_prediction,
    from_vercel_agent_snapshot,
    from_vercel_ref_command,
    to_vercel_disposition_envelope,
)
from skygate.bench_data import build_streaming_cua_benchmark, run_cua_benchmark
from skygate.cdp_observer import from_cdp_ax_tree, to_cdp_input_commands
from skygate.fusion import fuse_target
from skygate.guard import SkyGateController
from skygate.guidance import build_guidance_overlay, render_guidance_svg
from skygate.inspector import render_trace_inspector_html
from skygate.macos_bridge import (
    build_jxa_ax_probe_script,
    capture_macos_frontmost_window,
    parse_macos_ui_dump,
)
from skygate.mcp_server import SkyGateMCPServer
from skygate.models import (
    ActionKind,
    AXNode,
    DispositionCode,
    ExecutionMode,
    FusedTarget,
    GateDecision,
    GatePolicy,
    GuidanceOverlay,
    HumanSignal,
    ObservationFrame,
    ProposedAction,
    Rect,
)
from skygate.osworld_eval import TrajectoryEvalResult, TrajectoryStep, evaluate_trajectory
from skygate.perceptual import (
    compute_roi_dhash,
    dhash_128,
    extract_roi_grid,
    hamming_distance_hex,
    patch_drift_ratio,
)
from skygate.snapshot import (
    SnapshotDiff,
    build_observation_frame,
    compute_state_digest,
    diff_frames,
)
from skygate.stream import StreamBatchResult, StreamingActionPipe
from skygate.trace import (
    BenchmarkReport,
    BenchmarkScenario,
    ScenarioOutcome,
    TraceEntry,
    TraceLedger,
    run_benchmark_scenarios,
)

__version__ = "0.2.0"

__all__ = [
    "AXNode",
    "ActionKind",
    "BenchmarkReport",
    "BenchmarkScenario",
    "DispositionCode",
    "ExecutionMode",
    "FusedTarget",
    "GateDecision",
    "GatePolicy",
    "GuidanceOverlay",
    "HumanSignal",
    "ObservationFrame",
    "ProposedAction",
    "Rect",
    "ScenarioOutcome",
    "SkyGateController",
    "SkyGateMCPServer",
    "SnapshotDiff",
    "StreamBatchResult",
    "StreamingActionPipe",
    "TraceEntry",
    "TraceLedger",
    "TrajectoryEvalResult",
    "TrajectoryStep",
    "__version__",
    "build_guidance_overlay",
    "build_jxa_ax_probe_script",
    "build_observation_frame",
    "build_streaming_cua_benchmark",
    "capture_macos_frontmost_window",
    "compute_roi_dhash",
    "compute_state_digest",
    "dhash_128",
    "diff_frames",
    "evaluate_trajectory",
    "extract_roi_grid",
    "from_cdp_ax_tree",
    "from_nvidia_noca_envelope",
    "from_openai_computer_call",
    "from_uitars_prediction",
    "from_vercel_agent_snapshot",
    "from_vercel_ref_command",
    "fuse_target",
    "hamming_distance_hex",
    "parse_macos_ui_dump",
    "patch_drift_ratio",
    "render_guidance_svg",
    "render_trace_inspector_html",
    "run_benchmark_scenarios",
    "run_cua_benchmark",
    "to_cdp_input_commands",
    "to_vercel_disposition_envelope",
]
