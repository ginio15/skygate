"""Binary 60fps ROI frame sideband codec and bounded ring buffer for ScreenCaptureKit / Xshm streams."""

from __future__ import annotations

import struct
import zlib
from collections import deque

from pydantic import BaseModel, ConfigDict, Field

from skygate.perceptual import compute_roi_dhash, hamming_distance_hex

SIDEBAND_MAGIC = b"SKYG"
SIDEBAND_VERSION = 1
PIXEL_FORMAT_GRAY8 = 1
PIXEL_FORMAT_RGBA8 = 4
VALID_PIXEL_FORMATS = frozenset({PIXEL_FORMAT_GRAY8, PIXEL_FORMAT_RGBA8})

# Big-endian fixed header (60 bytes):
# magic(4s) version(B) pixel_format(B) flags(H) frame_seq(Q) captured_at_ms(Q)
# roi_x(H) roi_y(H) roi_w(H) roi_h(H) patch_w(H) patch_h(H)
# dhash_hi(Q) dhash_lo(Q) payload_len(I) crc32(I)
_HEADER_PREFIX_STRUCT = struct.Struct(">4sBBHQQHHHHHHQQI")
_CRC_STRUCT = struct.Struct(">I")
HEADER_SIZE = _HEADER_PREFIX_STRUCT.size + _CRC_STRUCT.size


class SidebandDecodeError(ValueError):
    """Raised when a binary ROI sideband packet fails magic, version, length, or CRC32 checks."""


class RoiSidebandFrame(BaseModel):
    """Decoded binary ROI sideband packet carrying a 128-bit perceptual dHash and pixel patch."""

    model_config = ConfigDict(frozen=True)

    version: int = Field(default=SIDEBAND_VERSION, ge=1)
    pixel_format: int = Field(..., ge=1)
    flags: int = Field(default=0, ge=0, le=0xFFFF)
    frame_seq: int = Field(..., ge=0)
    captured_at_ms: int = Field(..., ge=0)
    roi_x: int = Field(..., ge=0, le=0xFFFF)
    roi_y: int = Field(..., ge=0, le=0xFFFF)
    roi_w: int = Field(..., ge=1, le=0xFFFF)
    roi_h: int = Field(..., ge=1, le=0xFFFF)
    patch_w: int = Field(..., ge=1, le=0xFFFF)
    patch_h: int = Field(..., ge=1, le=0xFFFF)
    dhash_hex: str = Field(..., min_length=32, max_length=32)
    payload_len: int = Field(..., ge=1)
    crc32: int = Field(..., ge=0, le=0xFFFFFFFF)
    payload: bytes = Field(..., min_length=1)

    @property
    def roi_key(self) -> str:
        """Canonical ROI center coordinate key matching ObservationFrame.roi_patches."""
        cx = self.roi_x + self.roi_w // 2
        cy = self.roi_y + self.roi_h // 2
        return f"{cx},{cy}"


def encode_roi_frame(
    *,
    frame_seq: int,
    captured_at_ms: int,
    roi_x: int,
    roi_y: int,
    roi_w: int,
    roi_h: int,
    patch_w: int,
    patch_h: int,
    payload: bytes,
    pixel_format: int = PIXEL_FORMAT_GRAY8,
    flags: int = 0,
    dhash_hex: str | None = None,
) -> bytes:
    """Serialize a 60fps ROI pixel patch + 128-bit dHash into a CRC32-protected SKYG binary frame."""
    if pixel_format not in VALID_PIXEL_FORMATS:
        raise ValueError(
            f"Unsupported pixel_format {pixel_format}; expected {sorted(VALID_PIXEL_FORMATS)}."
        )
    if frame_seq < 0 or captured_at_ms < 0:
        raise ValueError("frame_seq and captured_at_ms must be non-negative.")
    if patch_w <= 0 or patch_h <= 0 or roi_w <= 0 or roi_h <= 0:
        raise ValueError("ROI and patch dimensions must be positive.")

    expected_len = patch_w * patch_h * pixel_format
    if len(payload) != expected_len:
        raise ValueError(
            f"Payload byte length mismatch: got {len(payload)}, expected {expected_len}."
        )

    if dhash_hex is None:
        dhash_hex = compute_roi_dhash(
            payload,
            patch_w,
            patch_h,
            patch_w // 2,
            patch_h // 2,
            radius=max(patch_w, patch_h),
            channels=pixel_format,
        )
    else:
        if len(dhash_hex) != 32:
            raise ValueError("dhash_hex must be a 32-character hexadecimal string.")
        int(dhash_hex, 16)

    dhash_hi = int(dhash_hex[:16], 16)
    dhash_lo = int(dhash_hex[16:], 16)

    header_prefix = _HEADER_PREFIX_STRUCT.pack(
        SIDEBAND_MAGIC,
        SIDEBAND_VERSION,
        pixel_format,
        flags,
        frame_seq,
        captured_at_ms,
        roi_x,
        roi_y,
        roi_w,
        roi_h,
        patch_w,
        patch_h,
        dhash_hi,
        dhash_lo,
        len(payload),
    )
    crc = zlib.crc32(header_prefix)
    crc = zlib.crc32(payload, crc) & 0xFFFFFFFF
    return header_prefix + _CRC_STRUCT.pack(crc) + payload


