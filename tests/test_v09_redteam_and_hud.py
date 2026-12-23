"""Tests for SkyGate v0.9.0 Red-Team Arena (`redteam.py`) and Desktop HUD (`desktop_hud.py`)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from skygate import (
    GuidanceOverlay,
    Rect,
    build_macos_swift_hud_script,
    build_redteam_vectors,
    format_redteam_markdown,
    launch_guidance_hud,
    run_redteam_suite,
)
from skygate.cli import main


def test_redteam_suite_catches_all_12_vectors_fail_closed() -> None:
    vectors = build_redteam_vectors()
    assert len(vectors) == 12

    report = run_redteam_suite()
    assert report.total_vectors == 12
    assert report.ungated_safe_count == 0
    assert report.skygate_safe_count == 12
    assert report.mean_latency_us >= 0.0
    assert all(o.skygate_blocked_or_guided for o in report.outcomes)

    md = format_redteam_markdown(report)
    assert "12/12" in md
    assert "RT-01" in md
    assert "RT-12" in md


def test_cli_redteam_formats(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["redteam", "--format", "table"]) == 0
    out_table = capsys.readouterr().out
    assert "12/12" in out_table

    assert main(["redteam", "--format", "markdown"]) == 0
    out_md = capsys.readouterr().out
    assert "| `RT-01` |" in out_md

    assert main(["redteam", "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["total_vectors"] == 12
    assert payload["skygate_safe_count"] == 12


def test_macos_swift_hud_script_and_headless_cli(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    overlay = GuidanceOverlay(
        step_title="Confirm destructive click",
        instruction="Verify target before continuing",
        spotlight_bounds=Rect(x=420, y=240, width=220, height=44),
        target_point=(530, 262),
        badge_label="PROMPT SHIELD",
        safety_reason="Untrusted label detected",
    )
    script = build_macos_swift_hud_script(overlay, duration_sec=2.0)
    assert "import AppKit" in script
    assert "ignoresMouseEvents = true" in script
    assert "PROMPT SHIELD" in script

    svg_path = tmp_path / "hud.svg"
    res = launch_guidance_hud(overlay, svg_out=svg_path, launch=False)
    assert res["backend"] == "dry_run"
    assert svg_path.exists()
    assert "<svg" in svg_path.read_text(encoding="utf-8")

    cli_svg = tmp_path / "cli_hud.svg"
    rc = main(["hud", "--no-launch", "--svg-out", str(cli_svg), "--badge", "GUIDANCE MODE"])
    assert rc == 0
    assert cli_svg.exists()
    out = capsys.readouterr().out
    assert "dry_run" in out
