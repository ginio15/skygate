"""WebRTC SCTP data-channel framing envelope multiplexing 60fps ROI packets and JSON control frames."""

from __future__ import annotations

import json
import struct
import zlib
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from skygate.models import GateDecision, GuidanceOverlay, HumanSignal
from skygate.roi_sideband import (
    RoiSidebandBuffer,
    RoiSidebandFrame,
    SidebandDecodeError,
    decode_roi_frame,
    encode_roi_frame,
)

DATACHANNEL_MAGIC = b"SKDC"
DATACHANNEL_VERSION = 1

# Big-endian fixed header (32 bytes):
# magic(4s) version(B) kind_code(B) flags(H) seq(Q) sent_at_ms(Q) payload_len(I) crc32(I)
_DC_HEADER_PREFIX = struct.Struct(">4sBBHQQI")
_DC_CRC_STRUCT = struct.Struct(">I")
DATACHANNEL_HEADER_SIZE = _DC_HEADER_PREFIX.size + _DC_CRC_STRUCT.size


class DataChannelDecodeError(ValueError):
    """Raised when a WebRTC SCTP data-channel packet fails magic, version, length, CRC32, or payload checks."""


class DataChannelKind(str, Enum):
    """Multiplexed message kinds carried over the SkyGate WebRTC SCTP data channel."""

    ROI_FRAME = "roi_frame"
    HUD_OVERLAY = "hud_overlay"
    HUMAN_SIGNAL = "human_signal"
    GATE_DECISION = "gate_decision"
    HEARTBEAT_PING = "heartbeat_ping"
    HEARTBEAT_PONG = "heartbeat_pong"


_KIND_TO_CODE: dict[DataChannelKind, int] = {
    DataChannelKind.ROI_FRAME: 1,
    DataChannelKind.HUD_OVERLAY: 2,
    DataChannelKind.HUMAN_SIGNAL: 3,
    DataChannelKind.GATE_DECISION: 4,
    DataChannelKind.HEARTBEAT_PING: 5,
    DataChannelKind.HEARTBEAT_PONG: 6,
}

_CODE_TO_KIND: dict[int, DataChannelKind] = {v: k for k, v in _KIND_TO_CODE.items()}


class DataChannelEnvelope(BaseModel):
    """Decoded WebRTC SCTP data-channel envelope with CRC32-verified binary or JSON payload."""

    model_config = ConfigDict(frozen=True)

    version: int = Field(default=DATACHANNEL_VERSION, ge=1)
    kind: DataChannelKind
    seq: int = Field(..., ge=0)
    sent_at_ms: int = Field(..., ge=0)
    flags: int = Field(default=0, ge=0, le=0xFFFF)
    payload_len: int = Field(..., ge=0)
    crc32: int = Field(..., ge=0, le=0xFFFFFFFF)
    roi_frame: RoiSidebandFrame | None = None
    json_payload: dict[str, Any] | None = None
    raw_payload: bytes = b""


