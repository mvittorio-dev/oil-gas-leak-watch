"""Map layers for ArcGIS Pro, QGIS and GeoLibre.

By default layers come from the built-in **synthetic** demo, so every integration can be
tried without data. Point ``LEAKWATCH_DATA`` (or the ``data_dir`` argument) at a folder with
your own ``detections.csv`` (normalized schema, see ``detections.SCHEMA``), optional
``assets.csv`` and optional ``oil_slicks.geojson`` to serve real results instead.
"""
from __future__ import annotations

import json
import os
import pathlib

import pandas as pd

from .attribution import attribute, persistent_sources
from .detections import combine, normalize
from .gisio import point_features
from .sar_slicks import dark_spots, score_spots, spot_features, spot_polygon, to_db
from . import synthetic

LAYERS = [
    {"id": "methane_detections", "title": "Methane plume detections", "geometry": "POINT"},
    {"id": "emission_sources", "title": "Persistent emission sources", "geometry": "POINT"},
    {"id": "oil_slicks", "title": "Oil slick candidates", "geometry": "POLYGON"},
]
DEMO_SAR_TRANSFORM = (4.20, 0.00025, 31.30, -0.00025)   # synthetic offshore scene, 25 m-ish pixels


def _data_dir(data_dir):
    d = data_dir or os.environ.get("LEAKWATCH_DATA")
    return pathlib.Path(d) if d else None


def _detections(data_dir=None):
    d = _data_dir(data_dir)
    if d and (d / "detections.csv").exists():
        det = pd.read_csv(d / "detections.csv")
        assets = pd.read_csv(d / "assets.csv") if (d / "assets.csv").exists() else None
    else:
        a, b, assets = synthetic.detections_table()
        det = combine(normalize(a, "provider_A")[0], normalize(b, "provider_B")[0])
    if assets is not None:
        det = attribute(det, assets, max_km=1.0)
    return det


def _records(df):
    df = df.copy()
    for c in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[c]):
            df[c] = df[c].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    return df.to_dict("records")


def build_layer(layer_id: str, data_dir=None) -> dict:
    if layer_id == "methane_detections":
        det = _detections(data_dir)
        det["synthetic"] = _data_dir(data_dir) is None
        return point_features(_records(det), id_field="detection_id")
    if layer_id == "emission_sources":
        src = persistent_sources(_detections(data_dir))
        return point_features(_records(src), id_field="source_id")
    if layer_id == "oil_slicks":
        d = _data_dir(data_dir)
        if d and (d / "oil_slicks.geojson").exists():
            return json.loads((d / "oil_slicks.geojson").read_text())
        sc = synthetic.sar_scene()
        db = to_db(sc["sigma0"])
        lab, _, bg = dark_spots(db)
        feats = spot_features(db, lab, bg, sc["wind"])
        feats["oil_score"] = score_spots(feats)
        out = []
        for _, f in feats.iterrows():
            ring = spot_polygon(lab, int(f["spot"]), DEMO_SAR_TRANSFORM)
            props = {k: (round(float(v), 3) if isinstance(v, float) else v) for k, v in f.items()
                     if k not in ("row", "col")}
            props["synthetic"] = True
            out.append({"type": "Feature", "id": f"SPOT-{int(f['spot'])}", "properties": props,
                        "geometry": {"type": "Polygon", "coordinates": [ring]}})
        return {"type": "FeatureCollection", "features": out}
    raise KeyError(layer_id)
