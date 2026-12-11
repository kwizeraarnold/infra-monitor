"""Streamlit dashboard: run with `streamlit run app.py`."""

import pandas as pd
import plotly.express as px
import streamlit as st

from infra_monitor import Severity, seed_demo_history
from setup_system import CORRELATED, build_collector

st.set_page_config(page_title="Infrastructure Monitor", layout="wide")


@st.cache_resource
def get_collector():
    return build_collector()


collector = get_collector()
storage, analyzer, thresholds = collector.storage, collector.analyzer, collector.thresholds()

with st.sidebar:
    st.header("Controls")
    if st.button("Collect now"):
        alerts = collector.run_once()
        st.success(f"Collected; {len(alerts)} alert(s)")
    if st.button("Load demo history (7 days)"):
        storage.clear()
        st.success(f"Loaded {seed_demo_history(storage)} readings")
    hours = st.slider("History window (hours)", 6, 24 * 7, 24 * 7)
    z_limit = st.slider("Anomaly z-score limit", 2.0, 5.0, analyzer.z_limit, 0.5)
    analyzer.z_limit = z_limit

history = storage.history(hours=hours)
latest = storage.latest()

st.title("Infrastructure Monitor")
if history.empty:
    st.info("No data yet. Use **Load demo history** or **Collect now** in the sidebar.")
    st.stop()

score = analyzer.health_score(latest, thresholds, CORRELATED)
cols = st.columns(4)
cols[0].metric("Health score", f"{score:.0f} / 100")
for col, key in zip(cols[1:], ["host.disk_percent", "mail.queue_length", "backup.hours_since_success"]):
    row = latest[latest["key"] == key]
    if not row.empty:
        value = row["value"].iloc[0]
        threshold = thresholds.get(key)
        state = threshold.classify(value).name if threshold else ""
        col.metric(key, f"{value:.1f}{row['unit'].iloc[0]}", state, delta_color="off")

st.subheader("Current status")
status = latest[["key", "value", "unit", "ts"]].copy()
status["state"] = [thresholds[k].classify(v).name if k in thresholds else "-"
                   for k, v in zip(status["key"], status["value"])]
st.dataframe(status, hide_index=True, width="stretch")

st.subheader("Disk exhaustion forecast")
disk = history[history["key"] == "host.disk_percent"]
fc = analyzer.forecast(disk, limit=thresholds["host.disk_percent"].critical)
if fc and fc.current >= fc.limit:
    st.error(f"Disk is already at {fc.current:.1f}%, above the {fc.limit:.0f}% critical limit.")
elif fc and fc.eta:
    st.warning(f"Disk is growing {fc.slope_per_hour * 24:.2f} points/day and is expected to reach "
               f"{fc.limit:.0f}% around **{fc.eta:%Y-%m-%d %H:%M}** ({fc.hours_left / 24:.1f} days).")
elif fc:
    st.success("Disk usage is not trending upwards.")

st.subheader("History and anomalies")
keys = sorted(history["key"].unique())
key = st.selectbox("Series", keys, index=keys.index("mail.queue_length") if "mail.queue_length" in keys else 0)
series = history[history["key"] == key]
found = analyzer.anomalies(series)
fig = px.line(series, x="ts", y="value", title=key)
if not found.empty:
    fig.add_scatter(x=found["ts"], y=found["value"], mode="markers", name="anomaly",
                    marker=dict(color="red", size=10))
if key in thresholds:
    fig.add_hline(y=thresholds[key].warning, line_dash="dot", line_color="orange")
    fig.add_hline(y=thresholds[key].critical, line_dash="dot", line_color="red")
st.plotly_chart(fig, width="stretch")
st.caption(f"{len(found)} anomalous point(s) at |z| > {z_limit}")

st.subheader("Recent alerts")
alerts = storage.recent_alerts()
st.dataframe(alerts if not alerts.empty else pd.DataFrame({"info": ["No alerts"]}),
             hide_index=True, width="stretch")
