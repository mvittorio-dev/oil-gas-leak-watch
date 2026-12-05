"""End-to-end demo on synthetic scenes (no data download needed).

    python examples/demo.py [--quick]

1. Sentinel-2 methane plume: single-pass vs multi-pass retrieval, mask, IME source rate.
2. Sentinel-1 oil slick: dark spots, features, slick vs low-wind look-alike.
3. Detections from two providers with different formats -> one schema -> persistent
   sources -> attribution to assets -> map layers for ArcGIS Pro / QGIS / GeoLibre.
"""
import pathlib

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from leakwatch import (attribute, column_enhancement, combine, dark_spots, ime_source_rate, mbmp,
                       mbsp, normalize, persistent_sources, plume_mask, score_spots, spot_features)
from leakwatch import synthetic as S
from leakwatch.gis_layers import LAYERS, build_layer
from leakwatch.gisio import export
from leakwatch.sar_slicks import to_db

out = pathlib.Path("outputs")
out.mkdir(exist_ok=True)

# 1. methane
s = S.methane_scene()
single = column_enhancement(mbsp(s["b11"], s["b12"]), s["sensitivity"])
multi = column_enhancement(mbmp(s["b11"], s["b12"], s["b11_ref"], s["b12_ref"]), s["sensitivity"])
mask = plume_mask(multi, z_threshold=2.5, min_pixels=10, source_rc=s["source_rc"])
# U_eff calibration coefficients below are ILLUSTRATIVE for this synthetic scene only.
est = ime_source_rate(multi, mask, s["pixel_m"], u10_m_s=3.0, ueff_slope=1.0, ueff_intercept=0.0)
print(f"Methane: true rate {s['rate_kg_h']:.0f} kg/h, estimated {est.rate_kg_h:.0f} kg/h "
      f"(IME {est.ime_kg:.0f} kg over {est.n_pixels} px)")

# 2. oil slick
sc = S.sar_scene()
db = to_db(sc["sigma0"])
lab, n, bg = dark_spots(db)
feats = spot_features(db, lab, bg, sc["wind"])
feats["oil_score"] = score_spots(feats)
print("\nSAR dark spots:\n", feats[["spot", "area_px", "elongation", "contrast_db", "wind_m_s", "oil_score"]]
      .round(2).to_string(index=False))

# 3. detections -> sources -> attribution
a, b, assets = S.detections_table()
det = combine(normalize(a, "provider_A")[0], normalize(b, "provider_B")[0])
src = persistent_sources(det, radius_km=1.0)
att = attribute(det, assets, max_km=1.0)
print("\nSources:\n", src[["source_id", "detections", "providers", "span_days", "median_rate_kg_h",
                           "persistent"]].round(0).to_string(index=False))
print("\nDetections attributed to assets:\n", att["asset_id"].value_counts().to_string())

fig, ax = plt.subplots(1, 4, figsize=(17, 4.4))
v = max(abs(multi).max() * 0.6, 1e-3)
ax[0].imshow(single, cmap="RdBu_r", vmin=-v, vmax=v); ax[0].set_title("Single-pass (MBSP)")
ax[1].imshow(multi, cmap="RdBu_r", vmin=-v, vmax=v); ax[1].contour(mask, [0.5], colors="k", linewidths=0.8)
ax[1].set_title(f"Multi-pass (MBMP) + mask\nQ = {est.rate_kg_h / 1000:.1f} t/h (true {s['rate_kg_h'] / 1000:.1f})")
ax[2].imshow(db, cmap="gray", vmin=-30, vmax=-12)
for _, f in feats.iterrows():
    ax[2].contour(lab == f["spot"], [0.5], colors="tab:red" if f["oil_score"] > 0.5 else "tab:cyan", linewidths=1)
    ax[2].text(f["col"], f["row"] - 30, f"score {f['oil_score']:.2f}", color="w", ha="center", fontsize=8)
ax[2].set_title("Sentinel-1 dark spots\nred = slick candidate, cyan = look-alike")
ax[3].scatter(det["lon"], det["lat"], s=8, c="0.6", label="detections")
ax[3].scatter(src["lon"], src["lat"], s=60 + src["detections"] * 8,
              c=src["persistent"].map({True: "tab:red", False: "tab:orange"}), alpha=0.7, label="sources")
ax[3].scatter(assets["lon"], assets["lat"], marker="^", c="k", s=30, label="assets")
ax[3].legend(fontsize=8); ax[3].set_title("Two providers -> sources -> assets")
for x in ax[:3]:
    x.set_xticks([]); x.set_yticks([])
fig.suptitle("oil-gas-leak-watch on synthetic scenes", y=1.0)
fig.tight_layout()
fig.savefig(out / "leakwatch.png", dpi=120)

for layer in LAYERS:
    export(build_layer(layer["id"]), out / f"{layer['id']}.geojson")
print(f"\nWrote {out}/leakwatch.png and GeoJSON layers")