def encode_datachannel_message(
    kind: DataChannelKind,
    payload: bytes
    | RoiSidebandFrame
    | GuidanceOverlay
    | HumanSignal
    | GateDecision
    | dict[str, Any],
    *,
    seq: int,
    sent_at_ms: int,
    flags: int = 0,
) -> bytes:
    """Serialize a binary SKYG ROI packet or JSON control message into a CRC32-protected SKDC frame."""
    if seq < 0 or sent_at_ms < 0:
        raise ValueError("seq and sent_at_ms must be non-negative.")
    if not (0 <= flags <= 0xFFFF):
        raise ValueError("flags must fit in uint16 (0..65535).")

    if kind == DataChannelKind.ROI_FRAME:
        if isinstance(payload, RoiSidebandFrame):
            raw_payload = encode_roi_frame(
                frame_seq=payload.frame_seq,
                captured_at_ms=payload.captured_at_ms,
                roi_x=payload.roi_x,
                roi_y=payload.roi_y,
                roi_w=payload.roi_w,
                roi_h=payload.roi_h,
                patch_w=payload.patch_w,
                patch_h=payload.patch_h,
                payload=payload.payload,
                pixel_format=payload.pixel_format,
                flags=payload.flags,
                dhash_hex=payload.dhash_hex,
            )
        elif isinstance(payload, bytes):
            # Validate inner SKYG packet before framing
            decode_roi_frame(payload)
            raw_payload = payload
        else:
            raise TypeError("ROI_FRAME payload must be bytes or RoiSidebandFrame.")
    else:
        if isinstance(payload, BaseModel):
            raw_payload = json.dumps(
                payload.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
        elif isinstance(payload, dict):
            raw_payload = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        elif isinstance(payload, bytes):
            raw_payload = payload
        else:
            raise TypeError(f"Unsupported payload type {type(payload).__name__} for {kind.value}.")

    kind_code = _KIND_TO_CODE[kind]
    header_prefix = _DC_HEADER_PREFIX.pack(
        DATACHANNEL_MAGIC,
        DATACHANNEL_VERSION,
        kind_code,
        flags,
        seq,
        sent_at_ms,
        len(raw_payload),
    )
    crc = zlib.crc32(raw_payload, zlib.crc32(header_prefix)) & 0xFFFFFFFF
    return header_prefix + _DC_CRC_STRUCT.pack(crc) + raw_payload


def decode_datachannel_message(raw: bytes) -> DataChannelEnvelope:
    """Decode and strictly validate a CRC32-protected SKDC WebRTC SCTP data-channel packet."""
    if len(raw) < DATACHANNEL_HEADER_SIZE:
        raise DataChannelDecodeError(
            f"Packet truncated: received {len(raw)} bytes, minimum header size is {DATACHANNEL_HEADER_SIZE}."
        )

    header_prefix = raw[: _DC_HEADER_PREFIX.size]
    (
        magic,
        version,
        kind_code,
        flags,
        seq,
        sent_at_ms,
        payload_len,
    ) = _DC_HEADER_PREFIX.unpack(header_prefix)

    if magic != DATACHANNEL_MAGIC:
        raise DataChannelDecodeError(
            f"Invalid datachannel magic: {magic!r} (expected {DATACHANNEL_MAGIC!r})."
        )
    if version != DATACHANNEL_VERSION:
        raise DataChannelDecodeError(
            f"Unsupported datachannel version: {version} (expected {DATACHANNEL_VERSION})."
        )
    kind = _CODE_TO_KIND.get(kind_code)
    if kind is None:
        raise DataChannelDecodeError(f"Unknown datachannel kind code: {kind_code}.")

    (expected_crc,) = _DC_CRC_STRUCT.unpack(raw[_DC_HEADER_PREFIX.size : DATACHANNEL_HEADER_SIZE])
    payload = raw[DATACHANNEL_HEADER_SIZE:]

    if len(payload) != payload_len:
        raise DataChannelDecodeError(
            f"Payload length mismatch: header declares {payload_len} bytes, found {len(payload)}."
        )

    actual_crc = zlib.crc32(payload, zlib.crc32(header_prefix)) & 0xFFFFFFFF
    if actual_crc != expected_crc:
        raise DataChannelDecodeError(
            f"CRC32 integrity check failed: header=0x{expected_crc:08x}, actual=0x{actual_crc:08x}."
        )

    roi_frame: RoiSidebandFrame | None = None
    json_payload: dict[str, Any] | None = None
    if kind == DataChannelKind.ROI_FRAME:
        try:
            roi_frame = decode_roi_frame(payload)
        except SidebandDecodeError as exc:
            raise DataChannelDecodeError(f"Inner SKYG ROI frame invalid: {exc}") from exc
    else:
        try:
            parsed = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise DataChannelDecodeError(f"Invalid JSON control payload: {exc}") from exc
        if not isinstance(parsed, dict):
            raise DataChannelDecodeError("JSON control payload must be a JSON object.")
        json_payload = parsed

    return DataChannelEnvelope(
        version=version,
        kind=kind,
        seq=seq,
        sent_at_ms=sent_at_ms,
        flags=flags,
        payload_len=payload_len,
        crc32=expected_crc,
        roi_frame=roi_frame,
        json_payload=json_payload,
        raw_payload=payload,
    )


class WebRTCSidebandSession:
    """Stateful WebRTC SCTP data-channel multiplexer with ROI ring buffer and RTT/jitter telemetry."""

    def __init__(self, session_id: str = "webrtc-sideband-1", *, roi_capacity: int = 120) -> None:
        if not session_id:
            raise ValueError("session_id must be non-empty.")
        self.session_id = session_id
        self.roi_buffer = RoiSidebandBuffer(capacity=roi_capacity)
        self._tx_seq = 0
        self._last_rx_seq: int | None = None
        self._last_transit_ms: float | None = None
        self.rx_count: int = 0
        self.tx_count: int = 0
        self.out_of_order_count: int = 0
        self.jitter_ms: float = 0.0
        self._rtt_samples_ms: list[float] = []
        self.counts_by_kind: dict[str, int] = {k.value: 0 for k in DataChannelKind}
        self.latest_hud_overlay: GuidanceOverlay | None = None
        self.latest_human_signal: HumanSignal | None = None
        self.latest_gate_decision: GateDecision | None = None

    def _next_tx_seq(self) -> int:
        seq = self._tx_seq
        self._tx_seq += 1
        self.tx_count += 1
        return seq

    def pack_roi_frame(
        self,
        roi_packet: bytes | RoiSidebandFrame,
        *,
        sent_at_ms: int,
        flags: int = 0,
    ) -> bytes:
        """Frame a 60fps binary SKYG ROI packet for WebRTC SCTP transport."""
        return encode_datachannel_message(
            DataChannelKind.ROI_FRAME,
            roi_packet,
            seq=self._next_tx_seq(),
            sent_at_ms=sent_at_ms,
            flags=flags,
        )

    def pack_hud_overlay(
        self,
        overlay: GuidanceOverlay,
        *,
        sent_at_ms: int,
        flags: int = 0,
    ) -> bytes:
        """Frame a Skydive GuidanceOverlay HUD JSON message."""
        return encode_datachannel_message(
            DataChannelKind.HUD_OVERLAY,
            overlay,
            seq=self._next_tx_seq(),
            sent_at_ms=sent_at_ms,
            flags=flags,
        )

    def pack_human_signal(
        self,
        signal: HumanSignal,
        *,
        sent_at_ms: int,
        flags: int = 0,
    ) -> bytes:
        """Frame a real-time HumanSignal preemption telemetry message."""
        return encode_datachannel_message(
            DataChannelKind.HUMAN_SIGNAL,
            signal,
            seq=self._next_tx_seq(),
            sent_at_ms=sent_at_ms,
            flags=flags,
        )

    def pack_gate_decision(
        self,
        decision: GateDecision,
        *,
        sent_at_ms: int,
        flags: int = 0,
    ) -> bytes:
        """Frame a SkyGateController GateDecision message."""
        return encode_datachannel_message(
            DataChannelKind.GATE_DECISION,
            decision,
            seq=self._next_tx_seq(),
            sent_at_ms=sent_at_ms,
            flags=flags,
        )

    def pack_heartbeat_ping(self, *, sent_at_ms: int, ping_id: str = "ping") -> bytes:
        """Frame a heartbeat ping for RTT measurement."""
        return encode_datachannel_message(
            DataChannelKind.HEARTBEAT_PING,
            {"ping_id": ping_id, "origin_sent_at_ms": sent_at_ms},
            seq=self._next_tx_seq(),
            sent_at_ms=sent_at_ms,
        )

    def pack_heartbeat_pong(
        self,
        *,
        origin_sent_at_ms: int,
        sent_at_ms: int,
        ping_id: str = "ping",
    ) -> bytes:
        """Frame a heartbeat pong echoing the peer's origin_sent_at_ms."""
        return encode_datachannel_message(
            DataChannelKind.HEARTBEAT_PONG,
            {"ping_id": ping_id, "origin_sent_at_ms": origin_sent_at_ms},
            seq=self._next_tx_seq(),
            sent_at_ms=sent_at_ms,
        )

    def record_rtt(self, rtt_ms: float) -> None:
        """Record a measured round-trip time sample in milliseconds."""
        if rtt_ms < 0.0:
            raise ValueError("rtt_ms must be non-negative.")
        self._rtt_samples_ms.append(float(rtt_ms))

    @property
    def last_rtt_ms(self) -> float | None:
        return self._rtt_samples_ms[-1] if self._rtt_samples_ms else None

    @property
    def avg_rtt_ms(self) -> float | None:
        if not self._rtt_samples_ms:
            return None
        return round(sum(self._rtt_samples_ms) / len(self._rtt_samples_ms), 3)

    def receive(self, raw: bytes, *, received_at_ms: int) -> DataChannelEnvelope:
        """Decode an incoming SCTP packet, update jitter/RTT metrics, and route to state buffers."""
        env = decode_datachannel_message(raw)
        self.rx_count += 1
        self.counts_by_kind[env.kind.value] = self.counts_by_kind.get(env.kind.value, 0) + 1

        if self._last_rx_seq is not None and env.seq <= self._last_rx_seq:
            self.out_of_order_count += 1
        else:
            self._last_rx_seq = env.seq

        # RFC 3550 inter-arrival jitter estimator: J = J + (|D| - J) / 16
        transit = float(received_at_ms - env.sent_at_ms)
        if self._last_transit_ms is not None:
            d = abs(transit - self._last_transit_ms)
            self.jitter_ms = round(self.jitter_ms + (d - self.jitter_ms) / 16.0, 4)
        self._last_transit_ms = transit

        if env.kind == DataChannelKind.ROI_FRAME and env.roi_frame is not None:
            self.roi_buffer.push(env.roi_frame)
        elif env.kind == DataChannelKind.HUD_OVERLAY and env.json_payload is not None:
            self.latest_hud_overlay = GuidanceOverlay.model_validate(env.json_payload)
        elif env.kind == DataChannelKind.HUMAN_SIGNAL and env.json_payload is not None:
            self.latest_human_signal = HumanSignal.model_validate(env.json_payload)
        elif env.kind == DataChannelKind.GATE_DECISION and env.json_payload is not None:
            self.latest_gate_decision = GateDecision.model_validate(env.json_payload)
        elif env.kind == DataChannelKind.HEARTBEAT_PONG and env.json_payload is not None:
            origin_ms = env.json_payload.get("origin_sent_at_ms")
            if isinstance(origin_ms, (int, float)):
                rtt = max(0.0, float(received_at_ms) - float(origin_ms))
                self.record_rtt(rtt)

        return env

    def verify_roi_baseline(
        self,
        baseline_dhash_hex: str,
        *,
        reference_now_ms: int,
        max_age_ms: int = 450,
        max_hamming_bits: int = 28,
    ) -> tuple[bool, str]:
        """Verify latest multiplexed ROI frame freshness and 128-bit dHash stability."""
        return self.roi_buffer.verify_against_baseline(
            baseline_dhash_hex,
            reference_now_ms=reference_now_ms,
            max_age_ms=max_age_ms,
            max_hamming_bits=max_hamming_bits,
        )

    def stats(self) -> dict[str, Any]:
        """Return structured session telemetry for diagnostics and HUD status bars."""
        return {
            "session_id": self.session_id,
            "rx_count": self.rx_count,
            "tx_count": self.tx_count,
            "roi_buffered": len(self.roi_buffer),
            "out_of_order_count": self.out_of_order_count,
            "jitter_ms": self.jitter_ms,
            "last_rtt_ms": self.last_rtt_ms,
            "avg_rtt_ms": self.avg_rtt_ms,
            "counts_by_kind": dict(self.counts_by_kind),
        }
