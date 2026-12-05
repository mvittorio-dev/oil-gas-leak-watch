"""One schema for detections from open and commercial providers.

Methane and oil detections arrive from many sources: open portals (e.g. Carbon Mapper,
UNEP IMEO's Methane Alert and Response System, NASA EMIT plume products) and commercial
services (e.g. GHGSat). Their exports use different column names and units. ``normalize``
maps any table onto the schema below.

Provider column names change between products and versions, so this module does **not**
hard-code vendor formats. It auto-detects common names (``COLUMN_HINTS``), reports the
mapping it used, and lets you override any field with ``mapping={...}``. Check the mapping
against your provider's documentation before using the results.
"""
from __future__ import annotations

import pandas as pd

SCHEMA = ["detection_id", "provider", "sensor", "time", "lon", "lat", "kind", "rate_kg_h",
          "rate_unc_kg_h", "confidence", "url"]

COLUMN_HINTS = {
    "detection_id": ["detection_id", "plume_id", "id", "source_id", "event_id"],
    "sensor": ["sensor", "instrument", "satellite", "platform"],
    "time": ["time", "datetime", "timestamp", "acquisition_time", "date", "observed_at", "scene_date"],
    "lon": ["lon", "longitude", "plume_longitude", "source_longitude", "x"],
    "lat": ["lat", "latitude", "plume_latitude", "source_latitude", "y"],
    "rate_kg_h": ["rate_kg_h", "emission_rate_kg_h", "emission_kg_h", "emission", "flux_kg_h", "q_kg_h"],
    "rate_t_h": ["rate_t_h", "emission_t_h", "emission_rate_t_h", "flux_t_h"],
    "rate_unc_kg_h": ["rate_unc_kg_h", "emission_uncertainty_kg_h", "uncertainty_kg_h", "emission_uncertainty"],
    "confidence": ["confidence", "quality", "qa", "score"],
    "url": ["url", "link", "source_url"],
}


def _find(cols, names):
    low = {c.lower(): c for c in cols}
    return next((low[n] for n in names if n in low), None)


def normalize(table: pd.DataFrame, provider: str, kind: str = "methane_plume",
              mapping: dict | None = None, sensor: str | None = None):
    """Return (normalized DataFrame, mapping used). Rates in t/h are converted to kg/h."""
    mapping = dict(mapping or {})
    used = {}
    for field, names in COLUMN_HINTS.items():
        col = mapping.get(field) or _find(table.columns, names)
        if col is not None:
            used[field] = col
    if "lon" not in used or "lat" not in used:
        raise ValueError(f"Could not find longitude/latitude columns in {list(table.columns)}; "
                         "pass mapping={'lon': ..., 'lat': ...}")
    out = pd.DataFrame(index=table.index)
    out["provider"] = provider
    out["kind"] = kind
    for f in ("detection_id", "sensor", "lon", "lat", "rate_kg_h", "rate_unc_kg_h", "confidence", "url"):
        out[f] = table[used[f]] if f in used else pd.NA
    if "rate_kg_h" not in used and "rate_t_h" in used:
        out["rate_kg_h"] = pd.to_numeric(table[used["rate_t_h"]], errors="coerce") * 1000.0
    out["time"] = pd.to_datetime(table[used["time"]], utc=True, errors="coerce") if "time" in used else pd.NaT
    if sensor and "sensor" not in used:
        out["sensor"] = sensor
    if "detection_id" not in used:
        out["detection_id"] = [f"{provider}-{i}" for i in range(len(out))]
    out["lon"] = pd.to_numeric(out["lon"], errors="coerce")
    out["lat"] = pd.to_numeric(out["lat"], errors="coerce")
    out["rate_kg_h"] = pd.to_numeric(out["rate_kg_h"], errors="coerce")
    bad = ~out["lon"].between(-180, 180) | ~out["lat"].between(-90, 90)
    return out.loc[~bad, SCHEMA].reset_index(drop=True), used


def combine(*frames: pd.DataFrame) -> pd.DataFrame:
    """Stack normalized tables and drop exact duplicates (same provider, id and time)."""
    df = pd.concat(frames, ignore_index=True)
    return df.drop_duplicates(subset=["provider", "detection_id", "time"]).reset_index(drop=True)
