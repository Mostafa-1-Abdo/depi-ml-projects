from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import pydeck as pdk
import streamlit as st

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from src.inference import DEPOT_COORDS
from src.serving.predictor import (
    inspect_serving_artifacts,
    predict_live_route,
    warmup_models,
)

DEFAULT_SEED = 42

st.set_page_config(
    page_title="OptiMile",
    page_icon="🚚",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
      @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

      html, body, [class*="css"] {
        font-family: 'Inter', system-ui, -apple-system, sans-serif;
      }

      #MainMenu, footer {visibility: hidden;}
      header[data-testid="stHeader"] {background: transparent;}

      .block-container {
        padding-top: 1.4rem;
        padding-bottom: 2.2rem;
        max-width: 1360px;
      }

      section[data-testid="stSidebar"] {
        background: #0c111d;
        border-right: 1px solid rgba(148, 163, 184, 0.14);
      }

      .page-title {
        font-size: 1.45rem;
        font-weight: 700;
        color: #f8fafc;
        letter-spacing: -0.02em;
        margin: 0;
      }
      .page-sub {
        font-size: 0.88rem;
        color: #94a3b8;
        margin: 0.25rem 0 1.2rem 0;
      }

      .status-line {
        display: inline-flex;
        align-items: center;
        gap: 0.45rem;
        color: #6ee7b7;
        font-size: 0.8rem;
        font-weight: 600;
        margin: 0.25rem 0 0.9rem 0;
      }
      .status-dot {
        width: 7px;
        height: 7px;
        border-radius: 50%;
        background: #10b981;
      }

      .metric-box {
        background: #111827;
        border: 1px solid rgba(148, 163, 184, 0.14);
        border-radius: 12px;
        padding: 0.9rem 1.1rem;
      }
      .metric-label {
        font-size: 0.74rem;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: #94a3b8;
        font-weight: 600;
      }
      .metric-value {
        font-size: 1.55rem;
        font-weight: 700;
        color: #f8fafc;
        margin-top: 0.15rem;
      }
      .metric-note {
        font-size: 0.78rem;
        color: #64748b;
        margin-top: 0.1rem;
      }
      .metric-note-good {
        color: #34d399;
        font-weight: 500;
      }

      .section-heading {
        font-size: 0.92rem;
        font-weight: 600;
        color: #e2e8f0;
        margin: 1rem 0 0.5rem 0;
      }

      .bar-row { margin-bottom: 0.6rem; }
      .bar-meta {
        display: flex;
        justify-content: space-between;
        font-size: 0.8rem;
        color: #cbd5e1;
        margin-bottom: 0.2rem;
      }
      .bar-track {
        height: 7px;
        background: rgba(148, 163, 184, 0.14);
        border-radius: 999px;
        overflow: hidden;
      }
      .bar-fill { height: 100%; border-radius: 999px; }

      div[data-testid="stButton"] > button[kind="primary"] {
        background: #f8fafc;
        color: #0f172a;
        border: none;
        border-radius: 8px;
        font-weight: 600;
        padding: 0.5rem 1.2rem;
      }
      div[data-testid="stButton"] > button[kind="primary"]:hover {
        background: #e2e8f0;
      }
    </style>
    """,
    unsafe_allow_html=True,
)

DEFAULT_STOPS = pd.DataFrame(
    [
        {"stop_id": "S1", "lat": 34.015, "lng": -118.130, "packages": 2, "volume_cm3": 8000, "max_pkg_volume_cm3": 5000, "zone_id": "A-1.2B", "has_time_window": False, "tw_start_h": 0.0, "tw_end_h": 0.0},
        {"stop_id": "S2", "lat": 34.022, "lng": -118.155, "packages": 1, "volume_cm3": 3000, "max_pkg_volume_cm3": 3000, "zone_id": "A-1.2C", "has_time_window": False, "tw_start_h": 0.0, "tw_end_h": 0.0},
        {"stop_id": "S3", "lat": 34.009, "lng": -118.120, "packages": 4, "volume_cm3": 15000, "max_pkg_volume_cm3": 6000, "zone_id": "B-2.1A", "has_time_window": False, "tw_start_h": 0.0, "tw_end_h": 0.0},
        {"stop_id": "S4", "lat": 34.030, "lng": -118.140, "packages": 1, "volume_cm3": 2500, "max_pkg_volume_cm3": 2500, "zone_id": "B-2.1A", "has_time_window": False, "tw_start_h": 0.0, "tw_end_h": 0.0},
    ]
)

REQUIRED_COLS = ["stop_id", "lat", "lng", "packages", "volume_cm3", "max_pkg_volume_cm3"]


@st.cache_resource(show_spinner="Loading models...")
def _cached_warmup() -> dict[str, Any]:
    return warmup_models()


def _fmt_mmss(seconds: float) -> str:
    total = max(int(round(seconds)), 0)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _auto_zoom(df: pd.DataFrame) -> float:
    span = max(
        float(df["lat"].max() - df["lat"].min()),
        float(df["lng"].max() - df["lng"].min()),
        0.005,
    )
    if span > 0.35:
        return 9.6
    if span > 0.18:
        return 10.6
    if span > 0.08:
        return 11.6
    if span > 0.04:
        return 12.4
    return 13.2


def _build_map(itinerary: list[dict[str, Any]]) -> pdk.Deck:
    df = pd.DataFrame(itinerary)
    path_df = pd.DataFrame([{"path": [[row["lng"], row["lat"]] for row in itinerary]}])

    df["color"] = df["is_depot"].apply(lambda d: [239, 68, 68, 240] if d else [59, 130, 246, 235])
    df["radius"] = df["is_depot"].apply(lambda d: 180 if d else 135)
    df["label"] = df.apply(lambda r: "D" if r["is_depot"] else str(int(r["order"])), axis=1)

    path_layer = pdk.Layer(
        "PathLayer",
        data=path_df,
        get_path="path",
        get_color=[16, 185, 129, 235],
        width_scale=8,
        width_min_pixels=3,
    )
    scatter_layer = pdk.Layer(
        "ScatterplotLayer",
        data=df,
        get_position="[lng, lat]",
        get_fill_color="color",
        get_line_color=[248, 250, 252, 200],
        line_width_min_pixels=1.2,
        stroked=True,
        get_radius="radius",
        radius_min_pixels=8,
        radius_max_pixels=17,
        pickable=True,
    )
    text_layer = pdk.Layer(
        "TextLayer",
        data=df,
        get_position="[lng, lat]",
        get_text="label",
        get_color=[255, 255, 255, 255],
        get_size=12,
        get_alignment_baseline="'center'",
    )

    view_state = pdk.ViewState(
        latitude=float(df["lat"].mean()),
        longitude=float(df["lng"].mean()),
        zoom=_auto_zoom(df),
        pitch=0,
    )

    return pdk.Deck(
        map_style="https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json",
        layers=[path_layer, scatter_layer, text_layer],
        initial_view_state=view_state,
        tooltip={
            "html": "<b>#{order} · {stop_id}</b><br/>Zone: {zone_id}<br/>Drive: {leg_drive_seconds:.0f}s · Service: {service_seconds:.0f}s<br/>ETA: {eta_seconds:.0f}s",
            "style": {"backgroundColor": "#0f172a", "color": "#f8fafc", "border": "1px solid #334155"},
        },
    )


def _normalize_stops(df: pd.DataFrame) -> list[dict[str, Any]]:
    clean = df.dropna(subset=["stop_id", "lat", "lng"]).copy()
    stops: list[dict[str, Any]] = []
    for _, row in clean.iterrows():
        vol = float(row.get("volume_cm3", 1000.0) or 0.0)
        max_vol = float(row.get("max_pkg_volume_cm3", vol) or 0.0)
        if vol > 0 and max_vol > vol:
            max_vol = vol
        stops.append(
            {
                "stop_id": str(row["stop_id"]).strip(),
                "lat": float(row["lat"]),
                "lng": float(row["lng"]),
                "packages": float(row.get("packages", 1.0) or 0.0),
                "volume_cm3": vol,
                "max_pkg_volume_cm3": max_vol,
                "zone_id": "" if pd.isna(row.get("zone_id")) else str(row.get("zone_id", "")).strip(),
                "has_time_window": bool(row.get("has_time_window", False)),
                "tw_start_h": float(row.get("tw_start_h", 0.0) or 0.0),
                "tw_end_h": float(row.get("tw_end_h", 0.0) or 0.0),
            }
        )
    return stops


def _metric_card(label: str, value: str, note: str = "", highlight: bool = False) -> str:
    cls = "metric-note metric-note-good" if highlight else "metric-note"
    note_html = f'<div class="{cls}">{note}</div>' if note else ""
    return f"""
    <div class="metric-box">
      <div class="metric-label">{label}</div>
      <div class="metric-value">{value}</div>
      {note_html}
    </div>
    """


def _bar_row(label: str, seconds: float, max_seconds: float, color: str) -> str:
    pct = min(max((seconds / max_seconds) * 100.0, 2.0), 100.0) if max_seconds > 0 else 0.0
    return f"""
    <div class="bar-row">
      <div class="bar-meta">
        <span>{label}</span>
        <span><b>{seconds / 60.0:.1f} min</b> ({seconds:.0f}s)</span>
      </div>
      <div class="bar-track">
        <div class="bar-fill" style="width:{pct:.1f}%; background:{color};"></div>
      </div>
    </div>
    """


# ---------------- Sidebar ----------------
with st.sidebar:
    st.markdown("### OptiMile")
    st.caption("Last-Mile Route Optimization")

    status = inspect_serving_artifacts()
    if status["ready"]:
        warmup = _cached_warmup()
        t2_name = warmup.get("tier2_model_class", "CatBoostRegressor")
        st.markdown(
            f'<div class="status-line"><span class="status-dot"></span>Ready · {t2_name}</div>',
            unsafe_allow_html=True,
        )
    else:
        st.error("Missing artifacts: " + ", ".join(status["missing"]))
        st.stop()

    st.markdown("---")
    uploaded_csv = st.file_uploader("Upload Route CSV", type=["csv"])

    csv_station: str | None = None
    csv_dep_time: str | None = None
    initial_df = DEFAULT_STOPS.copy()

    if uploaded_csv is not None:
        raw_df = pd.read_csv(uploaded_csv)
        missing_cols = [c for c in REQUIRED_COLS if c not in raw_df.columns]
        if missing_cols:
            st.error(f"CSV missing columns: {missing_cols}")
            st.stop()

        if "station_code" in raw_df.columns:
            vals = raw_df["station_code"].dropna()
            if not vals.empty:
                candidate = str(vals.iloc[0]).strip().upper()
                if candidate in DEPOT_COORDS:
                    csv_station = candidate

        if "departure_time" in raw_df.columns:
            vals = raw_df["departure_time"].dropna()
            if not vals.empty:
                candidate = str(vals.iloc[0]).strip()[:5]
                if ":" in candidate:
                    csv_dep_time = candidate

        for opt_col, default_val in [
            ("zone_id", ""),
            ("has_time_window", False),
            ("tw_start_h", 0.0),
            ("tw_end_h", 0.0),
        ]:
            if opt_col not in raw_df.columns:
                raw_df[opt_col] = default_val

        # Keep table strictly stop-level
        display_cols = [
            "stop_id",
            "lat",
            "lng",
            "packages",
            "volume_cm3",
            "max_pkg_volume_cm3",
            "zone_id",
            "has_time_window",
            "tw_start_h",
            "tw_end_h",
        ]
        initial_df = raw_df[display_cols].copy()

    st.markdown("---")
    station_codes = sorted(DEPOT_COORDS.keys())
    default_station = csv_station if csv_station in station_codes else ("DLA3" if "DLA3" in station_codes else station_codes[0])
    station = st.selectbox(
        "Depot Station",
        station_codes,
        index=station_codes.index(default_station),
        help="Auto-filled from CSV if station_code is present.",
    )
    depot_lat, depot_lng = DEPOT_COORDS[station]
    st.caption(f"`{depot_lat:.5f}, {depot_lng:.5f}`")

    dep_time_str = st.text_input(
        "Departure Time (HH:MM)",
        value=csv_dep_time or "08:00",
        help="Auto-filled from CSV if departure_time is present.",
    )

# ---------------- Main Content ----------------
st.markdown('<p class="page-title">Route Optimization</p>', unsafe_allow_html=True)
st.markdown(
    '<p class="page-sub">Upload a route CSV or edit stops below. Depot station and departure time are read automatically when present in the CSV.</p>',
    unsafe_allow_html=True,
)

with st.expander("Stops Manifest", expanded=uploaded_csv is None):
    edited_df = st.data_editor(
        initial_df,
        num_rows="dynamic",
        use_container_width=True,
        key="stops_editor",
    )

run_col, meta_col = st.columns([1, 4])
with run_col:
    run_clicked = st.button("Optimize Route", type="primary", use_container_width=True)
with meta_col:
    st.caption(f"Depot **{station}** · Departure **{dep_time_str}** · Stops **{len(edited_df)}**")

if run_clicked:
    stops = _normalize_stops(edited_df)
    if not stops:
        st.warning("Add at least 1 valid delivery stop.")
    else:
        with st.spinner("Running Tier 1 → Tier 2 → Tier 3 inference..."):
            try:
                result = predict_live_route(station=station, stops=stops, seed=DEFAULT_SEED)
                st.session_state["last_result"] = result.to_dict()
                st.session_state["last_dep_time"] = dep_time_str
            except Exception as exc:
                st.error(f"Inference failed: {exc}")

res = st.session_state.get("last_result")
if res:
    st.markdown("<br>", unsafe_allow_html=True)
    baselines = res["baselines"]
    save_input = baselines.get("saving_vs_input_pct")
    save_nn = baselines.get("saving_vs_nn_pct")
    input_sec = float(baselines.get("input_order_drive_seconds") or res["drive_time_seconds"])
    nn_sec = float(baselines.get("nearest_neighbor_drive_seconds") or res["drive_time_seconds"])
    opt_sec = float(res["drive_time_seconds"])

    c1, c2, c3, c4 = st.columns(4)
    c1.markdown(_metric_card("Total Time", f"{res['total_time_minutes']:.1f} min", f"{res['stop_count']} nodes incl. depot"), unsafe_allow_html=True)
    c2.markdown(_metric_card("Drive Time", f"{res['drive_time_minutes']:.1f} min", f"{opt_sec:.0f} s"), unsafe_allow_html=True)
    c3.markdown(_metric_card("Service Time", f"{res['service_time_minutes']:.1f} min", f"{res['service_time_seconds']:.0f} s"), unsafe_allow_html=True)
    c4.markdown(
        _metric_card(
            "Saving vs Input",
            f"{save_input:.2f}%" if save_input is not None else "N/A",
            f"{save_nn:.2f}% vs Nearest Neighbor" if save_nn is not None else "",
            highlight=save_nn is not None,
        ),
        unsafe_allow_html=True,
    )

    col_map, col_tbl = st.columns([1.2, 1.0], gap="large")
    with col_map:
        st.markdown('<div class="section-heading">Optimized Route Map</div>', unsafe_allow_html=True)
        st.pydeck_chart(_build_map(res["itinerary"]), use_container_width=True)
        st.caption("Red = Depot · Blue = Stops (visit order)")

        st.markdown('<div class="section-heading">Drive-Time Benchmark</div>', unsafe_allow_html=True)
        max_s = max(input_sec, nn_sec, opt_sec, 1.0)
        st.markdown(
            _bar_row("Input Order", input_sec, max_s, "#64748b")
            + _bar_row("Nearest Neighbor", nn_sec, max_s, "#3b82f6")
            + _bar_row("OptiMile (PPO + 2-opt/Or-opt)", opt_sec, max_s, "#10b981"),
            unsafe_allow_html=True,
        )

    with col_tbl:
        st.markdown('<div class="section-heading">ETA / ETD Schedule</div>', unsafe_allow_html=True)
        try:
            base_dt = datetime.strptime(st.session_state.get("last_dep_time", "08:00"), "%H:%M")
        except ValueError:
            base_dt = datetime.strptime("08:00", "%H:%M")

        rows = []
        for item in res["itinerary"]:
            eta_clock = (base_dt + timedelta(seconds=item["eta_seconds"])).strftime("%H:%M:%S")
            etd_clock = (base_dt + timedelta(seconds=item["etd_seconds"])).strftime("%H:%M:%S")
            rows.append(
                {
                    "#": item["order"],
                    "Stop ID": item["stop_id"],
                    "Zone": item["zone_id"] or "—",
                    "Drive": _fmt_mmss(item["leg_drive_seconds"]),
                    "Service": _fmt_mmss(item["service_seconds"]),
                    "ETA": eta_clock,
                    "ETD": etd_clock,
                }
            )
        sched_df = pd.DataFrame(rows)
        st.dataframe(sched_df, use_container_width=True, hide_index=True, height=430)

        st.download_button(
            "Download Schedule (CSV)",
            data=sched_df.to_csv(index=False).encode("utf-8"),
            file_name=f"optimile_{res['station']}_schedule.csv",
            mime="text/csv",
            use_container_width=True,
        )