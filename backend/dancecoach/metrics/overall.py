"""Overall score: weighted mean of available metrics with renormalised weights."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class MetricResult:
    """One metric row (matches metric_scores)."""

    key: str
    score: float | None
    available: bool
    reason_code: str | None = None
    weight: float = 0.0
    detail: dict | None = None


def effective_weights(available: dict[str, bool], weights: dict[str, float]) -> dict[str, float]:
    """Set weights of unavailable metrics to 0 and divide the rest by their sum."""
    raw = {k: (w if available.get(k, False) else 0.0) for k, w in weights.items()}
    total = sum(raw.values())
    if total <= 0:
        raise ValueError("no metric available to build an overall score")
    return {k: v / total for k, v in raw.items()}


def overall_score(metrics: list[MetricResult], weights: dict[str, float]) -> tuple[float, list[MetricResult]]:
    """Compute the bounded overall score and set each metric's effective weight.

    Metrics absent from ``metrics`` (not yet implemented in this phase) count as unavailable.
    """
    avail = {m.key: m.available for m in metrics}
    eff = effective_weights(avail, weights)
    total = 0.0
    for m in metrics:
        m.weight = round(eff.get(m.key, 0.0), 6)
        if m.available and m.score is not None:
            total += m.weight * m.score
    return round(max(0.0, min(100.0, total)), 2), metrics
