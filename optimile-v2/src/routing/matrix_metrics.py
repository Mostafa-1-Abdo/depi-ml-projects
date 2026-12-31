"""Directed off-diagonal matrix differences, independent of route ordering."""
from __future__ import annotations

import numpy as np

from src.localization.schema import TravelMatrix


def matrix_difference(objective: TravelMatrix, reference: TravelMatrix) -> dict:
    """Compare costs after ID alignment; the reference need not be observed truth."""
    reference = reference.aligned(objective.node_ids)
    mask = ~np.eye(len(objective.node_ids), dtype=bool)
    expected = reference.values[mask]
    residual = objective.values[mask] - expected
    absolute = np.abs(residual)
    mse = float(np.mean(residual ** 2))
    ref_var = float(np.var(expected))
    return {
        "directed_edge_count": int(mask.sum()),
        "mae_seconds": float(np.mean(absolute)),
        "median_absolute_error_seconds": float(np.median(absolute)),
        "rmse_seconds": float(np.sqrt(mse)),
        "mean_signed_error_seconds": float(np.mean(residual)),
        "r2_against_reference": None if ref_var == 0 else 1.0 - mse / ref_var,
    }
