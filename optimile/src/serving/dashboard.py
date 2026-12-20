from __future__ import annotations

import base64
import hashlib
import html
import io
import logging
import math
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

os.environ.setdefault("OMP_NUM_THREADS", "1")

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


# ============================================================
# Page configuration
# ============================================================

st.set_page_config(
    page_title="OptiMile | Route Intelligence",
    page_icon="◈",
    layout="wide",
    initial_sidebar_state="expanded",
)

LOGGER = logging.getLogger("optimile.dashboard")

DEFAULT_SEED = 42

REQUIRED_COLS = [
    "stop_id",
    "lat",
    "lng",
    "packages",
    "volume_cm3",
    "max_pkg_volume_cm3",
]

EDITOR_COLS = [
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

DEFAULT_STOPS = pd.DataFrame(
    [
        {
            "stop_id": "S1",
            "lat": 34.015,
            "lng": -118.130,
            "packages": 2,
            "volume_cm3": 8000,
            "max_pkg_volume_cm3": 5000,
            "zone_id": "A-1.2B",
            "has_time_window": False,
            "tw_start_h": 0.0,
            "tw_end_h": 0.0,
        },
        {
            "stop_id": "S2",
            "lat": 34.022,
            "lng": -118.155,
            "packages": 1,
            "volume_cm3": 3000,
            "max_pkg_volume_cm3": 3000,
            "zone_id": "A-1.2C",
            "has_time_window": False,
            "tw_start_h": 0.0,
            "tw_end_h": 0.0,
        },
        {
            "stop_id": "S3",
            "lat": 34.009,
            "lng": -118.120,
            "packages": 4,
            "volume_cm3": 15000,
            "max_pkg_volume_cm3": 6000,
            "zone_id": "B-2.1A",
            "has_time_window": False,
            "tw_start_h": 0.0,
            "tw_end_h": 0.0,
        },
        {
            "stop_id": "S4",
            "lat": 34.030,
            "lng": -118.140,
            "packages": 1,
            "volume_cm3": 2500,
            "max_pkg_volume_cm3": 2500,
            "zone_id": "B-2.1A",
            "has_time_window": False,
            "tw_start_h": 0.0,
            "tw_end_h": 0.0,
        },
    ]
)


# ============================================================
# Visual system
# ============================================================

st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600&family=Sora:wght@500;600;700&display=swap');

    :root {
        --ink: #060b13;
        --navy: #0a1322;
        --panel: #0d182a;
        --panel-2: #112038;
        --line: rgba(125, 155, 195, .14);
        --line-strong: rgba(125, 155, 195, .26);
        --text: #e8eef7;
        --muted: #93a4ba;
        --faint: #687c95;
        --emerald: #2fd6a1;
        --cyan: #4cc9f0;
        --steel: #5c84bf;
        --slate: #6e7f96;
        --periwinkle: #9aa8ff;
        --amber: #f2b35e;
        --danger: #f27a7a;
        --display: 'Sora', 'IBM Plex Sans', system-ui, sans-serif;
        --body: 'IBM Plex Sans', system-ui, -apple-system, 'Segoe UI', sans-serif;
        color-scheme: dark;
    }

    html, body, .stApp, .stApp p, .stApp label, .stApp li,
    .stApp input, .stApp textarea, .stApp button, .stApp [data-baseweb] {
        font-family: var(--body);
    }

    .stApp {
        color: var(--text);
        background:
            radial-gradient(900px 420px at 86% -90px, rgba(47, 214, 161, .085), transparent 70%),
            var(--ink);
    }

    #MainMenu, footer, .stDeployButton, [data-testid="stDeployButton"] {
        visibility: hidden;
        display: none;
    }

    header[data-testid="stHeader"] {
        background: transparent;
    }

    .block-container {
        max-width: 1600px;
        padding: 2.6rem 2.2rem 3.5rem;
    }

    ::selection {
        background: rgba(47, 214, 161, .3);
    }

    section[data-testid="stSidebar"] {
        background: var(--navy);
        border-right: 1px solid var(--line);
    }

    [data-testid="stSidebarUserContent"] {
        padding-top: .5rem;
    }

    .stApp .brand {
        display: flex;
        flex-direction: column;
        justify-content: center;
        padding: .08rem 0 .08rem 12px;
        border-left: 3px solid var(--emerald);
        margin-bottom: .35rem;
    }

    .stApp .brand-name {
        font-family: var(--display);
        font-size: 1.18rem;
        font-weight: 700;
        letter-spacing: -.03em;
        line-height: 1.1;
    }

    .stApp .brand-sub {
        color: var(--faint);
        font-size: .76rem;
        margin-top: 3px;
    }

    .stApp .step {
        display: flex;
        align-items: center;
        gap: 10px;
        margin: .95rem 0 .45rem;
    }

    .stApp .step-n {
        width: 21px;
        height: 21px;
        flex: none;
        display: grid;
        place-items: center;
        border: 1px solid var(--line-strong);
        border-radius: 50%;
        color: var(--muted);
        font-size: .7rem;
        font-weight: 600;
    }

    .stApp .step-t {
        font-size: .84rem;
        font-weight: 600;
    }

    .stApp .import-note {
        display: flex;
        align-items: center;
        gap: 8px;
        margin-top: .5rem;
        color: #7fe6c3;
        font-size: .78rem;
    }

    .stApp .import-note:before {
        content: "";
        width: 6px;
        height: 6px;
        border-radius: 50%;
        background: var(--emerald);
    }

    .stApp .side-rule {
        height: 1px;
        background: var(--line);
        margin: .95rem 0 .75rem;
    }

    .stApp .side-note {
        color: var(--faint);
        font-size: .76rem;
        line-height: 1.55;
        margin-top: .6rem;
    }

    [data-testid="stWidgetLabel"] p {
        color: var(--muted);
        font-size: .78rem;
        font-weight: 500;
    }

    div[data-baseweb="input"],
    div[data-baseweb="base-input"],
    div[data-baseweb="select"] > div {
        background: var(--panel-2) !important;
        border-color: var(--line) !important;
        border-radius: 9px !important;
    }

    div[data-baseweb="input"] input {
        color: var(--text);
    }

    div[data-baseweb="select"] * {
        color: var(--text);
    }

    div[data-baseweb="input"]:focus-within,
    div[data-baseweb="select"] > div:focus-within {
        border-color: rgba(47, 214, 161, .65) !important;
        box-shadow: 0 0 0 1px rgba(47, 214, 161, .3);
    }

    div[data-baseweb="popover"] ul[role="listbox"],
    div[data-baseweb="popover"] div[data-baseweb="menu"] {
        background: #0f1c31;
        border: 1px solid var(--line-strong);
    }

    [data-testid="stCaptionContainer"] {
        color: var(--faint);
    }

    .stButton > button,
    .stDownloadButton > button {
        min-height: 2.55rem;
        border-radius: 9px;
        font-size: .85rem;
        font-weight: 600;
        transition: background .15s ease, border-color .15s ease, color .15s ease;
        white-space: nowrap;
    }

    .stButton > button[kind="primary"],
    button[data-testid="stBaseButton-primary"],
    button[data-testid="baseButton-primary"] {
        color: #04150f !important;
        background-color: var(--emerald) !important;
        border: 1px solid var(--emerald) !important;
        box-shadow: 0 2px 12px rgba(47, 214, 161, .22);
    }

    .stButton > button[kind="primary"] p,
    button[data-testid="stBaseButton-primary"] p,
    button[data-testid="baseButton-primary"] p,
    .stButton > button[kind="primary"] span,
    button[data-testid="stBaseButton-primary"] span,
    button[data-testid="baseButton-primary"] span {
        color: #04150f !important;
        font-weight: 700 !important;
    }

    .stButton > button[kind="primary"]:hover,
    button[data-testid="stBaseButton-primary"]:hover,
    button[data-testid="baseButton-primary"]:hover {
        background-color: #55e3b6 !important;
        border-color: #55e3b6 !important;
        color: #04150f !important;
    }

    .stButton > button[kind="primary"]:disabled,
    button[data-testid="stBaseButton-primary"]:disabled,
    button[data-testid="baseButton-primary"]:disabled {
        opacity: .45 !important;
        cursor: not-allowed !important;
    }

    .stButton > button[kind="secondary"],
    button[data-testid="stBaseButton-secondary"],
    .stDownloadButton > button {
        color: var(--text);
        background: transparent;
        border: 1px solid var(--line-strong);
    }

    .stButton > button[kind="secondary"]:hover,
    button[data-testid="stBaseButton-secondary"]:hover,
    .stDownloadButton > button:hover {
        color: #ffffff;
        background: rgba(47, 214, 161, .07);
        border-color: rgba(47, 214, 161, .6);
    }

    .stApp button:focus-visible {
        outline: 2px solid var(--emerald);
        outline-offset: 2px;
    }

    [data-testid="stFileUploaderDropzone"],
    div[data-testid="stFileUploader"] section {
        background: var(--panel-2);
        border: 1px dashed var(--line-strong);
        border-radius: 11px;
        padding: .7rem .85rem;
    }

    div[data-testid="stDataEditor"],
    div[data-testid="stDataFrame"] {
        border: 1px solid var(--line);
        border-radius: 12px;
        overflow: hidden;
    }

    [data-testid="stDeckGlJsonChart"] {
        border: 1px solid var(--line);
        border-radius: 14px;
        overflow: hidden;
    }

    div[data-testid="stAlert"] {
        border-radius: 10px;
    }

    .stTabs [data-baseweb="tab-list"] {
        gap: 1.7rem;
        border-bottom: 1px solid var(--line);
    }

    .stTabs [data-baseweb="tab"] {
        padding: .6rem 0;
        background: transparent;
        color: var(--muted);
        font-size: .86rem;
        font-weight: 500;
    }

    .stTabs [aria-selected="true"] {
        color: var(--text) !important;
        font-weight: 600;
    }

    .stTabs [data-baseweb="tab-highlight"] {
        background: var(--emerald);
        height: 2px;
    }

    .stTabs [data-baseweb="tab-border"] {
        background: transparent;
    }

    .stApp .page-title {
        font-family: var(--display);
        font-size: 1.6rem;
        font-weight: 600;
        letter-spacing: -.03em;
        line-height: 1.2;
    }

    .stApp .page-sub {
        color: var(--muted);
        font-size: .9rem;
        margin-top: .35rem;
    }

    .stApp .meta-row {
        display: flex;
        flex-wrap: wrap;
        gap: .35rem 1.6rem;
        margin-top: .6rem;
        font-size: .86rem;
    }

    .stApp .meta-item {
        display: inline-flex;
        align-items: baseline;
        gap: .45rem;
        font-variant-numeric: tabular-nums;
    }

    .stApp .meta-k {
        color: var(--faint);
        font-size: .78rem;
    }

    .stApp .kpi-band {
        display: grid;
        grid-template-columns: 1.4fr 1fr 1fr 1fr;
        margin: .9rem 0 1.1rem;
        border: 1px solid var(--line);
        border-radius: 14px;
        background: var(--panel);
        overflow: hidden;
    }

    .stApp .kpi {
        position: relative;
        padding: 1rem 1.3rem 1.05rem;
    }

    .stApp .kpi + .kpi {
        border-left: 1px solid var(--line);
    }

    .stApp .kpi-label {
        color: var(--muted);
        font-size: .8rem;
        font-weight: 500;
    }

    .stApp .kpi-value {
        margin-top: .45rem;
        font-family: var(--display);
        font-size: 1.7rem;
        font-weight: 600;
        letter-spacing: -.03em;
        line-height: 1.15;
        font-variant-numeric: tabular-nums;
    }

    .stApp .kpi-note {
        margin-top: .35rem;
        color: var(--faint);
        font-size: .77rem;
    }

    .stApp .kpi.hero {
        background: rgba(47, 214, 161, .055);
    }

    .stApp .kpi.hero:before {
        content: "";
        position: absolute;
        left: 0;
        top: 0;
        bottom: 0;
        width: 3px;
        background: var(--emerald);
    }

    .stApp .kpi.hero .kpi-value {
        font-size: 2.15rem;
        color: var(--emerald);
    }

    .stApp .kpi.hero.is-warn .kpi-value {
        color: var(--amber);
    }

    .stApp .kpi.hero.is-warn:before {
        background: var(--amber);
    }

    .stApp .kpi.hero.is-flat .kpi-value {
        color: var(--text);
    }

    .stApp .kpi.hero.is-flat:before {
        background: var(--slate);
    }

    .stApp .v-cyan {
        color: #8fe0f7;
    }

    .stApp .v-violet {
        color: #bcc6ff;
    }

    .stApp .map-title {
        font-family: var(--display);
        font-size: 1rem;
        font-weight: 600;
        letter-spacing: -.02em;
    }

    .stApp .map-sub {
        color: var(--faint);
        font-size: .78rem;
        margin-top: .2rem;
    }

    .stApp .map-legend {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: .4rem 1.25rem;
        margin-top: .65rem;
        color: var(--muted);
        font-size: .78rem;
    }

    .stApp .legend-item {
        display: inline-flex;
        align-items: center;
        gap: .45rem;
    }

    .stApp .legend-dot {
        width: 9px;
        height: 9px;
        border-radius: 50%;
    }

    .stApp .legend-line {
        width: 18px;
        height: 3px;
        border-radius: 2px;
    }

    .stApp .legend-hint {
        margin-left: auto;
        color: var(--faint);
    }

    .stApp .panel {
        padding: 1.05rem 1.2rem 1.15rem;
        border: 1px solid var(--line);
        border-radius: 14px;
        background: var(--panel);
    }

    .stApp .panel-title {
        font-family: var(--display);
        font-size: .96rem;
        font-weight: 600;
        letter-spacing: -.02em;
    }

    .stApp .panel-sub {
        margin: .25rem 0 .55rem;
        color: var(--faint);
        font-size: .78rem;
        line-height: 1.5;
    }

    .stApp .bar-row {
        margin: .85rem 0;
    }

    .stApp .bar-meta {
        display: flex;
        justify-content: space-between;
        gap: 1rem;
        margin-bottom: .4rem;
        color: var(--muted);
        font-size: .82rem;
    }

    .stApp .bar-row.is-opt .bar-label {
        color: var(--text);
        font-weight: 600;
    }

    .stApp .bar-time {
        color: var(--text);
        font-variant-numeric: tabular-nums;
    }

    .stApp .bar-sec {
        margin-left: .35rem;
        color: var(--faint);
        font-size: .74rem;
    }

    .stApp .bar-track {
        height: 8px;
        border-radius: 99px;
        background: rgba(125, 155, 195, .12);
        overflow: hidden;
    }

    .stApp .bar-fill {
        height: 100%;
        border-radius: 99px;
    }

    .stApp .bar-fill.opt {
        box-shadow: 0 0 14px rgba(47, 214, 161, .4);
    }

    .stApp .delta-grid {
        display: grid;
        grid-template-columns: 1fr 1fr;
        gap: .8rem;
        margin-top: 1.05rem;
        padding-top: .95rem;
        border-top: 1px solid var(--line);
    }

    .stApp .delta-v {
        font-family: var(--display);
        font-size: 1.3rem;
        font-weight: 600;
        letter-spacing: -.03em;
        font-variant-numeric: tabular-nums;
    }

    .stApp .delta-l {
        margin-top: .2rem;
        color: var(--faint);
        font-size: .75rem;
        line-height: 1.4;
    }

    .stApp .is-good {
        color: var(--emerald);
    }

    .stApp .is-warn {
        color: var(--amber);
    }

    .stApp .tl {
        max-height: 292px;
        margin-right: -.5rem;
        padding-right: .5rem;
        overflow-y: auto;
        scrollbar-width: thin;
        scrollbar-color: rgba(125, 155, 195, .3) transparent;
    }

    .stApp .tl-row {
        position: relative;
        display: grid;
        grid-template-columns: 30px 1fr auto;
        gap: .7rem;
        align-items: center;
        padding: .4rem 0;
    }

    .stApp .tl-row:not(:last-child):after {
        content: "";
        position: absolute;
        left: 14.5px;
        top: calc(50% + 12px);
        height: calc(100% - 24px);
        width: 1px;
        background: var(--line-strong);
    }

    .stApp .tl-mark {
        position: relative;
        z-index: 1;
        width: 24px;
        height: 24px;
        display: grid;
        place-items: center;
        border: 1.5px solid var(--cyan);
        border-radius: 50%;
        background: var(--panel);
        color: var(--cyan);
        font-size: .7rem;
        font-weight: 600;
    }

    .stApp .tl-mark.depot {
        border-color: var(--amber);
        color: var(--amber);
    }

    .stApp .tl-mark.last {
        border-color: var(--emerald);
        background: var(--emerald);
        color: #04150f;
    }

    .stApp .tl-id {
        font-size: .86rem;
        font-weight: 600;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
    }

    .stApp .tl-zone {
        color: var(--faint);
        font-size: .74rem;
    }

    .stApp .tl-time {
        text-align: right;
        font-size: .86rem;
        font-variant-numeric: tabular-nums;
    }

    .stApp .tl-leg {
        text-align: right;
        color: var(--faint);
        font-size: .72rem;
        font-variant-numeric: tabular-nums;
    }

    .stApp .tl-more {
        padding: .6rem 0 .2rem 40px;
        color: var(--faint);
        font-size: .76rem;
    }

    .stApp .empty {
        display: grid;
        grid-template-columns: minmax(0, 1.05fr) minmax(0, 1fr);
        gap: 2.2rem;
        align-items: center;
        padding: 1.7rem 2.1rem;
        border: 1px solid var(--line);
        border-radius: 16px;
        background: var(--panel);
        overflow: hidden;
    }

    .stApp .empty-title {
        font-family: var(--display);
        font-size: 1.3rem;
        font-weight: 600;
        letter-spacing: -.03em;
    }

    .stApp .empty-text {
        max-width: 46ch;
        margin: .55rem 0 1.25rem;
        color: var(--muted);
        font-size: .9rem;
        line-height: 1.65;
    }

    .stApp .ready-row {
        display: flex;
        flex-wrap: wrap;
        gap: .8rem 2rem;
    }

    .stApp .ready-v {
        font-family: var(--display);
        font-size: 1.1rem;
        font-weight: 600;
        font-variant-numeric: tabular-nums;
    }

    .stApp .ready-l {
        margin-top: .15rem;
        color: var(--faint);
        font-size: .76rem;
    }

    .stApp .empty-art {
        display: flex;
        align-items: center;
        justify-content: center;
        min-width: 0;
        width: 100%;
    }

    .stApp .empty-art svg {
        display: block;
        width: 100%;
        height: auto;
        max-height: 200px;
    }

    .stApp .empty-art img {
        display: block;
        width: 100%;
        height: auto;
        max-height: 280px;
        object-fit: contain;
    }

    .stApp .notice {
        display: flex;
        gap: .6rem;
        align-items: flex-start;
        margin-bottom: 1.1rem;
        padding: .65rem .85rem;
        border: 1px solid rgba(242, 179, 94, .3);
        border-radius: 10px;
        background: rgba(242, 179, 94, .07);
        color: #f3d3a2;
        font-size: .82rem;
        line-height: 1.5;
    }

    .stApp .sec-head {
        display: flex;
        justify-content: space-between;
        align-items: baseline;
        gap: 1rem;
        margin: 1.8rem 0 .3rem;
    }

    .stApp .sec-title {
        font-family: var(--display);
        font-size: 1rem;
        font-weight: 600;
        letter-spacing: -.02em;
    }

    .stApp .sec-meta {
        color: var(--faint);
        font-size: .8rem;
        font-variant-numeric: tabular-nums;
    }

    .stApp .sec-sub {
        margin-bottom: .8rem;
        color: var(--faint);
        font-size: .8rem;
    }

    .stApp .notes {
        display: grid;
        grid-template-columns: 1fr 1fr;
        gap: 2.4rem;
        padding: .6rem 0 .2rem;
    }

    .stApp .notes h4 {
        margin: 0 0 .6rem;
        font-family: var(--display);
        font-size: .92rem;
        font-weight: 600;
    }

    .stApp .notes p {
        margin: 0 0 .85rem;
        color: var(--muted);
        font-size: .84rem;
        line-height: 1.6;
    }

    .stApp .notes p b {
        color: var(--text);
        font-weight: 600;
    }

    .stApp .notes ul {
        margin: 0;
        padding-left: 1.1rem;
        color: var(--muted);
        font-size: .84rem;
        line-height: 1.85;
    }

    @media (max-width: 1000px) {
        .stApp .kpi-band {
            grid-template-columns: 1fr 1fr;
        }

        .stApp .kpi:nth-child(3) {
            border-left: 0;
        }

        .stApp .kpi:nth-child(n+3) {
            border-top: 1px solid var(--line);
        }

        .stApp .empty,
        .stApp .notes {
            grid-template-columns: 1fr;
        }

        .stApp .empty-art {
            display: none;
        }
    }

    @media (max-width: 768px) {
        .block-container {
            padding: 2.2rem 1rem 3rem;
        }

        .stApp .page-title {
            font-size: 1.4rem;
        }

        .stApp .legend-hint {
            margin-left: 0;
        }
    }

    @media (prefers-reduced-motion: reduce) {
        .stApp * {
            transition: none !important;
        }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_resource(show_spinner="Downloading model artifacts...")
def _ensure_artifacts() -> None:
    from src.serving.app import download_missing_artifacts

    download_missing_artifacts()


@st.cache_resource(show_spinner="Preparing route services...")
def _cached_warmup() -> dict[str, Any]:
    return warmup_models()


def _parse_bool(value: Any) -> bool:
    if value is None:
        return False

    try:
        if pd.isna(value):
            return False
    except (TypeError, ValueError):
        pass

    if isinstance(value, bool):
        return value

    if isinstance(value, (int, float)):
        return bool(value)

    normalized = str(value).strip().lower()

    if normalized in {"true", "1", "yes", "y", "t"}:
        return True
    if normalized in {"false", "0", "no", "n", "f", "", "none", "nan"}:
        return False

    raise ValueError(f"Invalid boolean value: {value!r}")


def _parse_hhmm(raw: str, *, allow_seconds: bool = False) -> str | None:
    parts = raw.strip().split(":")
    if allow_seconds:
        if len(parts) not in (2, 3):
            return None
    elif len(parts) != 2:
        return None

    try:
        hour = int(parts[0])
        minute = int(parts[1])
        if len(parts) == 3:
            second = int(parts[2])
            if not (0 <= second <= 59):
                return None
        candidate = f"{hour:02d}:{minute:02d}"
        datetime.strptime(candidate, "%H:%M")
        return candidate
    except ValueError:
        return None


def _fmt_mmss(seconds: float) -> str:
    total = max(int(round(float(seconds))), 0)
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)

    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def _fmt_duration(seconds: float) -> str:
    total = max(int(round(float(seconds))), 0)
    if total < 60:
        return f"{total}s"

    total_minutes = int(round(total / 60.0))
    hours, minutes = divmod(total_minutes, 60)

    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes} min"