def decode_roi_frame(raw: bytes) -> RoiSidebandFrame:
    """Decode and strictly validate a CRC32-protected SKYG binary ROI sideband packet."""
    if len(raw) < HEADER_SIZE:
        raise SidebandDecodeError(
            f"Packet truncated: received {len(raw)} bytes, minimum header size is {HEADER_SIZE}."
        )

    header_prefix = raw[: _HEADER_PREFIX_STRUCT.size]
    (
        magic,
        version,
        pixel_format,
        flags,
        frame_seq,
        captured_at_ms,
        roi_x,
        roi_y,
        roi_w,
        roi_h,
        patch_w,
        patch_h,
        dhash_hi,
        dhash_lo,
        payload_len,
    ) = _HEADER_PREFIX_STRUCT.unpack(header_prefix)

    if magic != SIDEBAND_MAGIC:
        raise SidebandDecodeError(
            f"Invalid sideband magic: {magic!r} (expected {SIDEBAND_MAGIC!r})."
        )
    if version != SIDEBAND_VERSION:
        raise SidebandDecodeError(
            f"Unsupported sideband version: {version} (expected {SIDEBAND_VERSION})."
        )
    if pixel_format not in VALID_PIXEL_FORMATS:
        raise SidebandDecodeError(f"Unsupported pixel format code: {pixel_format}.")
    if roi_w == 0 or roi_h == 0 or patch_w == 0 or patch_h == 0:
        raise SidebandDecodeError("ROI and patch dimensions must be non-zero.")

    (expected_crc,) = _CRC_STRUCT.unpack(raw[_HEADER_PREFIX_STRUCT.size : HEADER_SIZE])
    payload = raw[HEADER_SIZE:]

    if len(payload) != payload_len:
        raise SidebandDecodeError(
            f"Payload length mismatch: header declares {payload_len} bytes, found {len(payload)}."
        )
    expected_pixel_bytes = patch_w * patch_h * pixel_format
    if payload_len != expected_pixel_bytes:
        raise SidebandDecodeError(
            f"Payload byte size {payload_len} does not match {patch_w}x{patch_h}x{pixel_format}."
        )

    actual_crc = zlib.crc32(payload, zlib.crc32(header_prefix)) & 0xFFFFFFFF
    if actual_crc != expected_crc:
        raise SidebandDecodeError(
            f"CRC32 integrity check failed: header=0x{expected_crc:08x}, actual=0x{actual_crc:08x}."
        )

    dhash_hex = f"{dhash_hi:016x}{dhash_lo:016x}"
    return RoiSidebandFrame(
        version=version,
        pixel_format=pixel_format,
        flags=flags,
        frame_seq=frame_seq,
        captured_at_ms=captured_at_ms,
        roi_x=roi_x,
        roi_y=roi_y,
        roi_w=roi_w,
        roi_h=roi_h,
        patch_w=patch_w,
        patch_h=patch_h,
        dhash_hex=dhash_hex,
        payload_len=payload_len,
        crc32=expected_crc,
        payload=payload,
    )


class RoiSidebandBuffer:
    """Bounded monotonic ring buffer for high-frequency (60fps) ROI sideband streams."""

    def __init__(self, capacity: int = 120) -> None:
        if capacity <= 0:
            raise ValueError("capacity must be positive.")
        self._frames: deque[RoiSidebandFrame] = deque(maxlen=capacity)
        self._last_seq: int | None = None
        self.dropped_frames: int = 0
        self.out_of_order_rejections: int = 0

    def __len__(self) -> int:
        return len(self._frames)

    def push(self, frame_or_bytes: bytes | RoiSidebandFrame) -> RoiSidebandFrame | None:
        """Ingest a decoded frame or raw packet; reject out-of-order/duplicate sequences."""
        frame = (
            decode_roi_frame(frame_or_bytes)
            if isinstance(frame_or_bytes, bytes)
            else frame_or_bytes
        )
        if self._last_seq is not None:
            if frame.frame_seq <= self._last_seq:
                self.out_of_order_rejections += 1
                return None
            gap = frame.frame_seq - self._last_seq - 1
            if gap > 0:
                self.dropped_frames += gap
        self._last_seq = frame.frame_seq
        self._frames.append(frame)
        return frame

    def latest(self) -> RoiSidebandFrame | None:
        """Return the newest ingested ROI frame, or None when empty."""
        return self._frames[-1] if self._frames else None

    def verify_against_baseline(
        self,
        baseline_dhash_hex: str,
        *,
        reference_now_ms: int,
        max_age_ms: int = 450,
        max_hamming_bits: int = 28,
    ) -> tuple[bool, str]:
        """Verify latest sideband frame freshness and 128-bit perceptual dHash stability."""
        latest_frame = self.latest()
        if latest_frame is None:
            return (False, "empty_buffer")
        age_ms = reference_now_ms - latest_frame.captured_at_ms
        if age_ms < 0 or age_ms > max_age_ms:
            return (False, f"stale_frame:{age_ms}ms")
        dist = hamming_distance_hex(baseline_dhash_hex, latest_frame.dhash_hex)
        if dist > max_hamming_bits:
            return (False, f"visual_patch_drift:{dist}_bits")
        return (True, "ok")
