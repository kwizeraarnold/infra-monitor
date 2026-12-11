"""Builds the monitor set used by both the CLI and the dashboard."""

from infra_monitor import (Analyzer, BackupMonitor, Collector, ConsoleNotifier, HostMonitor,
                           MailQueueMonitor, ServiceMonitor, SimulatedSource, Storage)

DB_PATH = "monitor.db"
CORRELATED = [("mail.queue_length", "host.disk_percent"), ("host.cpu_percent", "host.memory_percent")]


def build_collector(db_path: str = DB_PATH) -> Collector:
    monitors = [
        HostMonitor(),
        MailQueueMonitor(queue_source=SimulatedSource(base=45, noise=12).read),
        BackupMonitor(),
        ServiceMonitor("web", "localhost", 80),
    ]
    return Collector(monitors, Storage(db_path), Analyzer(z_limit=3.0, window=24), [ConsoleNotifier()])