def _mercator_y(latitude: float) -> float:
    latitude = max(min(latitude, 85.051129), -85.051129)
    sin_lat = math.sin(math.radians(latitude))
    return 0.5 - (
        math.log((1.0 + sin_lat) / (1.0 - sin_lat)) / (4.0 * math.pi)
    )


def _inv_mercator_y(y: float) -> float:
    y = max(min(y, 1.0), 0.0)
    return math.degrees(
        2.0 * math.atan(math.exp((0.5 - y) * 2.0 * math.pi)) - math.pi / 2.0
    )


def _fit_route_view(
    df: pd.DataFrame,
    viewport_width: float = 640.0,
    viewport_height: float = 580.0,
    padding_px: float = 56.0,
    tile_size: float = 512.0,
) -> tuple[float, float, float]:
    """
    Calculate (center_lat, center_lng, zoom) fitting all coordinates
    using Deck.gl / MapLibre's 512px Web Mercator world plane.
    """
    if df.empty:
        return 0.0, 0.0, 12.0

    min_lat = float(df["lat"].min())
    max_lat = float(df["lat"].max())
    min_lng = float(df["lng"].min())
    max_lng = float(df["lng"].max())

    y_top = _mercator_y(max_lat)
    y_bot = _mercator_y(min_lat)
    center_lat = _inv_mercator_y((y_top + y_bot) / 2.0)
    center_lng = (min_lng + max_lng) / 2.0

    if min_lat == max_lat and min_lng == max_lng:
        return center_lat, center_lng, 15.0

    x_span = max((max_lng - min_lng) / 360.0, 1e-9)
    y_span = max(abs(y_bot - y_top), 1e-9)

    avail_w = max(viewport_width - 2.0 * padding_px, 64.0)
    avail_h = max(viewport_height - 2.0 * padding_px, 64.0)

    zoom_x = math.log2(avail_w / (tile_size * x_span))
    zoom_y = math.log2(avail_h / (tile_size * y_span))

    zoom = max(1.5, min(zoom_x, zoom_y, 16.5))
    return center_lat, center_lng, zoom


