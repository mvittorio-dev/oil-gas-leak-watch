"""Command line: ``leakwatch normalize | sources | export | serve``."""
from __future__ import annotations

import argparse
import pathlib
import sys

import pandas as pd

from . import gis_layers
from .attribution import attribute, persistent_sources
from .detections import combine, normalize
from .gisio import export


def main(argv=None):
    p = argparse.ArgumentParser(prog="leakwatch", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("normalize", help="map provider CSVs onto one detection schema")
    n.add_argument("out")
    n.add_argument("inputs", nargs="+", help="provider=path.csv, e.g. carbon_mapper=plumes.csv")
    s = sub.add_parser("sources", help="cluster detections into (persistent) sources")
    s.add_argument("detections")
    s.add_argument("out")
    s.add_argument("--assets", help="CSV with asset_id, lon, lat for attribution")
    s.add_argument("--radius-km", type=float, default=0.5)
    e = sub.add_parser("export", help="write map layers (GeoJSON / GeoPackage / GeoParquet / FlatGeobuf)")
    e.add_argument("folder")
    e.add_argument("--format", default="geojson", choices=["geojson", "gpkg", "parquet", "fgb"])
    e.add_argument("--data", help="folder with detections.csv / assets.csv / oil_slicks.geojson")
    v = sub.add_parser("serve", help="run the OGC API - Features service")
    v.add_argument("--data")
    v.add_argument("--host", default="127.0.0.1")
    v.add_argument("--port", type=int, default=8081)
    a = p.parse_args(argv)

    if a.cmd == "normalize":
        frames = []
        for item in a.inputs:
            provider, path = item.split("=", 1)
            df, used = normalize(pd.read_csv(path), provider)
            print(f"{provider}: {len(df)} rows; columns used: {used}")
            frames.append(df)
        combine(*frames).to_csv(a.out, index=False)
    elif a.cmd == "sources":
        det = pd.read_csv(a.detections)
        if a.assets:
            det = attribute(det, pd.read_csv(a.assets))
        src = persistent_sources(det, radius_km=a.radius_km)
        src.to_csv(a.out, index=False)
        print(src.head(20).to_string(index=False))
    elif a.cmd == "export":
        for layer in gis_layers.LAYERS:
            print(export(gis_layers.build_layer(layer["id"], a.data),
                         pathlib.Path(a.folder) / f"{layer['id']}.{a.format}", layer["id"]))
    elif a.cmd == "serve":  # pragma: no cover
        from .ogcapi import serve
        serve(create_service(a.data), a.host, a.port)
    return 0


def create_service(data=None):
    from .ogcapi import create_app
    cols = {l["id"]: {"title": l["title"], "loader": (lambda lid=l["id"]: gis_layers.build_layer(lid, data))}
            for l in gis_layers.LAYERS}
    return create_app(cols, "Oil and gas leak watch",
                      "Methane detections, persistent sources and oil-slick candidates (OGC API - Features)")


if __name__ == "__main__":
    sys.exit(main())
