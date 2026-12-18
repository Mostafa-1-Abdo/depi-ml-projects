from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import pydeck as pdk
import streamlit as st

# Ensure repository root is importable when launched via `streamlit run`
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from src.inference import DEPOT_COORDS
from src.serving.predictor import (
    get_e2e_report,
    inspect_serving_artifacts,
    predict_live_route,
    warmup_models,
)

st.set_page_config(
    page_title="OptiMile · Route Optimizer",
    page_icon="🚚",
    layout="wide",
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


@st.cache_resource(show_spinner="Loading Tier 1 / Tier 2 / Tier 3 models...")
def _cached_warmup() -> dict[str, Any]:
    return warmup_models()


def _fmt_mmss(seconds: float) -> str:
    total = max(int(round(seconds)), 0)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _build_map(itinerary: list[dict[str, Any]]) -> pdk.Deck:
    df = pd.DataFrame(itinerary)
    path_coords = [[row["lng"], row["lat"]] for row in itinerary]
    path_df = pd.DataFrame([{"name": "Optimized Route", "path": path_coords}])

    df["color"] = df["is_depot"].apply(lambda d: [220, 38, 38, 230] if d else [37, 99, 235, 220])
    df["radius"] = df["is_depot"].apply(lambda d: 180 if d else 130)
    df["label"] = df.apply(
        lambda r: "D" if r["is_depot"] else str(int(r["order"])),
        axis=1,
    )

    path_layer = pdk.Layer(
        "PathLayer",
        data=path_df,
        get_path="path",
        get_color=[16, 185, 129, 220],
        width_scale=10,
        width_min_pixels=4,
    )
    scatter_layer = pdk.Layer(
        "ScatterplotLayer",
        data=df,
        get_position="[lng, lat]",
        get_fill_color="color",
        get_radius="radius",
        radius_min_pixels=7,
        radius_max_pixels=18,
        pickable=True,
    )
    text_layer = pdk.Layer(
        "TextLayer",
        data=df,
        get_position="[lng, lat]",
        get_text="label",
        get_color=[255, 255, 255, 255],
        get_size=13,
        get_alignment_baseline="'center'",
    )

    view_state = pdk.ViewState(
        latitude=float(df["lat"].mean()),
        longitude=float(df["lng"].mean()),
        zoom=12.5,
        pitch=0,
    )

    return pdk.Deck(
        layers=[path_layer, scatter_layer, text_layer],
        initial_view_state=view_state,
        tooltip={
            "text": "#{order} · {stop_id}\nZone: {zone_id}\nETA: {eta_seconds:.0f}s | Service: {service_seconds:.0f}s"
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


# ---------------- Sidebar ----------------
with st.sidebar:
    st.title("🚚 OptiMile")
    st.caption("Tier 1 (Travel Time) → Tier 2 (CatBoost Dwell) → Tier 3 (PPO + 2-opt/Or-opt)")

    status = inspect_serving_artifacts()
    if status["ready"]:
        warmup = _cached_warmup()
        st.success(f"Models Ready · {warmup.get('tier2_model_class', 'Tier 2')}")
    else:
        st.error("Missing artifacts: " + ", ".join(status["missing"]))
        st.stop()

    station_codes = sorted(DEPOT_COORDS.keys())
    default_idx = station_codes.index("DLA3") if "DLA3" in station_codes else 0
    station = st.selectbox("Depot Station", station_codes, index=default_idx)
    depot_lat, depot_lng = DEPOT_COORDS[station]
    st.caption(f"Depot coords: `{depot_lat:.5f}, {depot_lng:.5f}`")

    seed = int(st.number_input("PPO Seed", min_value=0, max_value=99999, value=42, step=1))
    dep_time_str = st.text_input("Departure Time (HH:MM)", value="08:00")
    uploaded_csv = st.file_uploader("Upload Stops CSV (optional)", type=["csv"])

# ---------------- Main Tabs ----------------
tab_opt, tab_metrics = st.tabs(["Route Optimization", "E2E Evaluation Report"])

with tab_opt:
    st.header("Live Route Optimization")

    if uploaded_csv is not None:
        raw_df = pd.read_csv(uploaded_csv)
        missing_cols = [c for c in REQUIRED_COLS if c not in raw_df.columns]
        if missing_cols:
            st.error(f"CSV is missing required columns: {missing_cols}")
            st.stop()
        for opt_col, default_val in [
            ("zone_id", ""),
            ("has_time_window", False),
            ("tw_start_h", 0.0),
            ("tw_end_h", 0.0),
        ]:
            if opt_col not in raw_df.columns:
                raw_df[opt_col] = default_val
        initial_df = raw_df
    else:
        initial_df = DEFAULT_STOPS.copy()

    st.subheader("1. Stops Input")
    st.caption("Edit stops directly below or upload a CSV from the sidebar. The depot is prepended automatically.")
    edited_df = st.data_editor(
        initial_df,
        num_rows="dynamic",
        use_container_width=True,
        key="stops_editor",
    )

    if st.button("Optimize Route", type="primary", use_container_width=False):
        stops = _normalize_stops(edited_df)
        if not stops:
            st.warning("Add at least 1 valid delivery stop.")
        else:
            with st.spinner("Running Tier 1 → Tier 2 → Tier 3 inference..."):
                try:
                    result = predict_live_route(station=station, stops=stops, seed=seed)
                    st.session_state["last_result"] = result.to_dict()
                    st.session_state["last_dep_time"] = dep_time_str
                except Exception as exc:
                    st.error(f"Inference failed: {exc}")

    res = st.session_state.get("last_result")
    if res:
        st.divider()
        st.subheader("2. Optimization Summary")

        baselines = res["baselines"]
        save_input = baselines.get("saving_vs_input_pct")
        save_nn = baselines.get("saving_vs_nn_pct")

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Drive Time", f"{res['drive_time_minutes']:.1f} min")
        c2.metric("Service Time (Tier 2)", f"{res['service_time_minutes']:.1f} min")
        c3.metric("Total Route Time", f"{res['total_time_minutes']:.1f} min")
        c4.metric(
            "Saving vs Input Order",
            f"{save_input:.2f}%" if save_input is not None else "N/A",
            delta=f"{save_nn:.2f}% vs NN" if save_nn is not None else None,
        )

        st.markdown("**Optimized Order:** `" + " → ".join(res["ordered_stops"]) + "`")

        col_map, col_tbl = st.columns([1.05, 1.25])
        with col_map:
            st.subheader("Route Map")
            st.pydeck_chart(_build_map(res["itinerary"]), use_container_width=True)
            st.caption("Red = Depot · Blue = Delivery Stops (numbered by visit order)")

        with col_tbl:
            st.subheader("ETA / ETD Schedule")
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
                        "Order": item["order"],
                        "Stop ID": item["stop_id"],
                        "Zone": item["zone_id"] or "—",
                        "Leg Drive": _fmt_mmss(item["leg_drive_seconds"]),
                        "Service": _fmt_mmss(item["service_seconds"]),
                        "ETA": eta_clock,
                        "ETD": etd_clock,
                    }
                )
            sched_df = pd.DataFrame(rows)
            st.dataframe(sched_df, use_container_width=True, hide_index=True)

            st.download_button(
                "Download Schedule (CSV)",
                data=sched_df.to_csv(index=False).encode("utf-8"),
                file_name=f"optimile_{res['station']}_schedule.csv",
                mime="text/csv",
            )

with tab_metrics:
    st.header("Offline E2E Evaluation Report")
    try:
        report = get_e2e_report()
        hb = report.get("headline_benchmarks", {})
        primary = hb.get("primary_gain_pct")
        sanity = hb.get("e2e_sanity_check", {})

        m1, m2, m3 = st.columns(3)
        m1.metric("Primary Gain vs Driver", f"{primary:.2f}%" if primary is not None else "N/A")
        m2.metric(
            "Mean Cascading Gap",
            f"{sanity['gain_pct']:.2f}%" if sanity.get("gain_pct") is not None else "N/A",
        )
        m3.metric("Tier 3 Route Rows", report.get("artifacts_summary", {}).get("tier3_route_results_rows", "N/A"))

        route_metrics = report.get("artifacts_summary", {}).get("tier3_route_summary", {}).get("metrics", {})
        if route_metrics:
            st.subheader("Route-Level Averages")
            st.dataframe(
                pd.DataFrame([{"Metric": k, "Value": round(float(v), 4)} for k, v in route_metrics.items()]),
                use_container_width=True,
                hide_index=True,
            )
    except FileNotFoundError as exc:
        st.info(str(exc))