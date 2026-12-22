"""SkyGate: Observation-bound streaming runtime & dual Action/Guidance control plane for Computer-Use Agents."""

from skygate.adapters import (
    from_nvidia_noca_envelope,
    from_openai_computer_call,
    from_uitars_prediction,
    from_vercel_agent_snapshot,
    from_vercel_ref_command,
)
from skygate.bench_data import build_streaming_cua_benchmark, run_cua_benchmark
from skygate.fusion import fuse_target
from skygate.guard import SkyGateController
from skygate.guidance import build_guidance_overlay, render_guidance_svg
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

__version__ = "0.1.0"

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
    "__version__",
    "build_guidance_overlay",
    "build_observation_frame",
    "build_streaming_cua_benchmark",
    "compute_state_digest",
    "diff_frames",
    "from_nvidia_noca_envelope",
    "from_openai_computer_call",
    "from_uitars_prediction",
    "from_vercel_agent_snapshot",
    "from_vercel_ref_command",
    "fuse_target",
    "render_guidance_svg",
    "run_benchmark_scenarios",
    "run_cua_benchmark",
]