def _csv_safe(value: Any) -> Any:
    if isinstance(value, str) and value and value[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def _normalize_stops(df: pd.DataFrame) -> list[dict[str, Any]]:
    """
    Convert the editable manifest into the serving input format.

    Time-window values are model features, not optimization constraints.
    Their ordering is therefore not validated as a feasibility condition.
    """
    clean = df.copy().dropna(how="all")

    if clean.empty:
        return []

    missing = [column for column in REQUIRED_COLS if column not in clean.columns]
    if missing:
        raise ValueError(f"Missing required columns: {missing}")

    clean = clean.dropna(subset=["stop_id", "lat", "lng"])

    stops: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for row_number, (_, row) in enumerate(clean.iterrows(), start=1):
        stop_id = str(row["stop_id"]).strip()

        if not stop_id:
            raise ValueError(f"Row {row_number}: Stop ID cannot be empty.")
        if stop_id in seen_ids:
            raise ValueError(f"Duplicate Stop ID: {stop_id}")
        seen_ids.add(stop_id)

        try:
            lat = float(row["lat"])
            lng = float(row["lng"])
            packages = float(row.get("packages", 1.0))
            volume = float(row.get("volume_cm3", 1000.0))
            max_volume = float(row.get("max_pkg_volume_cm3", volume))
            has_tw = _parse_bool(row.get("has_time_window", False))

            raw_tw_start = row.get("tw_start_h", 0.0)
            raw_tw_end = row.get("tw_end_h", 0.0)
            if not has_tw and (raw_tw_start is None or pd.isna(raw_tw_start)):
                tw_start = 0.0
            else:
                tw_start = float(raw_tw_start)
            if not has_tw and (raw_tw_end is None or pd.isna(raw_tw_end)):
                tw_end = 0.0
            else:
                tw_end = float(raw_tw_end)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"Row {row_number}: Invalid numeric or boolean value. {exc}"
            ) from exc

        numeric_values = [
            lat, lng, packages, volume, max_volume, tw_start, tw_end
        ]

        if not all(pd.notna(value) and math.isfinite(value) for value in numeric_values):
            raise ValueError(
                f"Row {row_number}: Numeric fields must contain finite values."
            )

        if not -90 <= lat <= 90:
            raise ValueError(f"Row {row_number}: Invalid latitude.")
        if not -180 <= lng <= 180:
            raise ValueError(f"Row {row_number}: Invalid longitude.")
        if packages < 0 or volume < 0 or max_volume < 0:
            raise ValueError(
                f"Row {row_number}: Package count and volumes cannot be negative."
            )

        if volume > 0:
            max_volume = min(max_volume, volume)

        zone = row.get("zone_id", "")
        zone = "" if pd.isna(zone) else str(zone).strip()

        stops.append(
            {
                "stop_id": stop_id,
                "lat": lat,
                "lng": lng,
                "packages": packages,
                "volume_cm3": volume,
                "max_pkg_volume_cm3": max_volume,
                "zone_id": zone,
                "has_time_window": has_tw,
                "tw_start_h": tw_start,
                "tw_end_h": tw_end,
            }
        )

    return stops


