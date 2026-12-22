"""Unit tests for v0.6.0 WebRTC SCTP data-channel multiplexing bridge."""

from __future__ import annotations

import pytest

from skygate.guard import SkyGateController
from skygate.models import (
    ActionKind,
    AXNode,
    DispositionCode,
    HumanSignal,
    ProposedAction,
    Rect,
)
from skygate.roi_sideband import encode_roi_frame
from skygate.snapshot import build_observation_frame
from skygate.webrtc_bridge import (
    DATACHANNEL_HEADER_SIZE,
    DataChannelDecodeError,
    DataChannelKind,
    WebRTCSidebandSession,
    decode_datachannel_message,
    encode_datachannel_message,
)


def _gradient_patch(inverted: bool = False) -> bytes:
    base = bytes(((x * 255) // 63 + (y * 255) // 63) // 2 for y in range(64) for x in range(64))
    if inverted:
        return bytes(255 - b for b in base)
    return base


def test_webrtc_datachannel_multiplexing_roundtrip() -> None:
    tx = WebRTCSidebandSession("tx-peer", roi_capacity=32)
    rx = WebRTCSidebandSession("rx-peer", roi_capacity=32)

    # 1. Binary SKYG ROI packet
    roi_pkt = encode_roi_frame(
        frame_seq=1,
        captured_at_ms=5000,
        roi_x=608,
        roi_y=388,
        roi_w=64,
        roi_h=64,
        patch_w=64,
        patch_h=64,
        payload=_gradient_patch(False),
    )
    wire_roi = tx.pack_roi_frame(roi_pkt, sent_at_ms=5002)
    env_roi = rx.receive(wire_roi, received_at_ms=5012)
    assert env_roi.kind == DataChannelKind.ROI_FRAME
    assert env_roi.roi_frame is not None
    assert env_roi.roi_frame.frame_seq == 1
    assert len(rx.roi_buffer) == 1

    # Baseline verification succeeds on identical patch
    ok, reason = rx.verify_roi_baseline(
        env_roi.roi_frame.dhash_hex, reference_now_ms=5050, max_age_ms=450
    )
    assert ok is True
    assert reason == "ok"

    # Drifted ROI packet fails baseline verification
    roi_pkt_drift = encode_roi_frame(
        frame_seq=2,
        captured_at_ms=5060,
        roi_x=608,
        roi_y=388,
        roi_w=64,
        roi_h=64,
        patch_w=64,
        patch_h=64,
        payload=_gradient_patch(True),
    )
    wire_drift = tx.pack_roi_frame(roi_pkt_drift, sent_at_ms=5062)
    rx.receive(wire_drift, received_at_ms=5078)
    ok_drift, reason_drift = rx.verify_roi_baseline(
        env_roi.roi_frame.dhash_hex, reference_now_ms=5090, max_age_ms=450
    )
    assert ok_drift is False
    assert "drift" in reason_drift.lower()

    # 2. GuidanceOverlay HUD JSON frame
    frame = build_observation_frame(
        obs_id="obs-rtc-1",
        timestamp_ms=5100,
        app_name="Chrome",
        window_title="Console",
        ax_nodes=[
            AXNode(
                ref="@e1",
                role="button",
                name="Delete Production",
                bounds=Rect(x=200, y=300, width=180, height=40),
            )
        ],
    )
    ctrl = SkyGateController()
    ctrl.ingest_frame(frame)
    act = ProposedAction(
        action_id="rtc-a1",
        bound_obs_id="obs-rtc-1",
        kind=ActionKind.CLICK,
        target_ref=frame.ax_nodes[0].ref,
    )
    decision = ctrl.evaluate(act)
    assert decision.disposition == DispositionCode.DOWNGRADED_TO_GUIDANCE
    assert decision.guidance_overlay is not None

    wire_hud = tx.pack_hud_overlay(decision.guidance_overlay, sent_at_ms=5105)
    env_hud = rx.receive(wire_hud, received_at_ms=5117)
    assert env_hud.kind == DataChannelKind.HUD_OVERLAY
    assert rx.latest_hud_overlay is not None
    assert rx.latest_hud_overlay.step_title == decision.guidance_overlay.step_title

    # 3. HumanSignal preemption frame
    sig = HumanSignal(cursor_velocity_px_s=310.0, voice_barge_in=True, timestamp_ms=5120)
    wire_sig = tx.pack_human_signal(sig, sent_at_ms=5121)
    env_sig = rx.receive(wire_sig, received_at_ms=5130)
    assert env_sig.kind == DataChannelKind.HUMAN_SIGNAL
    assert rx.latest_human_signal is not None
    assert rx.latest_human_signal.voice_barge_in is True

    # 4. GateDecision frame
    wire_dec = tx.pack_gate_decision(decision, sent_at_ms=5135)
    env_dec = rx.receive(wire_dec, received_at_ms=5145)
    assert env_dec.kind == DataChannelKind.GATE_DECISION
    assert rx.latest_gate_decision is not None
    assert rx.latest_gate_decision.disposition == DispositionCode.DOWNGRADED_TO_GUIDANCE

    # 5. Heartbeat ping/pong RTT measurement
    wire_ping = tx.pack_heartbeat_ping(sent_at_ms=5200, ping_id="hb-1")
    env_ping = rx.receive(wire_ping, received_at_ms=5214)
    assert env_ping.kind == DataChannelKind.HEARTBEAT_PING
    assert env_ping.json_payload is not None
    assert env_ping.json_payload["ping_id"] == "hb-1"

    wire_pong = rx.pack_heartbeat_pong(origin_sent_at_ms=5200, sent_at_ms=5215, ping_id="hb-1")
    tx.receive(wire_pong, received_at_ms=5229)
    assert tx.last_rtt_ms == 29.0
    assert tx.avg_rtt_ms == 29.0

    # Telemetry stats
    stats = rx.stats()
    assert stats["session_id"] == "rx-peer"
    assert stats["rx_count"] == 6
    assert stats["roi_buffered"] == 2
    assert stats["out_of_order_count"] == 0
    assert stats["jitter_ms"] >= 0.0
    assert stats["counts_by_kind"]["roi_frame"] == 2
    assert stats["counts_by_kind"]["hud_overlay"] == 1
    assert stats["counts_by_kind"]["human_signal"] == 1
    assert stats["counts_by_kind"]["gate_decision"] == 1
    assert stats["counts_by_kind"]["heartbeat_ping"] == 1


def test_webrtc_out_of_order_detection_and_manual_rtt() -> None:
    session = WebRTCSidebandSession("ooo-peer")
    p0 = encode_datachannel_message(
        DataChannelKind.HEARTBEAT_PING, {"ping_id": "0"}, seq=0, sent_at_ms=1000
    )
    p2 = encode_datachannel_message(
        DataChannelKind.HEARTBEAT_PING, {"ping_id": "2"}, seq=2, sent_at_ms=1020
    )
    p1 = encode_datachannel_message(
        DataChannelKind.HEARTBEAT_PING, {"ping_id": "1"}, seq=1, sent_at_ms=1010
    )
    session.receive(p0, received_at_ms=1005)
    session.receive(p2, received_at_ms=1028)
    session.receive(p1, received_at_ms=1030)
    assert session.out_of_order_count == 1
    assert session.jitter_ms > 0.0

    session.record_rtt(12.0)
    session.record_rtt(18.0)
    assert session.last_rtt_ms == 18.0
    assert session.avg_rtt_ms == 15.0

    with pytest.raises(ValueError, match="rtt_ms"):
        session.record_rtt(-1.0)


def test_webrtc_datachannel_corruption_and_error_handling() -> None:
    valid = encode_datachannel_message(
        DataChannelKind.HEARTBEAT_PING, {"ping_id": "ok"}, seq=1, sent_at_ms=1000
    )
    assert len(valid) > DATACHANNEL_HEADER_SIZE

    # Truncated header
    with pytest.raises(DataChannelDecodeError, match="truncated"):
        decode_datachannel_message(valid[:10])

    # Bad magic
    bad_magic = b"NOPE" + valid[4:]
    with pytest.raises(DataChannelDecodeError, match="magic"):
        decode_datachannel_message(bad_magic)

    # Unsupported version
    bad_ver = valid[:4] + bytes([99]) + valid[5:]
    with pytest.raises(DataChannelDecodeError, match="version"):
        decode_datachannel_message(bad_ver)

    # Unknown kind code
    bad_kind = valid[:5] + bytes([250]) + valid[6:]
    with pytest.raises(DataChannelDecodeError, match="kind code"):
        decode_datachannel_message(bad_kind)

    # Payload length mismatch
    with pytest.raises(DataChannelDecodeError, match="length mismatch"):
        decode_datachannel_message(valid[:-2])

    # Bit-flip CRC32 tamper
    tampered = bytearray(valid)
    tampered[-1] ^= 0xFF
    with pytest.raises(DataChannelDecodeError, match="CRC32"):
        decode_datachannel_message(bytes(tampered))

    # Validation errors on encode / constructor
    with pytest.raises(ValueError, match="non-negative"):
        encode_datachannel_message(DataChannelKind.HEARTBEAT_PING, {}, seq=-1, sent_at_ms=0)
    with pytest.raises(ValueError, match="uint16"):
        encode_datachannel_message(
            DataChannelKind.HEARTBEAT_PING, {}, seq=0, sent_at_ms=0, flags=70000
        )
    with pytest.raises(TypeError, match="ROI_FRAME"):
        encode_datachannel_message(
            DataChannelKind.ROI_FRAME,
            {"not": "bytes"},
            seq=0,
            sent_at_ms=0,
        )
    with pytest.raises(ValueError, match="session_id"):
        WebRTCSidebandSession("")
