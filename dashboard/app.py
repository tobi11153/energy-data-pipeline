from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from energy_pipeline.dashboard_data import (
    DashboardDataError,
    load_dashboard_frames,
    load_dashboard_options,
    load_warehouse_summary,
)

DATABASE_PATH = Path(os.getenv("DUCKDB_PATH", "/opt/airflow/data/energy.duckdb"))
CATEGORY_COLORS = {
    "renewable": "#2dd4bf",
    "fossil": "#fb7185",
    "nuclear": "#a78bfa",
    "storage": "#38bdf8",
    "other": "#94a3b8",
}

st.set_page_config(
    page_title="U.S. Grid Pulse",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .status-pill {
        display: inline-block;
        padding: .35rem .7rem;
        border-radius: 999px;
        color: #5eead4;
        background: rgba(45, 212, 191, .12);
        border: 1px solid rgba(45, 212, 191, .4);
        font-size: .82rem;
        font-weight: 650;
    }
    .muted { color: #b6c2d1; font-size: .92rem; }
    h1, h2, h3 { letter-spacing: -0.02em; }
    </style>
    """,
    unsafe_allow_html=True,
)


def format_energy(megawatt_hours: float) -> str:
    if megawatt_hours >= 1_000_000:
        return f"{megawatt_hours / 1_000_000:,.2f} TWh"
    if megawatt_hours >= 1_000:
        return f"{megawatt_hours / 1_000:,.1f} GWh"
    return f"{megawatt_hours:,.0f} MWh"


@st.cache_data(ttl=30, show_spinner=False)
def options_for(path: str):
    return load_dashboard_options(Path(path))


@st.cache_data(ttl=30, show_spinner=False)
def summary_for(path: str):
    return load_warehouse_summary(Path(path))


@st.cache_data(ttl=30, show_spinner=False)
def frames_for(path: str, start: date, end: date, authorities: tuple[str, ...]):
    return load_dashboard_frames(Path(path), start, end, authorities)


st.markdown('<span class="status-pill">● MODELED WAREHOUSE ONLINE</span>', unsafe_allow_html=True)
st.title("U.S. Grid Pulse")
st.markdown(
    '<p class="muted">Hourly electricity generation, renewable mix, and data-lineage '
    "evidence from the EIA pipeline.</p>",
    unsafe_allow_html=True,
)

try:
    options = options_for(str(DATABASE_PATH))
    summary = summary_for(str(DATABASE_PATH))
except DashboardDataError as exc:
    st.error(str(exc))
    st.code("make demo", language="bash")
    st.caption(
        "This loads a bounded public EIA interval, builds the dbt marts, and starts the app."
    )
    st.stop()

with st.sidebar:
    st.header("Explore the grid")
    selected_dates = st.date_input(
        "Date range",
        value=(options.start_date, options.end_date),
        min_value=options.start_date,
        max_value=options.end_date,
    )
    if isinstance(selected_dates, tuple):
        if len(selected_dates) != 2:
            st.info("Choose an end date to complete the range.")
            st.stop()
        start_date, end_date = selected_dates
    else:
        start_date = end_date = selected_dates

    selected_authorities = st.multiselect(
        "Balancing authorities",
        options.authorities,
        default=list(options.authorities),
    )
    st.divider()
    st.caption("SOURCE")
    st.markdown("**EIA Hourly Electric Grid Monitor**")
    st.caption("WAREHOUSE")
    st.markdown("**DuckDB · dbt marts**")
    st.caption("SELECTED COVERAGE")
    st.markdown(f"**{start_date:%b %d, %Y} — {end_date:%b %d, %Y}**")

if not selected_authorities:
    st.warning("Select at least one balancing authority.")
    st.stop()

try:
    frames = frames_for(str(DATABASE_PATH), start_date, end_date, tuple(selected_authorities))
except (DashboardDataError, ValueError) as exc:
    st.warning(str(exc))
    st.stop()

daily = frames.daily
hourly = frames.hourly
total_generation = float(daily["total_generation_mwh"].sum())
renewable_generation = float(daily["renewable_generation_mwh"].sum())
renewable_share = 100 * renewable_generation / total_generation if total_generation else 0
hourly_totals = hourly.groupby("generation_hour", as_index=False)["generation_mwh"].sum()
peak_row = hourly_totals.loc[hourly_totals["generation_mwh"].idxmax()]

metrics = st.columns(4)
metrics[0].metric("Gross generation", format_energy(total_generation))
metrics[1].metric("Renewable generation", format_energy(renewable_generation))
metrics[2].metric("Renewable share", f"{renewable_share:.1f}%")
metrics[3].metric("Peak combined hour", format_energy(float(peak_row["generation_mwh"])))
metrics[3].caption(pd.Timestamp(peak_row["generation_hour"]).strftime("%b %d · %H:%M UTC"))

st.subheader("Generation mix")
mix = hourly.groupby(["generation_hour", "energy_category"], as_index=False)["generation_mwh"].sum()
category_domain = [name for name in CATEGORY_COLORS if name in mix["energy_category"].unique()]
mix_chart = (
    alt.Chart(mix)
    .mark_area(interpolate="monotone", opacity=0.9)
    .encode(
        x=alt.X("generation_hour:T", title=None, axis=alt.Axis(format="%b %d", grid=False)),
        y=alt.Y(
            "sum(generation_mwh):Q",
            title="Gross generation (MWh)",
            stack="zero",
            axis=alt.Axis(format="~s"),
        ),
        color=alt.Color(
            "energy_category:N",
            title="Energy category",
            scale=alt.Scale(
                domain=category_domain,
                range=[CATEGORY_COLORS[name] for name in category_domain],
            ),
            legend=alt.Legend(orient="top", direction="horizontal"),
        ),
        tooltip=[
            alt.Tooltip("generation_hour:T", title="Hour", format="%b %d, %H:%M UTC"),
            alt.Tooltip("energy_category:N", title="Category"),
            alt.Tooltip("sum(generation_mwh):Q", title="Generation", format=",.0f"),
        ],
    )
    .properties(height=340)
)
st.altair_chart(mix_chart, use_container_width=True)

left, right = st.columns((1.2, 1))
with left:
    st.subheader("Renewable share by authority")
    renewable_chart = (
        alt.Chart(daily)
        .mark_line(point=alt.OverlayMarkDef(size=55), strokeWidth=2.5)
        .encode(
            x=alt.X("generation_date:T", title=None, axis=alt.Axis(format="%b %d")),
            y=alt.Y(
                "renewable_share_pct:Q",
                title="Renewable share",
                scale=alt.Scale(domain=[0, 100]),
                axis=alt.Axis(format=".0f"),
            ),
            color=alt.Color("respondent:N", title="Authority"),
            tooltip=[
                alt.Tooltip("generation_date:T", title="Date", format="%b %d, %Y"),
                alt.Tooltip("respondent:N", title="Authority"),
                alt.Tooltip("renewable_share_pct:Q", title="Renewable share", format=".1f"),
            ],
        )
        .properties(height=290)
    )
    st.altair_chart(renewable_chart, use_container_width=True)

with right:
    st.subheader("Generation by authority")
    authority_totals = daily.groupby(["respondent", "respondent_name"], as_index=False)[
        "total_generation_mwh"
    ].sum()
    authority_chart = (
        alt.Chart(authority_totals)
        .mark_bar(cornerRadiusEnd=5, color="#38bdf8")
        .encode(
            x=alt.X("total_generation_mwh:Q", title="Gross generation (MWh)"),
            y=alt.Y("respondent:N", title=None, sort="-x"),
            tooltip=[
                alt.Tooltip("respondent_name:N", title="Authority"),
                alt.Tooltip("total_generation_mwh:Q", title="Generation", format=",.0f"),
            ],
        )
        .properties(height=290)
    )
    st.altair_chart(authority_chart, use_container_width=True)

st.subheader("Pipeline evidence")
st.caption(
    "These values come from the same warehouse tables as the charts; they are not "
    "hard-coded dashboard counters."
)
evidence = st.columns(5)
evidence[0].metric("Raw rows", f"{summary.raw_rows:,}")
evidence[1].metric("Modeled facts", f"{summary.fact_rows:,}")
evidence[2].metric("Raw manifests", f"{summary.manifest_count:,}")
evidence[3].metric("Authorities", f"{summary.authority_count:,}")
evidence[4].metric("Latest load", pd.Timestamp(summary.latest_loaded_at).strftime("%b %d · %H:%M"))

with st.expander("Inspect row-level lineage"):
    st.markdown(
        "Every fact retains its source manifest key, which points to the checksummed raw "
        "EIA response stored in S3/MinIO."
    )
    st.dataframe(
        frames.lineage,
        hide_index=True,
        use_container_width=True,
        column_config={
            "generation_mwh": st.column_config.NumberColumn("generation_mwh", format="%.0f"),
            "source_manifest_key": st.column_config.TextColumn(
                "source_manifest_key", width="large"
            ),
        },
    )

st.caption(
    f"Warehouse coverage: {summary.first_generation_date:%b %d, %Y} to "
    f"{summary.last_generation_date:%b %d, %Y} · Gross metrics clamp negative net-generation "
    "adjustments to zero; facts preserve source values."
)