# ============================================================
# Presentation helpers
# ============================================================

MAP_STYLE = "https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json"
ROUTE_RGB = [47, 214, 161]
DEPOT_RGB = [242, 179, 94]
STOP_RGB = [92, 170, 250]

TIMELINE_LIMIT = 250

ANIMATED_LOGO_PATH = _REPO_ROOT / "assets" / "logo.gif"

EMPTY_ART = (
    '<svg viewBox="0 0 480 190" role="img" aria-label="Illustration of a route from a depot through three stops">'
    '<g stroke="rgba(125,155,195,.10)" stroke-width="1">'
    '<path d="M0 38H480M0 95H480M0 152H480M80 0V190M200 0V190M320 0V190M440 0V190"/>'
    "</g>"
    '<path d="M40 140C110 140 120 62 190 70S280 150 330 100S410 42 450 60" '
    'fill="none" stroke="rgba(47,214,161,.18)" stroke-width="14" stroke-linecap="round"/>'
    '<path d="M40 140C110 140 120 62 190 70S280 150 330 100S410 42 450 60" '
    'fill="none" stroke="#2fd6a1" stroke-width="3" stroke-linecap="round" stroke-dasharray="1 9"/>'
    '<circle cx="40" cy="140" r="15" fill="rgba(242,179,94,.14)"/>'
    '<circle cx="40" cy="140" r="8" fill="#f2b35e"/>'
    '<g fill="#0d182a" stroke="#4cc9f0" stroke-width="3">'
    '<circle cx="190" cy="70" r="7"/><circle cx="330" cy="100" r="7"/>'
    "</g>"
    '<circle cx="450" cy="60" r="8" fill="#2fd6a1"/>'
    "</svg>"
)


@st.cache_data(show_spinner=False)
def _load_logo_b64(path_str: str, mtime_ns: int) -> str:
    del mtime_ns  # Used strictly to invalidate cache when the file changes.
    return base64.b64encode(Path(path_str).read_bytes()).decode("ascii")


def _get_animated_logo_html() -> str:
    """Load and cache the animated OptiMile GIF for the landing page."""
    try:
        if not ANIMATED_LOGO_PATH.is_file():
            LOGGER.warning(
                "OptiMile animated logo not found: %s",
                ANIMATED_LOGO_PATH,
            )
            return EMPTY_ART

        mtime_ns = ANIMATED_LOGO_PATH.stat().st_mtime_ns
        encoded_logo = _load_logo_b64(str(ANIMATED_LOGO_PATH), mtime_ns)

        return (
            f'<img src="data:image/gif;base64,{encoded_logo}" '
            'alt="OptiMile animated logo" '
            'style="display:block;width:100%;height:auto;'
            'max-height:280px;object-fit:contain;">'
        )

    except OSError:
        LOGGER.exception("Unable to load OptiMile animated logo.")
        return EMPTY_ART


def _h(markup: str) -> str:
    """
    Flatten HTML to a single line so Markdown never treats indented
    or blank-line-separated markup as code.
    """
    return " ".join(line.strip() for line in markup.splitlines() if line.strip())


def _num(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if not pd.notna(number) or not math.isfinite(number):
        return default
    return number


def _clean_text(value: Any) -> str:
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value).strip()


def _step(number: int, title: str) -> str:
    return _h(
        f"""
        <div class="step">
            <span class="step-n">{number}</span>
            <span class="step-t">{html.escape(title)}</span>
        </div>
        """
    )


def _base_datetime() -> datetime:
    """Departure time of the active plan, as a datetime anchor."""
    parsed = _parse_hhmm(str(st.session_state.get("last_dep_time", "08:00")))
    return datetime.strptime(parsed or "08:00", "%H:%M")


