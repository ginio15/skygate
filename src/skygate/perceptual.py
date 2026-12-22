"""Zero-dependency 128-bit dual-gradient perceptual hash (dHash) for canvas/WebGL/video ROI drift detection."""

from __future__ import annotations

from collections.abc import Sequence


def _sample_grid_9x9(gray_grid: Sequence[Sequence[int]]) -> list[list[int]]:
    """Resample an arbitrary 2D grayscale grid (0..255) onto a 9x9 matrix via nearest-bin averaging."""
    h = len(gray_grid)
    if h == 0 or len(gray_grid[0]) == 0:
        return [[0] * 9 for _ in range(9)]
    w = len(gray_grid[0])

    out: list[list[int]] = []
    for oy in range(9):
        y0 = (oy * h) // 9
        y1 = max(y0 + 1, ((oy + 1) * h) // 9)
        row_out: list[int] = []
        for ox in range(9):
            x0 = (ox * w) // 9
            x1 = max(x0 + 1, ((ox + 1) * w) // 9)
            total = 0
            count = 0
            for yy in range(y0, min(y1, h)):
                src_row = gray_grid[yy]
                for xx in range(x0, min(x1, len(src_row))):
                    total += src_row[xx]
                    count += 1
            row_out.append(total // count if count else 0)
        out.append(row_out)
    return out


def dhash_128(gray_grid: Sequence[Sequence[int]]) -> str:
    """Compute a 128-bit dual-gradient perceptual hash (64 horizontal + 64 vertical bits) as 32-char hex."""
    grid = _sample_grid_9x9(gray_grid)
    bits = 0
    # 64 horizontal gradient bits across 8 rows x 8 adjacent column pairs
    for y in range(8):
        for x in range(8):
            bits = (bits << 1) | (1 if grid[y][x] < grid[y][x + 1] else 0)
    # 64 vertical gradient bits across 8 adjacent row pairs x 8 columns
    for y in range(8):
        for x in range(8):
            bits = (bits << 1) | (1 if grid[y][x] < grid[y + 1][x] else 0)
    return f"{bits:032x}"


def extract_roi_grid(
    pixels: bytes | Sequence[int],
    width: int,
    height: int,
    cx: int,
    cy: int,
    *,
    radius: int = 32,
    channels: int = 1,
) -> list[list[int]]:
    """Extract a clamped grayscale ROI patch centered at ``(cx, cy)`` from a flat row-major buffer."""
    if width <= 0 or height <= 0 or channels not in {1, 3, 4}:
        raise ValueError("width/height must be positive and channels must be 1, 3, or 4.")
    expected_len = width * height * channels
    if len(pixels) < expected_len:
        raise ValueError(f"Pixel buffer too short: got {len(pixels)}, expected >= {expected_len}.")

    x0 = max(0, cx - radius)
    x1 = min(width, cx + radius + 1)
    y0 = max(0, cy - radius)
    y1 = min(height, cy + radius + 1)

    grid: list[list[int]] = []
    for py in range(y0, y1):
        row_offset = py * width * channels
        row: list[int] = []
        for px in range(x0, x1):
            idx = row_offset + px * channels
            if channels == 1:
                row.append(int(pixels[idx]))
            else:
                r = int(pixels[idx])
                g = int(pixels[idx + 1])
                b = int(pixels[idx + 2])
                row.append((77 * r + 150 * g + 29 * b) >> 8)
        grid.append(row)
    return grid


def compute_roi_dhash(
    pixels: bytes | Sequence[int],
    width: int,
    height: int,
    cx: int,
    cy: int,
    *,
    radius: int = 32,
    channels: int = 1,
) -> str:
    """Extract a local ROI patch around ``(cx, cy)`` and compute its 128-bit perceptual dHash."""
    patch = extract_roi_grid(pixels, width, height, cx, cy, radius=radius, channels=channels)
    return dhash_128(patch)


def hamming_distance_hex(hash_a: str, hash_b: str) -> int:
    """Compute bitwise Hamming distance between two equal-length hexadecimal perceptual hashes."""
    if len(hash_a) != len(hash_b) or not hash_a:
        raise ValueError("Perceptual hashes must be non-empty hex strings of equal length.")
    return (int(hash_a, 16) ^ int(hash_b, 16)).bit_count()


def patch_drift_ratio(hash_a: str, hash_b: str) -> float:
    """Return normalized perceptual drift ratio in ``[0.0, 1.0]`` across all hash bits."""
    total_bits = len(hash_a) * 4
    return round(hamming_distance_hex(hash_a, hash_b) / total_bits, 4)
