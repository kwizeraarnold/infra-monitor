# Infrastructure Monitor (CSC8101 OOP project)

An object-oriented infrastructure monitoring and anomaly detection dashboard in Python.
It collects host, service, mail-queue and backup metrics, stores them in SQLite, detects
anomalies with a rolling z-score, forecasts when disk will fill, combines everything into
one health score and shows it on a Streamlit dashboard with alerts.

![Dashboard](docs/dashboard_top.png)

![Anomalies](docs/dashboard_chart.png)

## Run

```bash
pip install -r requirements.txt
python run_collector.py --seed --cycles 1   # load 7 days of simulated history + one live cycle
streamlit run app.py                         # open the dashboard
python -m pytest -q                          # run the tests
```

`python run_collector.py --interval 60` collects every 60 seconds until stopped.

## Layout

| File | Purpose |
|---|---|
| `infra_monitor/models.py` | `Metric`, `Threshold`, `Alert`, `Severity` |
| `infra_monitor/monitors.py` | abstract `Monitor` and `HostMonitor`, `ServiceMonitor`, `MailQueueMonitor`, `BackupMonitor` |
| `infra_monitor/storage.py` | `Storage` (SQLite history and alerts) |
| `infra_monitor/analyzer.py` | `Analyzer` (anomalies, forecast, health score) |
| `infra_monitor/notifier.py` | abstract `Notifier`, `ConsoleNotifier`, `EmailNotifier` |
| `infra_monitor/collector.py` | `Collector` (scheduling) and demo data |
| `app.py` | Streamlit dashboard |
| `tests/` | unit tests and simulated failures |

## Use of AI

Claude (Anthropic) was used, as allowed by the course lecturer, to help draft code, tests and
the report from the approved proposal. The author reviewed, ran and tested all code.
