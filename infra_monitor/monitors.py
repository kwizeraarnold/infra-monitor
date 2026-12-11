"""Monitor hierarchy: one abstract base class and one subclass per component type."""

from __future__ import annotations

import random
import socket
from abc import ABC, abstractmethod
from datetime import datetime, timedelta

from .models import Alert, Metric, MetricError, Severity, Threshold


class CollectionError(RuntimeError):
    """Raised when a monitor cannot read its component."""


class Monitor(ABC):
    """Abstract base for every monitored component.

    Subclasses only implement collect(); evaluation against thresholds is shared
    (template method), so adding a new component type needs no other changes.
    """

    def __init__(self, component: str, thresholds: dict[str, Threshold] | None = None) -> None:
        self.component = component
        self._thresholds = dict(thresholds or {})

    @abstractmethod
    def collect(self) -> list[Metric]:
        """Read the component and return its current metrics."""

    def evaluate(self, metrics: list[Metric]) -> list[Alert]:
        """Compare metrics with this monitor's thresholds and return any alerts."""
        alerts = []
        for metric in metrics:
            threshold = self._thresholds.get(metric.name)
            if threshold is None:
                continue
            severity = threshold.classify(metric.value)
            if severity is not Severity.OK:
                alerts.append(Alert(metric.key, severity,
                                    f"{metric.value:g}{metric.unit} crossed {severity.name.lower()} limit"))
        return alerts

    def run(self) -> tuple[list[Metric], list[Alert]]:
        """Collect and evaluate; a failed check becomes a critical alert instead of a crash."""
        try:
            metrics = self.collect()
        except (CollectionError, MetricError, OSError) as exc:
            return [], [Alert(f"{self.component}.availability", Severity.CRITICAL,
                              f"check failed: {exc}", source="collector")]
        return metrics, self.evaluate(metrics)

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.component!r})"


class HostMonitor(Monitor):
    """Reads CPU, memory and disk usage of the local machine via psutil."""

    def __init__(self, component: str = "host", path: str = "/", thresholds=None) -> None:
        super().__init__(component, thresholds or {
            "cpu_percent": Threshold(80, 95),
            "memory_percent": Threshold(85, 95),
            "disk_percent": Threshold(80, 90),
        })
        self.path = path

    def collect(self) -> list[Metric]:
        try:
            import psutil
        except ImportError as exc:
            raise CollectionError("psutil is not installed") from exc
        return [
            Metric(self.component, "cpu_percent", psutil.cpu_percent(interval=0.2), "%"),
            Metric(self.component, "memory_percent", psutil.virtual_memory().percent, "%"),
            Metric(self.component, "disk_percent", psutil.disk_usage(self.path).percent, "%"),
        ]


class ServiceMonitor(Monitor):
    """Checks that a TCP service answers and measures its response time."""

    def __init__(self, component: str, host: str, port: int, timeout: float = 2.0,
                 thresholds=None) -> None:
        super().__init__(component, thresholds or {
            "up": Threshold(0.5, 0.5, higher_is_worse=False),
            "response_ms": Threshold(500, 1500),
        })
        self.host, self.port, self.timeout = host, port, timeout

    def collect(self) -> list[Metric]:
        start = datetime.now()
        try:
            with socket.create_connection((self.host, self.port), timeout=self.timeout):
                elapsed = (datetime.now() - start).total_seconds() * 1000
            return [Metric(self.component, "up", 1),
                    Metric(self.component, "response_ms", round(elapsed, 1), "ms")]
        except OSError:
            return [Metric(self.component, "up", 0)]


class MailQueueMonitor(Monitor):
    """Reports outgoing mail queue length.

    The queue source is injected (any callable returning an int), so the same class
    works with a real mail server, a database count or the simulator used in the demo.
    """

    def __init__(self, component: str = "mail", queue_source=None, thresholds=None) -> None:
        super().__init__(component, thresholds or {"queue_length": Threshold(200, 1000)})
        self._queue_source = queue_source or SimulatedSource(base=40, noise=15).read

    def collect(self) -> list[Metric]:
        try:
            length = self._queue_source()
        except Exception as exc:  # source is external code; wrap any failure
            raise CollectionError(f"mail queue source failed: {exc}") from exc
        return [Metric(self.component, "queue_length", length, " msgs")]


class BackupMonitor(Monitor):
    """Reports hours since the last successful backup and whether the last job passed."""

    def __init__(self, component: str = "backup", last_success_source=None, thresholds=None) -> None:
        super().__init__(component, thresholds or {
            "hours_since_success": Threshold(26, 48),
            "last_job_ok": Threshold(0.5, 0.5, higher_is_worse=False),
        })
        self._last_success_source = last_success_source or (
            lambda: (datetime.now() - timedelta(hours=random.uniform(1, 20)), True))

    def collect(self) -> list[Metric]:
        try:
            last_success, last_ok = self._last_success_source()
        except Exception as exc:
            raise CollectionError(f"backup status unavailable: {exc}") from exc
        hours = (datetime.now() - last_success).total_seconds() / 3600
        return [Metric(self.component, "hours_since_success", round(hours, 2), " h"),
                Metric(self.component, "last_job_ok", 1 if last_ok else 0)]


class SimulatedSource:
    """Random-walk value generator used when real data is unavailable or sensitive."""

    def __init__(self, base: float, noise: float, drift: float = 0.0, floor: float = 0.0) -> None:
        self.value, self.noise, self.drift, self.floor = base, noise, drift, floor

    def read(self) -> float:
        self.value = max(self.floor, self.value + self.drift + random.gauss(0, self.noise / 3))
        return round(self.value, 2)
