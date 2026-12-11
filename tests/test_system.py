"""Unit tests and simulated failure scenarios."""

from datetime import datetime, timedelta

import pandas as pd
import pytest

from infra_monitor import (Alert, Analyzer, BackupMonitor, Collector, ConsoleNotifier, MailQueueMonitor,
                           Metric, MetricError, Monitor, Severity, Storage, Threshold, seed_demo_history)


@pytest.fixture
def storage(tmp_path):
    return Storage(str(tmp_path / "test.db"))


def series(values, key="host.disk_percent", step_hours=1.0):
    start = datetime.now() - timedelta(hours=step_hours * len(values))
    return pd.DataFrame({"ts": [start + timedelta(hours=i * step_hours) for i in range(len(values))],
                         "value": values, "key": key})


def test_metric_validates_and_is_read_only():
    m = Metric("host", "cpu", "42.5", "%")
    assert m.value == 42.5 and m.key == "host.cpu"
    with pytest.raises(AttributeError):
        m.value = 1
    with pytest.raises(MetricError):
        Metric("host", "cpu", "abc")
    with pytest.raises(MetricError):
        Metric("", "cpu", 1)


def test_threshold_classify_both_directions():
    t = Threshold(80, 90)
    assert [t.classify(v) for v in (50, 85, 95)] == [Severity.OK, Severity.WARNING, Severity.CRITICAL]
    up = Threshold(0.5, 0.5, higher_is_worse=False)
    assert up.classify(1) is Severity.OK and up.classify(0) is Severity.CRITICAL


def test_monitor_is_abstract():
    with pytest.raises(TypeError):
        Monitor("x")


def test_polymorphic_monitors_return_metrics():
    monitors = [MailQueueMonitor(queue_source=lambda: 1500),
                BackupMonitor(last_success_source=lambda: (datetime.now() - timedelta(hours=50), False))]
    alerts = [a for m in monitors for a in m.run()[1]]
    assert {a.key for a in alerts} == {"mail.queue_length", "backup.hours_since_success", "backup.last_job_ok"}
    assert all(a.severity is Severity.CRITICAL for a in alerts)


def test_failed_check_becomes_alert_not_crash():
    def broken():
        raise ConnectionError("mail server down")
    metrics, alerts = MailQueueMonitor(queue_source=broken).run()
    assert metrics == [] and alerts[0].key == "mail.availability"
    assert "mail server down" in alerts[0].message


def test_storage_round_trip(storage):
    storage.save_metrics([Metric("host", "cpu", 10), Metric("host", "cpu", 20)])
    storage.save_alerts([Alert("host.cpu", Severity.WARNING, "test")])
    assert list(storage.history("host.cpu")["value"]) == [10, 20]
    assert storage.latest()["value"].iloc[0] == 20
    assert len(storage.recent_alerts()) == 1


def test_anomaly_detection_finds_injected_spike():
    values = [50 + (i % 3) * 0.5 for i in range(40)]
    values[35] = 90
    found = Analyzer(z_limit=3, window=24).anomalies(series(values))
    assert len(found) == 1 and found["value"].iloc[0] == 90


def test_no_false_alarms_on_steady_series():
    values = [50 + (i % 5) * 0.3 for i in range(100)]
    assert Analyzer().anomalies(series(values)).empty


def test_forecast_estimates_time_to_limit():
    fc = Analyzer().forecast(series([50 + i for i in range(20)]), limit=90)
    assert fc.slope_per_hour == pytest.approx(1.0)
    assert fc.hours_left == pytest.approx(21, abs=1.5)


def test_forecast_none_when_not_rising():
    assert Analyzer().forecast(series([60, 59, 58, 57]), limit=90).eta is None


def test_health_score_penalises_correlated_stress():
    thresholds = {"mail.queue_length": Threshold(200, 1000), "host.disk_percent": Threshold(80, 90)}
    latest = pd.DataFrame({"key": ["mail.queue_length", "host.disk_percent"], "value": [800, 85]})
    alone = Analyzer.health_score(latest, thresholds)
    together = Analyzer.health_score(latest, thresholds, [("mail.queue_length", "host.disk_percent")])
    assert together == pytest.approx(alone - 15)
    healthy = pd.DataFrame({"key": ["mail.queue_length", "host.disk_percent"], "value": [10, 20]})
    assert Analyzer.health_score(healthy, thresholds) > 90


def test_collector_cycle_and_demo_seed(storage, capsys):
    collector = Collector([MailQueueMonitor(queue_source=lambda: 5000)], storage, notifiers=[ConsoleNotifier()])
    alerts = collector.run_once()
    assert any(a.severity is Severity.CRITICAL for a in alerts)
    assert "CRITICAL" in capsys.readouterr().out
    assert seed_demo_history(storage, days=1) == 48 * 6
