"""Domain objects: validated metric readings and alerts."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class Severity(Enum):
    """Alert levels, ordered so they can be compared."""

    OK = 0
    WARNING = 1
    CRITICAL = 2

    def __lt__(self, other: "Severity") -> bool:
        return self.value < other.value


class MetricError(ValueError):
    """Raised when a reading fails validation."""


class Metric:
    """A single validated reading from one component.

    Attributes are read-only after creation (encapsulation): the value is
    checked once in the constructor and cannot be changed afterwards.
    """

    def __init__(self, component: str, name: str, value: float, unit: str = "",
                 timestamp: datetime | None = None) -> None:
        if not component or not name:
            raise MetricError("component and name are required")
        try:
            value = float(value)
        except (TypeError, ValueError) as exc:
            raise MetricError(f"{component}.{name}: value {value!r} is not numeric") from exc
        if value != value:  # NaN check
            raise MetricError(f"{component}.{name}: value is NaN")
        self._component = component
        self._name = name
        self._value = value
        self._unit = unit
        self._timestamp = timestamp or datetime.now()

    @property
    def component(self) -> str:
        return self._component

    @property
    def name(self) -> str:
        return self._name

    @property
    def value(self) -> float:
        return self._value

    @property
    def unit(self) -> str:
        return self._unit

    @property
    def timestamp(self) -> datetime:
        return self._timestamp

    @property
    def key(self) -> str:
        """Unique series key, e.g. 'host.disk_percent'."""
        return f"{self._component}.{self._name}"

    def __repr__(self) -> str:
        return f"Metric({self.key}={self._value:g}{self._unit} @ {self._timestamp:%H:%M:%S})"


@dataclass(frozen=True)
class Threshold:
    """Warning and critical limits for one metric (higher is worse unless inverted)."""

    warning: float
    critical: float
    higher_is_worse: bool = True

    def classify(self, value: float) -> Severity:
        if self.higher_is_worse:
            if value >= self.critical:
                return Severity.CRITICAL
            if value >= self.warning:
                return Severity.WARNING
        else:
            if value <= self.critical:
                return Severity.CRITICAL
            if value <= self.warning:
                return Severity.WARNING
        return Severity.OK


@dataclass
class Alert:
    """An alert raised against a metric series."""

    key: str
    severity: Severity
    message: str
    source: str = "threshold"
    timestamp: datetime = field(default_factory=datetime.now)

    def __str__(self) -> str:
        return f"[{self.severity.name}] {self.key}: {self.message}"
