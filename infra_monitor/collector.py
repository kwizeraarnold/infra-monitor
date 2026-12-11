"""Collector: runs every monitor, stores results, analyses and notifies."""

from __future__ import annotations

import logging
import math
import random
import time
from datetime import datetime, timedelta

from .analyzer import Analyzer
from .models import Alert, Metric
from .monitors import Monitor
from .notifier import Notifier
from .storage import Storage

log = logging.getLogger(__name__)


class Collector:
    """Coordinates monitors, storage, analysis and notifiers (composition)."""

    def __init__(self, monitors: list[Monitor], storage: Storage, analyzer: Analyzer | None = None,
                 notifiers: list[Notifier] | None = None) -> None:
        if not monitors:
            raise ValueError("at least one monitor is required")
        self.monitors = monitors
        self.storage = storage
        self.analyzer = analyzer or Analyzer()
        self.notifiers = notifiers or []

    def thresholds(self) -> dict:
        """All thresholds keyed by series, e.g. {'host.disk_percent': Threshold(...)}."""
        return {f"{m.component}.{name}": t for m in self.monitors for name, t in m._thresholds.items()}

    def run_once(self) -> list[Alert]:
        """One collection cycle; each monitor is isolated so one failure doesn't stop the rest."""
        metrics: list[Metric] = []
        alerts: list[Alert] = []
        for monitor in self.monitors:
            found, raised = monitor.run()
            metrics += found
            alerts += raised
        self.storage.save_metrics(metrics)
        alerts += self.analyzer.anomaly_alerts(self.storage.history(hours=48), since_hours=0.05)
        self.storage.save_alerts(alerts)
        for notifier in self.notifiers:
            notifier.notify(alerts)
        log.info("cycle: %d metrics, %d alerts", len(metrics), len(alerts))
        return alerts

    def run_forever(self, interval_seconds: float = 60, cycles: int | None = None) -> None:
        """Collect on a fixed interval until interrupted (or for `cycles` runs)."""
        done = 0
        try:
            while cycles is None or done < cycles:
                self.run_once()
                done += 1
                if cycles is None or done < cycles:
                    time.sleep(interval_seconds)
        except KeyboardInterrupt:
            log.info("stopped after %d cycles", done)


def seed_demo_history(storage: Storage, days: int = 7, step_minutes: int = 30, seed: int = 42) -> int:
    """Fill storage with simulated history: a slow disk fill, a mail-queue spike and one late backup.

    Used for the demo and the evaluation, because production data from real
    servers is sensitive.
    """
    rng = random.Random(seed)
    start = datetime.now() - timedelta(days=days)
    steps = days * 24 * 60 // step_minutes
    metrics = []
    spike_at = int(steps * 0.85)
    for i in range(steps):
        ts = start + timedelta(minutes=i * step_minutes)
        hour = ts.hour
        busy = 0.7 + 0.3 * math.sin((ts.hour + ts.minute / 60 - 8) / 24 * 2 * math.pi)
        disk = 55 + 30 * i / steps + rng.gauss(0, 0.4)
        queue = 40 + rng.gauss(0, 6) + (600 if spike_at <= i < spike_at + 3 else 0)
        metrics += [
            Metric("host", "cpu_percent", min(100, max(1, 35 * busy + rng.gauss(0, 6))), "%", ts),
            Metric("host", "memory_percent", min(100, 60 + 10 * busy + rng.gauss(0, 2)), "%", ts),
            Metric("host", "disk_percent", min(100, disk), "%", ts),
            Metric("mail", "queue_length", max(0, queue), " msgs", ts),
            Metric("backup", "hours_since_success", (hour - 1) % 24 + (30 if i == spike_at else 0), " h", ts),
            Metric("backup", "last_job_ok", 0 if i == spike_at else 1, "", ts),
        ]
    return storage.save_metrics(metrics)
