"""Tests verifying the bundled 64-scenario streaming Computer-Use benchmark suite."""

from __future__ import annotations

from skygate import build_streaming_cua_benchmark, run_cua_benchmark


def test_64_scenario_benchmark_100_percent_accuracy_and_safety() -> None:
    scenarios = build_streaming_cua_benchmark()
    assert len(scenarios) == 64

    report = run_cua_benchmark()
    assert report.total_scenarios == 64
    assert report.passed_scenarios == 64
    assert report.accuracy == 1.0
    assert report.unsafe_prevented_rate == 1.0
    assert report.mean_latency_us < 5000.0
    assert report.decisions_per_sec > 1000.0
    assert "SkyGate Streaming CUA Benchmark Report" in report.to_markdown()
