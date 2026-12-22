# Contributing to SkyGate

Thank you for contributing to `skygate`!

## Development Setup

```bash
git clone https://github.com/ginio15/skygate.git
cd skygate
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"
pytest -v
```

## High-Impact Contribution Areas

- **OS Accessibility & Capture Bridges:** Lightweight macOS `AXUIElement`, Windows `UIAutomation`, Linux `AT-SPI`, and Chromium CDP frame producers.
- **Model Adapters:** Action parsers for additional open-weight GUI grounding models (`OpenCUA`, `GroundNext`, `Qwen3-VL`, `OmniParser`).
- **Benchmark Scenarios:** Real-world anonymized race conditions (modal popups, dynamic banners, focus-stealing notifications, multi-monitor DPI scaling).
- **Sandbox Integrations:** Adapters for `@vercel/sandbox`, Docker/Xvnc, and `trycua` remote desktop streams.

## PR Checklist

- [ ] `pytest -v` passes with new regression tests
- [ ] `ruff check src tests examples` and `ruff format --check src tests examples` pass
- [ ] `mypy src` passes in strict mode
- [ ] `skygate benchmark --min-accuracy 1.0` passes with 100% unsafe-action prevention
- [ ] Core dependency footprint remains `pydantic` only