def _inject_fullscreen_css() -> None:
    st.markdown(
        """
        <style>
        section[data-testid="stSidebar"],
        header[data-testid="stHeader"],
        [data-testid="collapsedControl"],
        [data-testid="stSidebarCollapsedControl"] {
            display: none !important;
        }

        .block-container {
            max-width: 100vw !important;
            height: 100vh !important;
            max-height: 100vh !important;
            padding: 0.65rem 1rem 0.35rem !important;
            overflow: hidden !important;
        }

        .stApp div[data-testid="stVerticalBlock"] {
            gap: 0.5rem;
        }

        [data-testid="stDataEditor"],
        [data-testid="stDataFrame"],
        [data-testid="stCaptionContainer"],
        div[class*="st-key-stops_editor_"],
        div:has(> [data-testid="stDataEditor"]),
        div:has(> [data-testid="stDataFrame"]),
        [data-testid="stElementContainer"]:has([data-testid="stDataEditor"]),
        [data-testid="stElementContainer"]:has([data-testid="stCaptionContainer"]),
        [data-testid="stLayoutWrapper"]:has([data-testid="stDataEditor"]) {
            position: fixed !important;
            left: -99999px !important;
            top: -99999px !important;
            width: 0 !important;
            height: 0 !important;
            min-height: 0 !important;
            max-height: 0 !important;
            margin: 0 !important;
            padding: 0 !important;
            overflow: hidden !important;
            opacity: 0 !important;
            visibility: hidden !important;
            pointer-events: none !important;
        }

        [data-testid="stDeckGlJsonChart"] {
            height: calc(100vh - 135px) !important;
            min-height: 420px !important;
        }

        [data-testid="stDeckGlJsonChart"] > div {
            height: 100% !important;
        }

        .stApp .map-legend {
            position: relative;
            z-index: 5;
            margin-top: 0.45rem;
            padding-bottom: 0.25rem;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _build_map(
    itinerary: list[dict[str, Any]],
    base_dt: datetime | None = None,
    focus_mode: str = "all",
    focus_order: int | None = None,
    fit_nonce: int = 0,
    is_fullscreen: bool = False,
) -> pdk.Deck:
    df = pd.DataFrame(itinerary).copy()

    if df.empty:
        raise ValueError("No route points are available to display.")

    required_map_cols = {"lat", "lng", "is_depot", "order", "stop_id"}
    missing = required_map_cols.difference(df.columns)
    if missing:
        raise ValueError(f"Route map data is missing fields: {sorted(missing)}")

    df["lat"] = pd.to_numeric(df["lat"], errors="coerce")
    df["lng"] = pd.to_numeric(df["lng"], errors="coerce")
    df = df.dropna(subset=["lat", "lng"]).copy()

    if df.empty:
        raise ValueError("No valid coordinates are available to display.")

    df = df.sort_values("order").reset_index(drop=True)
    df["is_depot_bool"] = df["is_depot"].apply(_parse_bool)

    delivery_indices = df.index[~df["is_depot_bool"]]
    last_delivery_idx = (
        int(delivery_indices[-1]) if len(delivery_indices) > 0 else None
    )

    colors: list[list[int]] = []
    radii: list[int] = []
    labels: list[str] = []
    for idx, row in df.iterrows():
        is_depot = bool(row["is_depot_bool"])
        is_last = last_delivery_idx is not None and idx == last_delivery_idx
        if is_depot:
            colors.append(DEPOT_RGB + [255])
            radii.append(235)
            labels.append("D")
        elif is_last:
            colors.append(ROUTE_RGB + [255])
            radii.append(185)
            labels.append(str(int(_num(row["order"]))))
        else:
            colors.append(STOP_RGB + [250])
            radii.append(155)
            labels.append(str(int(_num(row["order"]))))

    df["color"] = colors
    df["radius"] = radii
    df["label"] = labels

    tip_title, tip_zone, tip_time, tip_leg = [], [], [], []
    for idx, row in df.iterrows():
        is_depot = bool(row["is_depot_bool"])
        is_last = last_delivery_idx is not None and idx == last_delivery_idx
        stop_id = html.escape(_clean_text(row["stop_id"]))
        zone = html.escape(_clean_text(row.get("zone_id")))

        if is_depot:
            tip_title.append(f"Depot {stop_id}")
            tip_zone.append("Starting depot")
        else:
            suffix = " · Final stop" if is_last else ""
            tip_title.append(f"Stop {int(_num(row['order']))} · {stop_id}{suffix}")
            tip_zone.append(f"Zone {zone}" if zone else "No zone assigned")

        if base_dt is not None and "eta_seconds" in df.columns:
            eta = _clock_time(base_dt, _num(row.get("eta_seconds")))
            etd = _clock_time(base_dt, _num(row.get("etd_seconds")))
            tip_time.append(
                f"Departs {etd}"
                if is_depot
                else f"Arrive {eta} · Depart {etd}"
            )
        else:
            tip_time.append("")

        if is_depot:
            tip_leg.append("Route start")
        else:
            drive = _fmt_mmss(_num(row.get("leg_drive_seconds")))
            service = _fmt_mmss(_num(row.get("service_seconds")))
            tip_leg.append(f"Drive {drive} · Service {service}")

    df["tip_title"] = tip_title
    df["tip_zone"] = tip_zone
    df["tip_time"] = tip_time
    df["tip_leg"] = tip_leg

    path_df = pd.DataFrame(
        [
            {
                "path": [
                    [float(row["lng"]), float(row["lat"])]
                    for _, row in df.iterrows()
                ]
            }
        ]
    )

    layers = [
        pdk.Layer(
            "PathLayer",
            data=path_df,
            get_path="path",
            get_color=ROUTE_RGB + [42],
            width_scale=7,
            width_min_pixels=11,
            cap_rounded=True,
            joint_rounded=True,
        ),
        pdk.Layer(
            "PathLayer",
            data=path_df,
            get_path="path",
            get_color=ROUTE_RGB + [240],
            width_scale=7,
            width_min_pixels=3.5,
            cap_rounded=True,
            joint_rounded=True,
        ),
        pdk.Layer(
            "ScatterplotLayer",
            data=df,
            get_position="[lng, lat]",
            get_fill_color="color",
            get_line_color=[10, 19, 34, 255],
            line_width_min_pixels=2,
            stroked=True,
            get_radius="radius",
            radius_min_pixels=9,
            radius_max_pixels=22,
            pickable=True,
        ),
    ]

    focus_df = (
        df[df["order"] == focus_order]
        if focus_mode == "single" and focus_order is not None
        else df.iloc[0:0]
    )

    if not focus_df.empty:
        layers.append(
            pdk.Layer(
                "ScatterplotLayer",
                data=focus_df,
                get_position="[lng, lat]",
                get_line_color=[255, 255, 255, 255],
                stroked=True,
                filled=False,
                line_width_min_pixels=3,
                get_radius="radius",
                radius_min_pixels=17,
                radius_max_pixels=30,
                pickable=False,
            )
        )

    layers.append(
        pdk.Layer(
            "TextLayer",
            data=df,
            get_position="[lng, lat]",
            get_text="label",
            get_color=[6, 12, 22, 255],
            get_size=13,
            get_alignment_baseline="'center'",
            get_pixel_offset=[0, 0],
            pickable=False,
        )
    )

    vw = 1260.0 if is_fullscreen else 640.0
    vh = 640.0 if is_fullscreen else 580.0
    pad = 64.0 if is_fullscreen else 56.0

    stops_only_df = df[~df["is_depot_bool"]]
    fit_df = (
        stops_only_df
        if focus_mode == "stops" and not stops_only_df.empty
        else df
    )

    route_center_lat, route_center_lng, route_zoom = _fit_route_view(
        fit_df,
        viewport_width=vw,
        viewport_height=vh,
        padding_px=pad,
    )

    if not focus_df.empty:
        center_lat = float(focus_df.iloc[0]["lat"])
        center_lng = float(focus_df.iloc[0]["lng"])
        zoom = min(max(route_zoom + 2.2, 14.0), 16.5)
    else:
        center_lat = route_center_lat
        center_lng = route_center_lng
        zoom = route_zoom
        center_lat += (fit_nonce % 2) * 1e-5
        zoom += (fit_nonce % 2) * 1e-4

    view_state = pdk.ViewState(
        latitude=center_lat,
        longitude=center_lng,
        zoom=zoom,
        pitch=0,
        bearing=0,
    )

    return pdk.Deck(
        map_style=MAP_STYLE,
        layers=layers,
        initial_view_state=view_state,
        tooltip={
            "html": (
                "<div style='font-weight:600;margin-bottom:2px'>{tip_title}</div>"
                "<div style='opacity:.75'>{tip_zone}</div>"
                "<div style='margin-top:7px'>{tip_time}</div>"
                "<div style='opacity:.75'>{tip_leg}</div>"
            ),
            "style": {
                "backgroundColor": "#0c1626",
                "color": "#e8eef7",
                "border": "1px solid rgba(125,155,195,.3)",
                "borderRadius": "10px",
                "padding": "10px 12px",
                "fontSize": "12px",
                "lineHeight": "1.4",
                "fontFamily": "IBM Plex Sans, system-ui, sans-serif",
            },
        },
    )


def _delta_class(value: Any) -> str:
    if value is None:
        return "is-flat"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "is-flat"
    if not pd.notna(number):
        return "is-flat"
    if number > 0:
        return "is-good"
    if number < 0:
        return "is-warn"
    return "is-flat"


def _kpi_band(
    save_input: Any,
    input_sec: float,
    opt_sec: float,
    total_sec: float,
    service_sec: float,
) -> str:
    saved_sec = input_sec - opt_sec
    if save_input is not None and saved_sec >= 30:
        hero_note = f"{_fmt_duration(saved_sec)} less driving than the input order"
    else:
        hero_note = "Compared with the input order"

    hero_class = _delta_class(save_input).replace("is-good", "")

    return _h(
        f"""
        <div class="kpi-band">
            <div class="kpi hero {hero_class}">
                <div class="kpi-label">Driving-time reduction</div>
                <div class="kpi-value">{html.escape(_safe_percent(save_input))}</div>
                <div class="kpi-note">{html.escape(hero_note)}</div>
            </div>
            <div class="kpi">
                <div class="kpi-label">Total duration</div>
                <div class="kpi-value">{html.escape(_fmt_duration(total_sec))}</div>
                <div class="kpi-note">Driving plus estimated service</div>
            </div>
            <div class="kpi">
                <div class="kpi-label">Driving</div>
                <div class="kpi-value v-cyan">{html.escape(_fmt_duration(opt_sec))}</div>
                <div class="kpi-note">{opt_sec:,.0f} seconds</div>
            </div>
            <div class="kpi">
                <div class="kpi-label">Service</div>
                <div class="kpi-value v-violet">{html.escape(_fmt_duration(service_sec))}</div>
                <div class="kpi-note">{service_sec:,.0f} seconds</div>
            </div>
        </div>
        """
    )


def _benchmark_row(
    label: str,
    seconds: float,
    max_seconds: float,
    color: str,
    emphasized: bool = False,
) -> str:
    seconds = max(float(seconds), 0.0)
    percentage = (
        min(max(seconds / max_seconds * 100, 1), 100)
        if max_seconds > 0
        else 0
    )
    row_class = "bar-row is-opt" if emphasized else "bar-row"
    fill_class = "bar-fill opt" if emphasized else "bar-fill"

    return _h(
        f"""
        <div class="{row_class}">
            <div class="bar-meta">
                <span class="bar-label">{html.escape(label)}</span>
                <span class="bar-time">{_fmt_duration(seconds)}<span class="bar-sec">{seconds:,.0f}s</span></span>
            </div>
            <div class="bar-track">
                <div class="{fill_class}" style="width:{percentage:.1f}%;background:{color};"></div>
            </div>
        </div>
        """
    )


def _impact_panel(
    input_sec: float,
    nn_sec: float,
    opt_sec: float,
    save_input: Any,
    save_nn: Any,
) -> str:
    max_seconds = max(input_sec, nn_sec, opt_sec, 1.0)

    bars = (
        _benchmark_row("Original input order", input_sec, max_seconds, "#6e7f96")
        + _benchmark_row("Nearest-neighbor order", nn_sec, max_seconds, "#5c84bf")
        + _benchmark_row(
            "Optimized route",
            opt_sec,
            max_seconds,
            "#2fd6a1",
            emphasized=True,
        )
    )

    return _h(
        f"""
        <div class="panel">
            <div class="panel-title">Driving time, before and after</div>
            <div class="panel-sub">The optimized route against two reference sequences.</div>
            {bars}
            <div class="delta-grid">
                <div>
                    <div class="delta-v {_delta_class(save_input)}">{html.escape(_safe_percent(save_input))}</div>
                    <div class="delta-l">reduction vs. input order</div>
                </div>
                <div>
                    <div class="delta-v {_delta_class(save_nn)}">{html.escape(_safe_percent(save_nn))}</div>
                    <div class="delta-l">reduction vs. nearest neighbor</div>
                </div>
            </div>
        </div>
        """
    )


def _timeline_panel(
    itinerary: list[dict[str, Any]],
    base_dt: datetime,
    limit: int = TIMELINE_LIMIT,
) -> str:
    rows = []
    total = len(itinerary)

    for index, item in enumerate(itinerary[:limit]):
        is_depot = bool(item.get("is_depot"))
        is_last = index == total - 1 and not is_depot

        marker_class = (
            "tl-mark depot"
            if is_depot
            else "tl-mark last"
            if is_last
            else "tl-mark"
        )
        marker_text = "D" if is_depot else str(int(_num(item.get("order"))))
        stop_id = html.escape(_clean_text(item.get("stop_id")))
        zone = (
            "Starting depot"
            if is_depot
            else html.escape(_clean_text(item.get("zone_id"))) or "No zone"
        )

        eta = _clock_time(base_dt, _num(item.get("eta_seconds")))
        if is_depot:
            clock = _clock_time(base_dt, _num(item.get("etd_seconds")))
            sub = "Departure"
        else:
            clock = eta
            sub = f"+{_fmt_mmss(_num(item.get('leg_drive_seconds')))} drive"

        rows.append(
            f"""
            <div class="tl-row">
                <span class="{marker_class}">{marker_text}</span>
                <div>
                    <div class="tl-id">{stop_id}</div>
                    <div class="tl-zone">{zone}</div>
                </div>
                <div>
                    <div class="tl-time">{clock}</div>
                    <div class="tl-leg">{sub}</div>
                </div>
            </div>
            """
        )

    if total > limit:
        rows.append(
            f'<div class="tl-more">Showing the first {limit:,} of {total:,} points. '
            "The full sequence is in the schedule below.</div>"
        )

    return _h(
        f"""
        <div class="panel">
            <div class="panel-title">Stop sequence</div>
            <div class="panel-sub">Estimated arrival at each point on the route.</div>
            <div class="tl">{"".join(rows)}</div>
        </div>
        """
    )


def _meta_row(items: list[tuple[str, str]]) -> str:
    cells = "".join(
        f'<span class="meta-item"><span class="meta-k">{html.escape(key)}</span>'
        f"{html.escape(value)}</span>"
        for key, value in items
    )
    return f'<div class="meta-row">{cells}</div>'


def _empty_state(
    station: str,
    departure_time: str,
    stop_count: int,
    inputs_changed: bool = False,
) -> None:
    notice = (
        '<div class="notice">Your inputs changed, so the previous route was cleared. '
        "Optimize again to plan with the updated stops or starting depot.</div>"
        if inputs_changed
        else ""
    )

    st.markdown(
        _h(
            f"""
            <div class="empty">
                <div>
                    {notice}
                    <div class="empty-title">No route planned yet</div>
                    <div class="empty-text">
                        Check the delivery stops below, then select Optimize route
                        in the sidebar. You will get an ordered stop sequence, an
                        estimated schedule, and a comparison against simpler orderings.
                    </div>
                    <div class="ready-row">
                        <div><div class="ready-v">{stop_count:,}</div><div class="ready-l">stops in manifest</div></div>
                        <div><div class="ready-v">{html.escape(station)}</div><div class="ready-l">starting depot</div></div>
                        <div><div class="ready-v">{html.escape(departure_time or "—")}</div><div class="ready-l">departure time</div></div>
                    </div>
                </div>
                <div class="empty-art">{_get_animated_logo_html()}</div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )


