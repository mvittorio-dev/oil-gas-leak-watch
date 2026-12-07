"""Attribute detections to infrastructure and identify persistent sources.

* ``attribute``: nearest asset (well pad, compressor, platform, pipeline vertex) within a
  search radius, optionally requiring the asset to lie **upwind** of the detection.
  Plumes are carried downwind, so a candidate source downwind of the plume is implausible.
* ``persistent_sources``: clusters repeat detections in space; a source seen on many dates
  points to a chronic leak or routine venting rather than a one-off event, which changes
  the mitigation response.

Attribution is a lead, not proof: confirm on site or with the operator before naming one.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

R_EARTH_KM = 6371.0088


def haversine_km(lon1, lat1, lon2, lat2):
    lon1, lat1, lon2, lat2 = map(np.radians, (lon1, lat1, lon2, lat2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * R_EARTH_KM * np.arcsin(np.sqrt(a))


def bearing_deg(lon1, lat1, lon2, lat2):
    """Initial bearing from point 1 to point 2, degrees clockwise from north."""
    lon1, lat1, lon2, lat2 = map(np.radians, (lon1, lat1, lon2, lat2))
    y = np.sin(lon2 - lon1) * np.cos(lat2)
    x = np.cos(lat1) * np.sin(lat2) - np.sin(lat1) * np.cos(lat2) * np.cos(lon2 - lon1)
    return (np.degrees(np.arctan2(y, x)) + 360) % 360


def attribute(detections: pd.DataFrame, assets: pd.DataFrame, max_km: float = 2.0,
              wind_from_deg: str | None = None, max_angle: float = 60.0) -> pd.DataFrame:
    """Add asset_id, asset_distance_km and an ``upwind_ok`` flag to each detection.

    ``assets`` needs ``asset_id``, ``lon``, ``lat`` (plus any attributes). If ``wind_from_deg``
    names a detection column with the wind direction (meteorological, degrees the wind
    blows *from*), a candidate passes only if the bearing asset -> detection is within
    ``max_angle`` of the downwind direction.
    """
    out = detections.copy()
    ids, dists, ok = [], [], []
    for _, d in detections.iterrows():
        if pd.isna(d["lon"]) or pd.isna(d["lat"]) or assets.empty:
            ids.append(None); dists.append(np.nan); ok.append(None)   # nothing to attribute
            continue
        km = haversine_km(d["lon"], d["lat"], assets["lon"].to_numpy(), assets["lat"].to_numpy())
        order = np.argsort(km)
        chosen, flag = None, None
        for j in order:
            if km[j] > max_km:
                break
            if wind_from_deg is None or pd.isna(d.get(wind_from_deg)):
                chosen, flag = j, None
                break
            downwind = (d[wind_from_deg] + 180.0) % 360.0
            b = bearing_deg(assets["lon"].iat[j], assets["lat"].iat[j], d["lon"], d["lat"])
            diff = abs((b - downwind + 180) % 360 - 180)
            if diff <= max_angle or km[j] < 0.05:   # co-located: direction undefined
                chosen, flag = j, True
                break
        ids.append(assets["asset_id"].iat[chosen] if chosen is not None else None)
        dists.append(float(km[chosen]) if chosen is not None else np.nan)
        ok.append(flag)
    out["asset_id"], out["asset_distance_km"], out["upwind_ok"] = ids, dists, ok
    return out


def persistent_sources(detections: pd.DataFrame, radius_km: float = 0.5, min_detections: int = 3,
                       min_span_days: int = 14) -> pd.DataFrame:
    """Cluster detections within ``radius_km`` (DBSCAN, haversine) into sources."""
    from sklearn.cluster import DBSCAN
    d = detections.dropna(subset=["lon", "lat"]).copy()
    if d.empty:
        return pd.DataFrame(columns=["source_id", "lon", "lat", "detections", "providers", "first_seen",
                                     "last_seen", "median_rate_kg_h", "span_days", "persistent"])
    X = np.radians(d[["lat", "lon"]].to_numpy())
    d["source"] = DBSCAN(eps=radius_km / R_EARTH_KM, min_samples=1, metric="haversine").fit_predict(X)
    t = pd.to_datetime(d["time"], utc=True)
    d["_t"] = t
    g = d.groupby("source")
    src = pd.DataFrame({
        "lon": g["lon"].mean(), "lat": g["lat"].mean(), "detections": g.size(),
        "providers": g["provider"].nunique(), "first_seen": g["_t"].min(), "last_seen": g["_t"].max(),
        "median_rate_kg_h": g["rate_kg_h"].median(),
    })
    src["span_days"] = (src["last_seen"] - src["first_seen"]).dt.days
    src["persistent"] = (src["detections"] >= min_detections) & (src["span_days"] >= min_span_days)
    src.index = [f"SRC-{i:04d}" for i in src.index]
    src.index.name = "source_id"
    return src.reset_index().sort_values(["persistent", "detections"], ascending=False)
