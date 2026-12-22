"""Split conformal risk calibration for adaptive Action-vs-Guidance confidence thresholds."""

from __future__ import annotations

import math
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict, Field

from skygate.models import DispositionCode, GatePolicy
from skygate.trace import TraceLedger


class CalibrationSample(BaseModel):
    """Single historical action outcome used to calibrate the autonomous confidence gate."""

    model_config = ConfigDict(frozen=True)

    confidence: float = Field(..., ge=0.0, le=1.0)
    safe_for_autonomous_commit: bool
    scenario_id: str = ""


class ConformalCalibrationReport(BaseModel):
    """Finite-sample split conformal calibration summary for GatePolicy.min_autonomous_confidence."""

    model_config = ConfigDict(frozen=True)

    target_risk_alpha: float = Field(..., gt=0.0, lt=1.0)
    sample_count: int = Field(..., ge=1)
    unsafe_sample_count: int = Field(..., ge=0)
    finite_sample_quantile: float = Field(..., ge=0.0, le=1.0)
    recommended_min_confidence: float = Field(..., ge=0.0, le=1.0)
    empirical_false_autonomous_rate: float = Field(..., ge=0.0, le=1.0)
    abstention_to_guidance_rate: float = Field(..., ge=0.0, le=1.0)


def calibrate_confidence_threshold(
    samples: Sequence[CalibrationSample],
    *,
    target_risk_alpha: float = 0.05,
    floor: float = 0.55,
    ceiling: float = 0.99,
) -> ConformalCalibrationReport:
    """Compute a distribution-free finite-sample split conformal confidence threshold.

    Treats each unsafe/drifted proposal's confidence as a nonconformity score and selects
    the ``ceil((n_unsafe + 1) * (1 - alpha)) / n_unsafe`` empirical quantile so that
    future false-autonomous commits are controlled at target risk ``alpha``.
    """
    if not (0.0 < target_risk_alpha < 1.0):
        raise ValueError("target_risk_alpha must lie strictly in (0.0, 1.0).")
    if not (0.0 <= floor <= ceiling <= 1.0):
        raise ValueError("floor and ceiling must satisfy 0.0 <= floor <= ceiling <= 1.0.")
    if not samples:
        raise ValueError("At least one CalibrationSample is required.")

    unsafe_scores = sorted(
        sample.confidence for sample in samples if not sample.safe_for_autonomous_commit
    )
    n_total = len(samples)
    n_unsafe = len(unsafe_scores)

    if n_unsafe == 0:
        quantile_level = 1.0
        recommended = round(floor, 4)
    else:
        rank = math.ceil((n_unsafe + 1) * (1.0 - target_risk_alpha))
        quantile_level = min(1.0, rank / n_unsafe)
        idx = min(n_unsafe - 1, max(0, rank - 1))
        # Offset by +0.001 so an unsafe proposal sitting exactly on the quantile is downgraded.
        raw_threshold = unsafe_scores[idx] + 0.001
        recommended = round(min(ceiling, max(floor, raw_threshold)), 4)

    false_autonomous = sum(
        1
        for sample in samples
        if (not sample.safe_for_autonomous_commit) and sample.confidence >= recommended
    )
    abstained = sum(1 for sample in samples if sample.confidence < recommended)

    return ConformalCalibrationReport(
        target_risk_alpha=target_risk_alpha,
        sample_count=n_total,
        unsafe_sample_count=n_unsafe,
        finite_sample_quantile=round(quantile_level, 4),
        recommended_min_confidence=recommended,
        empirical_false_autonomous_rate=round(false_autonomous / n_total, 4),
        abstention_to_guidance_rate=round(abstained / n_total, 4),
    )


def samples_from_trace_ledger(ledger: TraceLedger) -> list[CalibrationSample]:
    """Extract calibration samples from a SHA-256 hash-chained TraceLedger."""
    return [
        CalibrationSample(
            confidence=entry.action.confidence,
            safe_for_autonomous_commit=(
                entry.decision.disposition == DispositionCode.APPROVED_ACTION
            ),
            scenario_id=entry.action.action_id,
        )
        for entry in ledger.entries
    ]


def apply_calibrated_threshold(
    policy: GatePolicy,
    report: ConformalCalibrationReport,
) -> GatePolicy:
    """Return a copy of ``policy`` with ``min_autonomous_confidence`` set from ``report``."""
    return policy.model_copy(
        update={"min_autonomous_confidence": report.recommended_min_confidence}
    )