def _fit_route() -> None:
    """Callback for Fit route: reset single-stop focus and re-fit bounds."""
    st.session_state["map_generation"] = (
        st.session_state.get("map_generation", 0) + 1
    )
    st.session_state["fit_nonce"] = (
        st.session_state.get("fit_nonce", 0) + 1
    )


def _toggle_fullscreen() -> None:
    """Callback to expand/collapse the map to fill the entire viewport."""
    st.session_state["map_fullscreen"] = not bool(
        st.session_state.get("map_fullscreen", False)
    )
    st.session_state["fit_nonce"] = (
        st.session_state.get("fit_nonce", 0) + 1
    )


def _clear_results() -> None:
    """Callback for the Clear route results button."""
    _clear_result_state()
    st.session_state["map_generation"] = (
        st.session_state.get("map_generation", 0) + 1
    )
    st.session_state["fit_nonce"] = (
        st.session_state.get("fit_nonce", 0) + 1
    )
    st.session_state["inputs_changed"] = False


def _render_map_section(
    itinerary: list[dict[str, Any]],
    station_name: str,
    delivery_count: int,
    base_dt: datetime,
    is_fullscreen: bool,
) -> None:
    col_ratios = (
        [2.4, 1.85, 0.95, 1.15] if is_fullscreen else [1.8, 1.45, 0.9, 1.05]
    )
    title_col, focus_col, fit_col, fs_col = st.columns(col_ratios, gap="small")

    focus_labels = ["Entire route"]
    focus_targets: dict[str, tuple[str, int | None]] = {
        "Entire route": ("all", None)
    }

    has_deliveries = any(not _parse_bool(item.get("is_depot")) for item in itinerary)
    if has_deliveries:
        focus_labels.append("Delivery stops only")
        focus_targets["Delivery stops only"] = ("stops", None)

    for item in itinerary:
        try:
            order_value = int(_num(item.get("order")))
        except (TypeError, ValueError):
            continue

        stop_label = _clean_text(item.get("stop_id"))
        label = (
            f"Depot · {stop_label}"
            if _parse_bool(item.get("is_depot"))
            else f"Stop {order_value} · {stop_label}"
        )

        if label in focus_targets:
            continue

        focus_labels.append(label)
        focus_targets[label] = ("single", order_value)

    with title_col:
        st.markdown(
            _h(
                f"""
                <div class="map-title">Route map</div>
                <div class="map-sub">{delivery_count:,} deliveries from {html.escape(station_name)}</div>
                """
            ),
            unsafe_allow_html=True,
        )

    with focus_col:
        focus_choice = st.selectbox(
            "Map focus",
            focus_labels,
            key=f"map_focus_{st.session_state['map_generation']}",
            label_visibility="collapsed",
            help=(
                "Fit all points, fit delivery stops only (ignoring a distant depot), "
                "or zoom to one stop."
            ),
        )

    with fit_col:
        st.button(
            "Fit route",
            key="fit_route_button",
            use_container_width=True,
            on_click=_fit_route,
            help="Fit all route coordinates cleanly inside the map viewport.",
        )

    with fs_col:
        st.button(
            "⤡ Exit" if is_fullscreen else "⤢ Fullscreen",
            key="fullscreen_map_button",
            use_container_width=True,
            on_click=_toggle_fullscreen,
            help=(
                "Exit fullscreen map view."
                if is_fullscreen
                else "Expand the map to fill the entire screen."
            ),
        )

    focus_mode, focus_order = focus_targets.get(focus_choice, ("all", None))
    map_slot = st.empty()

    try:
        fit_nonce = int(st.session_state.get("fit_nonce", 0))
        route_map = _build_map(
            itinerary,
            base_dt,
            focus_mode=focus_mode,
            focus_order=focus_order,
            fit_nonce=fit_nonce,
            is_fullscreen=is_fullscreen,
        )

        chart_height = 760 if is_fullscreen else 580
        order_tag = "all" if focus_order is None else str(focus_order)
        view_tag = "fs" if is_fullscreen else "std"

        map_slot.pydeck_chart(
            route_map,
            use_container_width=True,
            height=chart_height,
            key=(
                f"optimile_route_map_{st.session_state['map_generation']}"
                f"_{fit_nonce}_{view_tag}_{focus_mode}_{order_tag}"
            ),
        )

    except Exception:
        LOGGER.exception("Unable to render route map.")
        st.warning(
            "The route is ready, but the map could not be displayed. "
            "The route details and schedule are still available below."
        )

    st.markdown(
        _h(
            """
            <div class="map-legend">
                <span class="legend-item"><span class="legend-dot" style="background:#f2b35e;"></span>Starting depot</span>
                <span class="legend-item"><span class="legend-dot" style="background:#5caafa;"></span>Delivery stop</span>
                <span class="legend-item"><span class="legend-dot" style="background:#2fd6a1;"></span>Final stop</span>
                <span class="legend-item"><span class="legend-line" style="background:#2fd6a1;"></span>Optimized route</span>
                <span class="legend-hint">Drag to pan, scroll to zoom, hover for stop details</span>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )


def _input_signature(df: pd.DataFrame, station: str) -> str:
    cols = [col for col in EDITOR_COLS if col in df.columns]
    clean_df = df[cols].dropna(how="all").reset_index(drop=True)
    payload = (
        f"{station}\n"
        + clean_df.to_json(orient="records", date_format="iso", default_handler=str)
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _clock_time(base: datetime, seconds: float) -> str:
    return (base + timedelta(seconds=float(seconds))).strftime("%H:%M")


def _safe_percent(value: Any) -> str:
    if value is None:
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if not pd.notna(number) or not math.isfinite(number):
        return "—"
    return f"{number:.1f}%"


def _clear_result_state() -> None:
    for key in (
        "last_result",
        "last_dep_time",
        "last_input_signature",
    ):
        st.session_state.pop(key, None)
    st.session_state["map_fullscreen"] = False


# ============================================================
# Session state
# ============================================================

if "map_generation" not in st.session_state:
    st.session_state["map_generation"] = 0
if "fit_nonce" not in st.session_state:
    st.session_state["fit_nonce"] = 0
if "map_fullscreen" not in st.session_state:
    st.session_state["map_fullscreen"] = False


# ============================================================
# Sidebar — route setup
# ============================================================

with st.sidebar:
    st.markdown(
        _h(
            """
            <div class="brand">
                <div class="brand-name">OptiMile</div>
                <div class="brand-sub">Route intelligence</div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )

    try:
        try:
            for key in ("HF_ARTIFACTS_REPO", "HF_TOKEN", "WARMUP_ON_STARTUP"):
                if key not in os.environ and key in st.secrets:
                    os.environ[key] = str(st.secrets[key])
        except Exception:
            pass

        _ensure_artifacts()

        artifact_status = inspect_serving_artifacts()
        if not artifact_status.get("ready", False):
            LOGGER.error(
                "Serving artifacts are not ready: %s",
                artifact_status.get("missing", []),
            )
            st.error(
                "Route planning is temporarily unavailable. "
                "Please contact the application administrator."
            )
            st.stop()

        if os.environ.get("WARMUP_ON_STARTUP", "false").lower() in ("1", "true", "yes"):
            warmup = _cached_warmup()
            if not warmup.get("warmed", True):
                LOGGER.error("Serving warmup did not complete.")
                st.error(
                    "Route planning could not be initialized. "
                    "Please restart the application or contact the administrator."
                )
                st.stop()

    except Exception:
        LOGGER.exception("OptiMile initialization failed.")
        st.error(
            "The route-planning service could not be initialized. "
            "Please try again later."
        )
        st.stop()

    st.markdown(_step(1, "Delivery manifest"), unsafe_allow_html=True)

    uploaded_csv = st.file_uploader(
        "Import CSV file",
        type=["csv"],
        help=(
            "Required columns: stop_id, lat, lng, packages, "
            "volume_cm3, max_pkg_volume_cm3."
        ),
    )

    initial_df = DEFAULT_STOPS.copy()
    csv_station = None
    csv_departure_time = None
    upload_token = "default"
    csv_valid = True

    if uploaded_csv is not None:
        try:
            csv_bytes = uploaded_csv.getvalue()
            upload_token = hashlib.sha256(csv_bytes).hexdigest()[:12]
            raw_df = pd.read_csv(io.BytesIO(csv_bytes))

            missing = [
                column for column in REQUIRED_COLS
                if column not in raw_df.columns
            ]
            if missing:
                csv_valid = False
                st.error(f"CSV is missing required columns: {', '.join(missing)}")
            else:
                if "station_code" in raw_df.columns:
                    station_values = raw_df["station_code"].dropna()
                    if not station_values.empty:
                        candidate = str(station_values.iloc[0]).strip().upper()
                        if candidate in DEPOT_COORDS:
                            csv_station = candidate

                if "departure_time" in raw_df.columns:
                    time_values = raw_df["departure_time"].dropna()
                    if not time_values.empty:
                        parsed_time = _parse_hhmm(
                            str(time_values.iloc[0]),
                            allow_seconds=True,
                        )
                        if parsed_time is not None:
                            csv_departure_time = parsed_time
                        else:
                            st.warning(
                                "The CSV departure time is invalid. "
                                "The default time will be used."
                            )

                optional_defaults = {
                    "zone_id": "",
                    "has_time_window": False,
                    "tw_start_h": 0.0,
                    "tw_end_h": 0.0,
                }

                for column, default_value in optional_defaults.items():
                    if column not in raw_df.columns:
                        raw_df[column] = default_value

                raw_df["has_time_window"] = raw_df["has_time_window"].apply(
                    _parse_bool
                )

                for txt_col in ("stop_id", "zone_id"):
                    raw_df[txt_col] = (
                        raw_df[txt_col].fillna("").astype(str).str.strip()
                    )

                for num_col in (
                    "lat",
                    "lng",
                    "packages",
                    "volume_cm3",
                    "max_pkg_volume_cm3",
                    "tw_start_h",
                    "tw_end_h",
                ):
                    raw_df[num_col] = pd.to_numeric(
                        raw_df[num_col],
                        errors="coerce",
                    )

                for tw_col in ("tw_start_h", "tw_end_h"):
                    raw_df.loc[~raw_df["has_time_window"], tw_col] = raw_df.loc[
                        ~raw_df["has_time_window"], tw_col
                    ].fillna(0.0)

                initial_df = raw_df[EDITOR_COLS].copy()
                st.markdown(
                    f'<div class="import-note">{len(initial_df):,} delivery rows imported</div>',
                    unsafe_allow_html=True,
                )

        except Exception as exc:
            csv_valid = False
            LOGGER.exception("CSV import failed.")
            st.error(f"Could not read this CSV file: {exc}")

    st.markdown(_step(2, "Depot and departure"), unsafe_allow_html=True)

    station_codes = sorted(DEPOT_COORDS.keys())

    default_station = (
        csv_station
        if csv_station in station_codes
        else "DLA3"
        if "DLA3" in station_codes
        else station_codes[0]
    )

    station = st.selectbox(
        "Starting depot",
        station_codes,
        index=station_codes.index(default_station),
        key=f"station_{upload_token}",
    )

    depot_lat, depot_lng = DEPOT_COORDS[station]
    st.caption(f"Depot coordinates · {depot_lat:.5f}, {depot_lng:.5f}")

    departure_raw = st.text_input(
        "Departure time",
        value=csv_departure_time or "08:00",
        key=f"departure_{upload_token}",
        help="Used to calculate the displayed ETA and ETD clock times.",
    )

    parsed_departure = _parse_hhmm(departure_raw, allow_seconds=False)
    if parsed_departure is not None:
        departure_time = parsed_departure
        departure_valid = True
    else:
        departure_time = departure_raw.strip()
        departure_valid = False
        st.error("Enter departure time in HH:MM format.")

    st.markdown('<div class="side-rule"></div>', unsafe_allow_html=True)

    run_clicked = st.button(
        "Optimize route",
        type="primary",
        use_container_width=True,
        disabled=not (departure_valid and csv_valid),
        key="optimize_route",
    )

    st.markdown(
        '<div class="side-note">Plans an open route that starts at the '
        "selected depot and ends at the last delivery.</div>",
        unsafe_allow_html=True,
    )


# ============================================================
# Main layout
# ============================================================

results_area = st.container()
manifest_area = st.container()


# ============================================================
# Manifest editor (always mounted so edits survive fullscreen)
# ============================================================

is_fs_preview = bool(
    st.session_state.get("map_fullscreen", False)
    and st.session_state.get("last_result")
)

with manifest_area:
    manifest_head = st.empty()

    edited_df = st.data_editor(
        initial_df,
        num_rows="dynamic",
        use_container_width=True,
        hide_index=True,
        key=f"stops_editor_{upload_token}",
        column_config={
            "stop_id": st.column_config.TextColumn(
                "Stop ID",
                help="A unique identifier for this delivery stop.",
            ),
            "lat": st.column_config.NumberColumn(
                "Latitude",
                format="%.6f",
            ),
            "lng": st.column_config.NumberColumn(
                "Longitude",
                format="%.6f",
            ),
            "packages": st.column_config.NumberColumn(
                "Packages",
                min_value=0,
                step=1,
            ),
            "volume_cm3": st.column_config.NumberColumn(
                "Total volume (cm³)",
                min_value=0,
            ),
            "max_pkg_volume_cm3": st.column_config.NumberColumn(
                "Max package volume (cm³)",
                min_value=0,
            ),
            "zone_id": st.column_config.TextColumn("Zone"),
            "has_time_window": st.column_config.CheckboxColumn(
                "Has time window",
            ),
            "tw_start_h": st.column_config.NumberColumn(
                "Window start (h)",
                format="%.2f",
            ),
            "tw_end_h": st.column_config.NumberColumn(
                "Window end (h)",
                format="%.2f",
            ),
        },
    )

    if not is_fs_preview:
        st.caption(
            "Time-window values are used as model features. "
            "They are not enforced as route feasibility constraints."
        )

try:
    ready_stops = len(edited_df.dropna(how="all"))
except Exception:
    ready_stops = len(edited_df)

if not is_fs_preview:
    manifest_head.markdown(
        _h(
            f"""
            <div class="sec-head">
                <div class="sec-title">Delivery manifest</div>
                <div class="sec-meta">{ready_stops:,} stops</div>
            </div>
            <div class="sec-sub">Edit stops directly, add rows, or replace them by importing a CSV.</div>
            """
        ),
        unsafe_allow_html=True,
    )


# ============================================================
# Run optimization
# ============================================================

try:
    current_signature = _input_signature(edited_df, station)
except Exception:
    current_signature = None

previous_signature = st.session_state.get("last_input_signature")

if (
    previous_signature is not None
    and current_signature is not None
    and current_signature != previous_signature
):
    _clear_result_state()
    st.session_state["inputs_changed"] = True
elif st.session_state.get("last_result") and departure_valid:
    st.session_state["last_dep_time"] = departure_time

if run_clicked:
    with results_area:
        try:
            stops = _normalize_stops(edited_df)

            if not stops:
                st.warning("Add at least one valid delivery stop before optimizing.")
            else:
                with st.spinner("Optimizing the delivery sequence..."):
                    result = predict_live_route(
                        station=station,
                        stops=stops,
                        seed=DEFAULT_SEED,
                    )

                st.session_state["last_result"] = result.to_dict()
                st.session_state["last_dep_time"] = departure_time
                st.session_state["last_input_signature"] = current_signature
                st.session_state["map_generation"] += 1
                st.session_state["fit_nonce"] += 1
                st.session_state["map_fullscreen"] = False
                st.session_state["inputs_changed"] = False

                st.toast("Route optimized.")

        except ValueError as exc:
            LOGGER.info("Optimization input rejected: %s", exc)
            st.error(f"Optimization could not be completed: {exc}")

        except Exception:
            LOGGER.exception("Route optimization failed.")
            st.error(
                "Optimization could not be completed. "
                "Check the manifest and try again, or contact the administrator "
                "if the problem continues."
            )


# ============================================================
# Results
# ============================================================

res = st.session_state.get("last_result")
is_fullscreen = bool(st.session_state.get("map_fullscreen", False) and res)

if not res and st.session_state.get("map_fullscreen", False):
    st.session_state["map_fullscreen"] = False

with results_area:
    if not res:
        st.markdown(
            _h(
                """
                <div class="page-title">Route planning</div>
                <div class="page-sub">Prepare a delivery manifest, then optimize the stop sequence.</div>
                """
            ),
            unsafe_allow_html=True,
        )

        st.markdown("<div style='height:1.1rem'></div>", unsafe_allow_html=True)

        _empty_state(
            station=station,
            departure_time=departure_time,
            stop_count=ready_stops,
            inputs_changed=bool(st.session_state.get("inputs_changed", False)),
        )

    elif is_fullscreen:
        _inject_fullscreen_css()
        itinerary = res["itinerary"]
        base_dt = _base_datetime()
        delivery_count = max(int(res["stop_count"]) - 1, 0)
        _render_map_section(
            itinerary=itinerary,
            station_name=str(res["station"]),
            delivery_count=delivery_count,
            base_dt=base_dt,
            is_fullscreen=True,
        )

    else:
        itinerary = res["itinerary"]
        baselines = res["baselines"]

        opt_sec = float(res["drive_time_seconds"])
        service_sec = float(res["service_time_seconds"])
        total_sec = float(res["total_time_seconds"])

        input_value = baselines.get("input_order_drive_seconds")
        nn_value = baselines.get("nearest_neighbor_drive_seconds")

        input_sec = float(input_value) if input_value is not None else opt_sec
        nn_sec = float(nn_value) if nn_value is not None else opt_sec

        save_input = baselines.get("saving_vs_input_pct")
        save_nn = baselines.get("saving_vs_nn_pct")

        base_dt = _base_datetime()
        delivery_count = max(int(res["stop_count"]) - 1, 0)

        try:
            finish_clock = _clock_time(
                base_dt,
                max(_num(item.get("etd_seconds")) for item in itinerary),
            )
        except ValueError:
            finish_clock = "—"

        meta_html = _meta_row(
            [
                ("Depot", str(res["station"])),
                ("Deliveries", f"{delivery_count:,}"),
                ("Departs", base_dt.strftime("%H:%M")),
                ("Est. finish", finish_clock),
                ("Route", "Open, ends at last stop"),
            ]
        )

        head_left, head_right = st.columns([5, 1])

        with head_left:
            st.markdown(
                _h(f'<div class="page-title">Route plan</div>{meta_html}'),
                unsafe_allow_html=True,
            )

        with head_right:
            st.button(
                "Clear route results",
                use_container_width=True,
                key="clear_route_results",
                on_click=_clear_results,
            )

        st.markdown(
            _kpi_band(save_input, input_sec, opt_sec, total_sec, service_sec),
            unsafe_allow_html=True,
        )

        map_col, rail_col = st.columns([2.4, 1], gap="large")

        with map_col:
            _render_map_section(
                itinerary=itinerary,
                station_name=str(res["station"]),
                delivery_count=delivery_count,
                base_dt=base_dt,
                is_fullscreen=False,
            )

        with rail_col:
            st.markdown(
                _impact_panel(
                    input_sec,
                    nn_sec,
                    opt_sec,
                    save_input,
                    save_nn,
                ),
                unsafe_allow_html=True,
            )

            st.markdown(
                _timeline_panel(itinerary, base_dt),
                unsafe_allow_html=True,
            )

        st.markdown("<div style='height:.8rem'></div>", unsafe_allow_html=True)

        schedule_tab, route_tab, notes_tab = st.tabs(
            [
                "Delivery schedule",
                "Route data",
                "Planning notes",
            ]
        )

        with schedule_tab:
            schedule_rows = []

            for item in itinerary:
                schedule_rows.append(
                    {
                        "Order": item["order"],
                        "Stop ID": _csv_safe(item["stop_id"]),
                        "Type": "Depot" if item["is_depot"] else "Delivery",
                        "Zone": _csv_safe(item.get("zone_id") or "—"),
                        "Drive": _fmt_mmss(item["leg_drive_seconds"]),
                        "Service": _fmt_mmss(item["service_seconds"]),
                        "ETA": _clock_time(base_dt, item["eta_seconds"]),
                        "ETD": _clock_time(base_dt, item["etd_seconds"]),
                    }
                )

            schedule_df = pd.DataFrame(schedule_rows)

            st.dataframe(
                schedule_df,
                use_container_width=True,
                hide_index=True,
                height=min(460, 44 + len(schedule_df) * 38),
            )

            st.download_button(
                "Download delivery schedule",
                data=schedule_df.to_csv(index=False).encode("utf-8-sig"),
                file_name=f"optimile_{res['station']}_schedule.csv",
                mime="text/csv",
                key="download_schedule",
            )

            st.caption(
                "Clock times are calculated from the selected departure time "
                "and cumulative predicted driving and service durations. "
                "Time-window feasibility is not enforced."
            )

        with route_tab:
            route_rows = []

            for item in itinerary:
                route_rows.append(
                    {
                        "Order": item["order"],
                        "Type": "Depot" if item["is_depot"] else "Delivery",
                        "Stop ID": _csv_safe(item["stop_id"]),
                        "Latitude": item["lat"],
                        "Longitude": item["lng"],
                        "Zone": _csv_safe(item.get("zone_id") or "—"),
                        "Drive (sec)": round(
                            float(item["leg_drive_seconds"]),
                            2,
                        ),
                        "Service (sec)": round(
                            float(item["service_seconds"]),
                            2,
                        ),
                    }
                )

            route_df = pd.DataFrame(route_rows)

            st.dataframe(
                route_df,
                use_container_width=True,
                hide_index=True,
            )

            st.download_button(
                "Download route details",
                data=route_df.to_csv(index=False).encode("utf-8-sig"),
                file_name=f"optimile_{res['station']}_route.csv",
                mime="text/csv",
                key="download_route_details",
            )

        with notes_tab:
            st.markdown(
                _h(
                    """
                    <div class="notes">
                        <div>
                            <h4>How the plan is built</h4>
                            <p><b>Travel estimation.</b> Travel time between delivery locations is
                            estimated and used to evaluate possible stop sequences.</p>
                            <p><b>Service estimation.</b> Expected service duration is estimated for
                            each delivery stop and included in the total route time.</p>
                            <p><b>Route optimization.</b> The delivery sequence is optimized to
                            reduce driving time, then refined to improve the final route.</p>
                        </div>
                        <div>
                            <h4>Planning assumptions</h4>
                            <ul>
                                <li>The route starts at the selected depot.</li>
                                <li>The route is open and does not return to the depot.</li>
                                <li>Driving time is the optimization objective.</li>
                                <li>Estimated service time contributes to total duration.</li>
                                <li>Time-window fields are model features, not enforced constraints.</li>
                                <li>Departure time affects displayed clock times only.</li>
                            </ul>
                        </div>
                    </div>
                    """
                ),
                unsafe_allow_html=True,
            )