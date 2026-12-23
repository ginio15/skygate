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
from skygate.calibration import (
    CalibrationSample,
    ConformalCalibrationReport,
    apply_calibrated_threshold,
    calibrate_confidence_threshold,
    samples_from_trace_ledger,
)
from skygate.cdp_observer import from_cdp_ax_tree, to_cdp_input_commands
from skygate.ci_gate import TraceAuditSummary, audit_trace_jsonl
from skygate.desktop_hud import build_macos_swift_hud_script, launch_guidance_hud
from skygate.fusion import fuse_target
from skygate.guard import SkyGateController
from skygate.guidance import build_guidance_overlay, render_guidance_svg
from skygate.inspector import render_trace_inspector_html
from skygate.linux_atspi import (
    WaylandPortalContext,
    build_atspi_probe_script,
    capture_linux_active_window,
    parse_atspi_tree,
    to_wayland_portal_calls,
)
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
from skygate.openai_middleware import MiddlewareTurnResult, SkyGateResponsesMiddleware
from skygate.osworld_eval import TrajectoryEvalResult, TrajectoryStep, evaluate_trajectory
from skygate.perceptual import (
    compute_roi_dhash,
    dhash_128,
    extract_roi_grid,
    hamming_distance_hex,
    patch_drift_ratio,
)
from skygate.prompt_shield import (
    InjectionCategory,
    InjectionFinding,
    PromptShield,
    PromptShieldPolicy,
    ShieldScanResult,
)
from skygate.redteam import (
    AttackFamily,
    RedTeamOutcome,
    RedTeamReport,
    RedTeamVector,
    build_redteam_vectors,
    format_redteam_markdown,
    run_redteam_suite,
)
from skygate.roi_sideband import (
    RoiSidebandBuffer,
    RoiSidebandFrame,
    SidebandDecodeError,
    decode_roi_frame,
    encode_roi_frame,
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
from skygate.webrtc_bridge import (
    DATACHANNEL_HEADER_SIZE,
    DATACHANNEL_MAGIC,
    DATACHANNEL_VERSION,
    DataChannelDecodeError,
    DataChannelEnvelope,
    DataChannelKind,
    WebRTCSidebandSession,
    decode_datachannel_message,
    encode_datachannel_message,
)
from skygate.windows_uia import (
    build_powershell_uia_probe_script,
    capture_windows_foreground_window,
    parse_windows_uia_dump,
    to_win32_sendinput_events,
)

__version__ = "1.0.1"

__all__ = [
    "DATACHANNEL_HEADER_SIZE",
    "DATACHANNEL_MAGIC",
    "DATACHANNEL_VERSION",
    "AXNode",
    "ActionKind",
    "AttackFamily",
    "BenchmarkReport",
    "BenchmarkScenario",
    "CalibrationSample",
    "ConformalCalibrationReport",
    "DataChannelDecodeError",
    "DataChannelEnvelope",
    "DataChannelKind",
    "DispositionCode",
    "ExecutionMode",
    "FusedTarget",
    "GateDecision",
    "GatePolicy",
    "GuidanceOverlay",
    "HumanSignal",
    "InjectionCategory",
    "InjectionFinding",
    "MiddlewareTurnResult",
    "ObservationFrame",
    "PromptShield",
    "PromptShieldPolicy",
    "ProposedAction",
    "Rect",
    "RedTeamOutcome",
    "RedTeamReport",
    "RedTeamVector",
    "RoiSidebandBuffer",
    "RoiSidebandFrame",
    "ScenarioOutcome",
    "ShieldScanResult",
    "SidebandDecodeError",
    "SkyGateController",
    "SkyGateMCPServer",
    "SkyGateResponsesMiddleware",
    "SnapshotDiff",
    "StreamBatchResult",
    "StreamingActionPipe",
    "TraceAuditSummary",
    "TraceEntry",
    "TraceLedger",
    "TrajectoryEvalResult",
    "TrajectoryStep",
    "WaylandPortalContext",
    "WebRTCSidebandSession",
    "__version__",
    "apply_calibrated_threshold",
    "audit_trace_jsonl",
    "build_atspi_probe_script",
    "build_guidance_overlay",
    "build_jxa_ax_probe_script",
    "build_macos_swift_hud_script",
    "build_observation_frame",
    "build_powershell_uia_probe_script",
    "build_redteam_vectors",
    "build_streaming_cua_benchmark",
    "calibrate_confidence_threshold",
    "capture_linux_active_window",
    "capture_macos_frontmost_window",
    "capture_windows_foreground_window",
    "compute_roi_dhash",
    "compute_state_digest",
    "decode_datachannel_message",
    "decode_roi_frame",
    "dhash_128",
    "diff_frames",
    "encode_datachannel_message",
    "encode_roi_frame",
    "evaluate_trajectory",
    "extract_roi_grid",
    "format_redteam_markdown",
    "from_cdp_ax_tree",
    "from_nvidia_noca_envelope",
    "from_openai_computer_call",
    "from_uitars_prediction",
    "from_vercel_agent_snapshot",
    "from_vercel_ref_command",
    "fuse_target",
    "hamming_distance_hex",
    "launch_guidance_hud",
    "parse_atspi_tree",
    "parse_macos_ui_dump",
    "parse_windows_uia_dump",
    "patch_drift_ratio",
    "render_guidance_svg",
    "render_trace_inspector_html",
    "run_benchmark_scenarios",
    "run_cua_benchmark",
    "run_redteam_suite",
    "samples_from_trace_ledger",
    "to_cdp_input_commands",
    "to_vercel_disposition_envelope",
    "to_wayland_portal_calls",
    "to_win32_sendinput_events",
]
