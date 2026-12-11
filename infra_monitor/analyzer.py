"""Analytics: anomaly detection, exhaustion forecasting and the combined health score."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from .models import Alert, Severity


@dataclass
class Forecast:
    """Result of a linear trend projection for one series."""

    key: str
    slope_per_hour: float
    current: float
    limit: float
    eta: datetime | None  # when the series is expected to reach the limit

    @property
    def hours_left(self) -> float | None:
        if self.eta is None:
            return None
        return max(0.0, (self.eta - datetime.now()).total_seconds() / 3600)


class Analyzer:
    """Statistical analysis over stored history (single responsibility: no I/O)."""

    def __init__(self, z_limit: float = 3.0, window: int = 24, two_sided: bool = False) -> None:
        if z_limit <= 0 or window < 3:
            raise ValueError("z_limit must be positive and window at least 3")
        self.z_limit = z_limit
        self.window = window
        self.two_sided = two_sided  # False: only rises count, since drops are rarely a fault

    def anomalies(self, series: pd.DataFrame) -> pd.DataFrame:
        """Flag points whose rolling z-score exceeds z_limit.

        Each point is compared with the mean and standard deviation of the
        previous `window` points, so a spike does not hide itself.
        """
        if len(series) < self.window + 1:
            return series.iloc[0:0].assign(z=[])
        values = series["value"].astype(float)
        mean = values.shift(1).rolling(self.window).mean()
        std = values.shift(1).rolling(self.window).std().replace(0, np.nan)
        z = (values - mean) / std
        flagged = series.assign(z=z)
        score = flagged["z"].abs() if self.two_sided else flagged["z"]
        return flagged[score > self.z_limit]

    def anomaly_alerts(self, history: pd.DataFrame, since_hours: float = 1) -> list[Alert]:
        """Alerts for anomalies found in the last `since_hours` of every series."""
        alerts = []
        cutoff = datetime.now() - timedelta(hours=since_hours)
        for key, series in history.groupby("key"):
            found = self.anomalies(series.sort_values("ts"))
            for _, row in found[found["ts"] >= cutoff].iterrows():
                alerts.append(Alert(key, Severity.WARNING,
                                    f"unusual value {row['value']:g} (z={row['z']:.1f})", source="anomaly"))
        return alerts

    def forecast(self, series: pd.DataFrame, limit: float) -> Forecast | None:
        """Fit a straight line to the series and estimate when it reaches `limit`."""
        if len(series) < 3:
            return None
        series = series.sort_values("ts")
        t0 = series["ts"].iloc[0]
        hours = (series["ts"] - t0).dt.total_seconds().to_numpy() / 3600
        values = series["value"].to_numpy(dtype=float)
        slope, intercept = np.polyfit(hours, values, 1)
        current = float(values[-1])
        eta = None
        if slope > 1e-9 and current < limit:
            hours_at_limit = (limit - intercept) / slope
            eta = t0 + timedelta(hours=float(hours_at_limit))
        return Forecast(series["key"].iloc[0], float(slope), current, limit, eta)

    @staticmethod
    def health_score(latest: pd.DataFrame, thresholds: dict[str, "object"],
                     correlated: list[tuple[str, str]] | None = None) -> float:
        """Combine all series into one 0-100 score.

        Each series loses points according to how close it is to its critical
        limit. Correlated pairs (e.g. mail queue and disk) that are both under
        stress cost an extra penalty, because together they signal a real incident.
        """
        if latest.empty:
            return 100.0
        stress = {}
        for _, row in latest.iterrows():
            threshold = thresholds.get(row["key"])
            if threshold is None:
                continue
            if threshold.higher_is_worse:
                ratio = row["value"] / threshold.critical if threshold.critical else 0
            else:
                ratio = 1.0 if row["value"] <= threshold.critical else 0.0
            stress[row["key"]] = float(min(max(ratio, 0.0), 1.0))
        if not stress:
            return 100.0
        score = 100 * (1 - np.mean([s ** 2 for s in stress.values()]))
        for a, b in correlated or []:
            if stress.get(a, 0) > 0.6 and stress.get(b, 0) > 0.6:
                score -= 15
        return round(float(max(0.0, min(100.0, score))), 1)
