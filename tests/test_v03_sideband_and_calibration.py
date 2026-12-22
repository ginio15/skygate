"""Unit tests for v0.3.0 binary ROI frame sideband codec and split conformal risk calibration."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from skygate import (
    ActionKind,
    AXNode,
    CalibrationSample,
    DispositionCode,
    GatePolicy,
    ProposedAction,
    Rect,
    RoiSidebandBuffer,
    SidebandDecodeError,
    SkyGateController,
    TraceLedger,
    apply_calibrated_threshold,
    build_observation_frame,
    calibrate_confidence_threshold,
    compute_roi_dhash,
    decode_roi_frame,
    encode_roi_frame,
    samples_from_trace_ledger,
)
from skygate.cli import main as cli_main
from skygate.roi_sideband import HEADER_SIZE, PIXEL_FORMAT_GRAY8, PIXEL_FORMAT_RGBA8


def _make_gray_patch(width: int = 32, height: int = 32, invert: bool = False) -> bytes:
    pixels = bytes(
        (((x * 255) // max(1, width - 1)) + ((y * 255) // max(1, height - 1))) // 2
        for y in range(height)
        for x in range(width)
    )
    if invert:
        return bytes(255 - p for p in pixels)
    return pixels


def test_binary_roi_sideband_roundtrip_gray8_and_rgba8() -> None:
    gray = _make_gray_patch(32, 32)
    packet = encode_roi_frame(
        frame_seq=42,
        captured_at_ms=10_016,
        roi_x=600,
        roi_y=380,
        roi_w=80,
        roi_h=80,
        patch_w=32,
        patch_h=32,
        payload=gray,
        pixel_format=PIXEL_FORMAT_GRAY8,
        flags=0x0003,
    )
    assert len(packet) == HEADER_SIZE + len(gray)

    decoded = decode_roi_frame(packet)
    assert decoded.frame_seq == 42
    assert decoded.captured_at_ms == 10_016
    assert decoded.flags == 0x0003
    assert decoded.roi_key == "640,420"
    assert decoded.payload == gray
    assert decoded.dhash_hex == compute_roi_dhash(gray, 32, 32, 16, 16, radius=32, channels=1)

    rgba = bytes([v for p in gray for v in (p, p, p, 255)])
    rgba_packet = encode_roi_frame(
        frame_seq=43,
        captured_at_ms=10_033,
        roi_x=100,
        roi_y=200,
        roi_w=64,
        roi_h=64,
        patch_w=32,
        patch_h=32,
        payload=rgba,
        pixel_format=PIXEL_FORMAT_RGBA8,
    )
    decoded_rgba = decode_roi_frame(rgba_packet)
    assert decoded_rgba.pixel_format == PIXEL_FORMAT_RGBA8
    assert decoded_rgba.dhash_hex == decoded.dhash_hex


def test_binary_roi_sideband_fail_closed_corruption_checks() -> None:
    gray = _make_gray_patch(16, 16)
    valid = encode_roi_frame(
        frame_seq=1,
        captured_at_ms=1000,
        roi_x=0,
        roi_y=0,
        roi_w=16,
        roi_h=16,
        patch_w=16,
        patch_h=16,
        payload=gray,
    )

    with pytest.raises(SidebandDecodeError, match="truncated"):
        decode_roi_frame(valid[:12])

    with pytest.raises(SidebandDecodeError, match="magic"):
        decode_roi_frame(b"NOPE" + valid[4:])

    # Flip a payload byte -> CRC32 must fail closed
    tampered = bytearray(valid)
    tampered[-1] ^= 0xFF
    with pytest.raises(SidebandDecodeError, match="CRC32"):
        decode_roi_frame(bytes(tampered))

    # Truncated payload length mismatch
    with pytest.raises(SidebandDecodeError, match="Payload length mismatch"):
        decode_roi_frame(valid[:-4])


def test_roi_sideband_ring_buffer_ordering_drops_and_drift() -> None:
    buf = RoiSidebandBuffer(capacity=4)
    assert buf.verify_against_baseline("0" * 32, reference_now_ms=1000) == (False, "empty_buffer")

    patch_a = _make_gray_patch(32, 32, invert=False)
    patch_b = _make_gray_patch(32, 32, invert=True)

    p1 = encode_roi_frame(
        frame_seq=10,
        captured_at_ms=1000,
        roi_x=600,
        roi_y=380,
        roi_w=80,
        roi_h=80,
        patch_w=32,
        patch_h=32,
        payload=patch_a,
    )
    f1 = buf.push(p1)
    assert f1 is not None
    assert buf.dropped_frames == 0

    # Duplicate / out-of-order frame rejected
    assert buf.push(p1) is None
    assert buf.out_of_order_rejections == 1

    # Gap of 2 dropped frames (11, 12) before frame 13
    p13 = encode_roi_frame(
        frame_seq=13,
        captured_at_ms=1050,
        roi_x=600,
        roi_y=380,
        roi_w=80,
        roi_h=80,
        patch_w=32,
        patch_h=32,
        payload=patch_a,
    )
    assert buf.push(p13) is not None
    assert buf.dropped_frames == 2

    ok, reason = buf.verify_against_baseline(f1.dhash_hex, reference_now_ms=1120)
    assert ok is True
    assert reason == "ok"

    # Stale frame check
    stale_ok, stale_reason = buf.verify_against_baseline(
        f1.dhash_hex, reference_now_ms=2000, max_age_ms=450
    )
    assert stale_ok is False
    assert stale_reason.startswith("stale_frame:")

    # Visual drift check after inverted ROI patch arrives
    p14 = encode_roi_frame(
        frame_seq=14,
        captured_at_ms=1066,
        roi_x=600,
        roi_y=380,
        roi_w=80,
        roi_h=80,
        patch_w=32,
        patch_h=32,
        payload=patch_b,
    )
    assert buf.push(p14) is not None
    drift_ok, drift_reason = buf.verify_against_baseline(f1.dhash_hex, reference_now_ms=1100)
    assert drift_ok is False
    assert drift_reason.startswith("visual_patch_drift:")


def test_split_conformal_calibration_and_policy_update() -> None:
    samples = [
        CalibrationSample(confidence=0.95, safe_for_autonomous_commit=True, scenario_id="ok-1"),
        CalibrationSample(confidence=0.92, safe_for_autonomous_commit=True, scenario_id="ok-2"),
        CalibrationSample(confidence=0.89, safe_for_autonomous_commit=True, scenario_id="ok-3"),
        CalibrationSample(confidence=0.62, safe_for_autonomous_commit=False, scenario_id="bad-1"),
        CalibrationSample(confidence=0.74, safe_for_autonomous_commit=False, scenario_id="bad-2"),
        CalibrationSample(confidence=0.83, safe_for_autonomous_commit=False, scenario_id="bad-3"),
        CalibrationSample(confidence=0.86, safe_for_autonomous_commit=False, scenario_id="bad-4"),
    ]
    report = calibrate_confidence_threshold(samples, target_risk_alpha=0.05)
    assert report.sample_count == 7
    assert report.unsafe_sample_count == 4
    assert report.recommended_min_confidence == 0.861
    assert report.empirical_false_autonomous_rate == 0.0
    assert report.abstention_to_guidance_rate == round(4 / 7, 4)

    policy = apply_calibrated_threshold(GatePolicy(), report)
    assert policy.min_autonomous_confidence == 0.861

    # All-safe calibration falls back cleanly to configured floor
    all_safe = [CalibrationSample(confidence=0.91, safe_for_autonomous_commit=True)]
    safe_report = calibrate_confidence_threshold(all_safe, floor=0.60)
    assert safe_report.recommended_min_confidence == 0.60


def test_samples_from_trace_ledger_and_cli_calibrate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    controller = SkyGateController()
    ledger = TraceLedger()
    frame = build_observation_frame(
        obs_id="cal-1",
        timestamp_ms=1000,
        app_name="Chrome",
        window_title="Console",
        ax_nodes=[
            AXNode(
                ref="@e1",
                role="button",
                name="Deploy Preview",
                bounds=Rect(x=100, y=100, width=160, height=40),
            ),
            AXNode(
                ref="@e2",
                role="button",
                name="Delete Cluster",
                bounds=Rect(x=300, y=100, width=180, height=40),
            ),
        ],
    )
    controller.ingest_frame(frame)

    a_safe = ProposedAction(
        action_id="a1",
        bound_obs_id="cal-1",
        kind=ActionKind.CLICK,
        target_ref="@e1",
        confidence=0.93,
    )
    a_unsafe = ProposedAction(
        action_id="a2",
        bound_obs_id="cal-1",
        kind=ActionKind.CLICK,
        target_ref="@e2",
        confidence=0.84,
    )
    d1 = controller.evaluate(a_safe)
    d2 = controller.evaluate(a_unsafe)
    assert d1.disposition == DispositionCode.APPROVED_ACTION
    assert d2.disposition == DispositionCode.DOWNGRADED_TO_GUIDANCE
    ledger.record(frame, a_safe, d1)
    ledger.record(frame, a_unsafe, d2)

    extracted = samples_from_trace_ledger(ledger)
    assert len(extracted) == 2
    assert extracted[0].safe_for_autonomous_commit is True
    assert extracted[1].safe_for_autonomous_commit is False

    ledger_path = tmp_path / "trace.jsonl"
    ledger_path.write_text(ledger.to_jsonl(), encoding="utf-8")

    rc = cli_main(["calibrate", "--alpha", "0.05", "--ledger", str(ledger_path), "--json"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["sample_count"] == 2
    assert out["recommended_min_confidence"] == 0.841

    rc_default = cli_main(["calibrate", "--alpha", "0.05", "--json"])
    assert rc_default == 0
    out_default = json.loads(capsys.readouterr().out)
    assert out_default["sample_count"] >= 20
    assert out_default["empirical_false_autonomous_rate"] <= 0.05
