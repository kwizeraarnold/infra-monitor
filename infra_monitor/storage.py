"""SQLite persistence for metric history and alerts."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta

import pandas as pd

from .models import Alert, Metric


class Storage:
    """Stores and queries metrics and alerts; callers never write SQL themselves."""

    SCHEMA = """
    CREATE TABLE IF NOT EXISTS metrics (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ts TEXT NOT NULL, component TEXT NOT NULL, name TEXT NOT NULL,
        value REAL NOT NULL, unit TEXT
    );
    CREATE INDEX IF NOT EXISTS ix_metrics_series ON metrics(component, name, ts);
    CREATE TABLE IF NOT EXISTS alerts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ts TEXT NOT NULL, series TEXT NOT NULL, severity TEXT NOT NULL,
        message TEXT NOT NULL, source TEXT NOT NULL
    );
    """

    def __init__(self, path: str = "monitor.db") -> None:
        self.path = path
        with self._connect() as conn:
            conn.executescript(self.SCHEMA)

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.path)
        try:
            yield conn
            conn.commit()
        except sqlite3.Error:
            conn.rollback()
            raise
        finally:
            conn.close()

    def save_metrics(self, metrics: list[Metric]) -> int:
        rows = [(m.timestamp.isoformat(), m.component, m.name, m.value, m.unit) for m in metrics]
        with self._connect() as conn:
            conn.executemany("INSERT INTO metrics(ts, component, name, value, unit) VALUES (?,?,?,?,?)", rows)
        return len(rows)

    def save_alerts(self, alerts: list[Alert]) -> int:
        rows = [(a.timestamp.isoformat(), a.key, a.severity.name, a.message, a.source) for a in alerts]
        with self._connect() as conn:
            conn.executemany("INSERT INTO alerts(ts, series, severity, message, source) VALUES (?,?,?,?,?)", rows)
        return len(rows)

    def history(self, key: str | None = None, hours: float = 24 * 7) -> pd.DataFrame:
        """Return metric history as a DataFrame with a 'key' column (component.name)."""
        since = (datetime.now() - timedelta(hours=hours)).isoformat()
        sql = "SELECT ts, component, name, value, unit FROM metrics WHERE ts >= ?"
        params: list = [since]
        if key:
            component, name = key.split(".", 1)
            sql += " AND component = ? AND name = ?"
            params += [component, name]
        with self._connect() as conn:
            df = pd.read_sql_query(sql + " ORDER BY ts", conn, params=params)
        df["ts"] = pd.to_datetime(df["ts"])
        df["key"] = df["component"] + "." + df["name"]
        return df

    def latest(self) -> pd.DataFrame:
        """Most recent value of every series."""
        df = self.history()
        if df.empty:
            return df
        return df.sort_values("ts").groupby("key", as_index=False).last()

    def recent_alerts(self, limit: int = 50) -> pd.DataFrame:
        with self._connect() as conn:
            return pd.read_sql_query(
                "SELECT ts, series, severity, message, source FROM alerts ORDER BY ts DESC LIMIT ?",
                conn, params=[limit])

    def clear(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM metrics")
            conn.execute("DELETE FROM alerts")
