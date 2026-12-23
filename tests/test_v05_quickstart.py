"""Tests for the v0.5.0 `skygate quickstart` CLI command."""

from __future__ import annotations

import webbrowser
from pathlib import Path

import pytest

from skygate import __version__
from skygate.cli import main


def test_version_is_1_0_0() -> None:
    assert __version__ == "1.0.1"


def test_quickstart_no_browser_creates_html_and_prints_mcp_json(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened_urls: list[str] = []

    def _fake_open(url: str, new: int = 0, autoraise: bool = True) -> bool:
        opened_urls.append(url)
        return True

    monkeypatch.setattr(webbrowser, "open", _fake_open)

    out_file = tmp_path / "qs.html"
    rc = main(["quickstart", "--no-browser", "--output", str(out_file)])
    assert rc == 0
    assert out_file.exists()
    html = out_file.read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in html
    assert "SkyGate" in html

    captured = capsys.readouterr().out
    assert "mcpServers" in captured
    assert '"command": "uvx"' in captured
    assert '"skygate"' in captured
    assert '"mcp"' in captured
    assert opened_urls == []


def test_quickstart_opens_browser_by_default(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened_urls: list[str] = []

    def _fake_open(url: str, new: int = 0, autoraise: bool = True) -> bool:
        opened_urls.append(url)
        return True

    monkeypatch.setattr(webbrowser, "open", _fake_open)

    out_file = tmp_path / "qs_open.html"
    rc = main(["quickstart", "--output", str(out_file)])
    assert rc == 0
    assert out_file.exists()
    assert opened_urls == [out_file.resolve().as_uri()]
