# oil-gas-leak-watch

Satellite monitoring of oil and gas leaks, onshore and offshore. It finds methane plumes in free Sentinel-2 imagery and estimates their emission rate, screens TROPOMI for regional hotspots, and flags oil-slick candidates in Sentinel-1 radar. Open and commercial detections (GHGSat, Carbon Mapper, EMIT, IMEO and others) are merged into one table, linked to the facilities that likely caused them, and published as live layers for ArcGIS Pro, QGIS and GeoLibre.

![CI](https://github.com/mvittorio-dev/oil-gas-leak-watch/actions/workflows/ci.yml/badge.svg)
![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)

![demo](docs/figures/leakwatch.png)

## Background

A small number of very large, often intermittent methane leaks account for a disproportionate share of oil and gas emissions. TROPOMI-detected "ultra-emitters" alone amount to about 8–12% of the sector's global methane emissions (Lauvaux et al. 2022). Offshore, illegal discharges and pipeline leaks show up as dark slicks in radar images, day or night, through cloud. Regulators (EU Methane Regulation, US EPA rules), operators running leak detection and repair (LDAR) programmes, insurers and NGOs all end up doing the same things: find the leak, estimate its size, work out where it came from and follow it over time. This repo covers those steps with documented methods and tests.

## Pipeline

```
Sentinel-5P TROPOMI ─▶ regional hotspot screening (tip-off)
Sentinel-2 B11/B12  ─▶ MBSP / MBMP retrieval ─▶ plume mask ─▶ IME source rate (kg/h)
Sentinel-1 GRD (VV) ─▶ dark spots ─▶ features ─▶ slick vs look-alike score
Provider CSVs       ─▶ normalize (one schema) ─▶ persistent sources ─▶ attribution to assets
                    ─▶ OGC API - Features / GeoPackage / GeoParquet ─▶ ArcGIS Pro, QGIS, GeoLibre
```

| Module | Purpose |
|---|---|
| `methane_s2` | `mbsp`, `mbmp` (Varon et al. 2021); `plume_mask`; `ime_source_rate` (Varon et al. 2018); plume axis bearing |
| `tropomi` | Background-removed XCH4 anomalies and hotspot clusters |
| `sar_slicks` | Dark-spot detection, spot features, transparent rule-based score or a trainable random forest |
| `detections` | Auto-maps provider column names onto one schema, reports the mapping, converts t/h to kg/h |
| `attribution` | Nearest asset with an upwind check; DBSCAN clustering into persistent sources |
| `gis_layers`, `ogcapi`, `gisio` | Layers, OGC API - Features service and file exports for GIS |

## Quick start

```bash
pip install -e ".[dev]"
python examples/demo.py                 # synthetic scenes; no download needed
leakwatch normalize det.csv carbon_mapper=cm.csv ghgsat=gs.csv
leakwatch sources det.csv sources.csv --assets wells.csv
pip install ".[server]" && leakwatch serve --data my_results/
```

On the synthetic plume, the multi-pass retrieval recovers the masked plume mass within about 3%. It estimates 8.8 t/h for a true 8.0 t/h source, and the single-pass retrieval is visibly contaminated by surface patterns. In the radar scene, the elongated slick scores 0.86 and the compact low-wind look-alike 0.04.

## GIS: ArcGIS Pro, QGIS and GeoLibre

`leakwatch serve` publishes three collections as an OGC API - Features service: `methane_detections`, `emission_sources` and `oil_slicks`.

- **ArcGIS Pro:** connect with *New OGC API Server*, or use `integrations/arcgis_pro/LeakWatch.pyt` to load the layers into a geodatabase.
- **QGIS:** add a *WFS / OGC API - Features* connection, or install the plugin in `integrations/qgis/`.
- **GeoLibre:** install `integrations/geolibre/leak-watch/`, or open `leakwatch export layers/ --format parquet`.

Without `--data`, the layers come from the synthetic demo and every feature carries `synthetic: true`. Details: [`integrations/README.md`](integrations/README.md).

## Data sources

- **Open imagery:** Copernicus Sentinel-1, Sentinel-2 and Sentinel-5P via the Copernicus Data Space Ecosystem.
- **Open detection products:** Carbon Mapper, UNEP IMEO's Methane Alert and Response System (MARS), and NASA EMIT methane plume products. Thorpe et al. (2023) show EMIT quantifying sources from 0.3 to 73 t CH₄/h.
- **Commercial:** GHGSat and other providers' detection exports. Load them with `normalize`, and check the auto-detected column mapping against the provider's documentation.
- **Infrastructure for attribution:** national well and facility registers, and pipeline datasets.

## Calibration you must supply

Two factors are required arguments with no defaults, because a wrong default would silently bias every result:

1. `sensitivity`: the radiative-transfer factor converting the Sentinel-2 band signal to a methane column for your scene geometry and atmosphere.
2. `ueff_slope`, `ueff_intercept`: the effective-wind relation for your instrument and pixel size (Varon et al. 2018).

The demo values are labelled illustrative and apply only to the synthetic scene.

## Responsible use

Detections are leads for verification, not findings of wrongdoing. Sentinel-2 detects only large sources, of the order of tonnes per hour over favourable, homogeneous surfaces (Varon et al. 2021). Bright or heterogeneous surfaces cause false positives. Radar look-alikes (low wind, biogenic films, rain cells) are common. Attribution to a facility is a hypothesis until confirmed on site or by the operator. Publish uncertainties with every rate.

## References

- Varon, D. J., Jervis, D., McKeever, J., Spence, I., Gains, D., & Jacob, D. J. (2021). High-frequency monitoring of anomalous methane point sources with multispectral Sentinel-2 satellite observations. *Atmospheric Measurement Techniques*, 14, 2771–2785. https://doi.org/10.5194/amt-14-2771-2021
  Defines the MBSP and MBMP retrievals in `methane_s2.py` and their detection limits.
- Varon, D. J., Jacob, D. J., McKeever, J., Jervis, D., Durak, B. O. A., Xia, Y., & Huang, Y. (2018). Quantifying methane point sources from fine-scale satellite observations of atmospheric methane plumes. *Atmospheric Measurement Techniques*, 11, 5673–5686. https://doi.org/10.5194/amt-11-5673-2018
  The integrated mass enhancement (IME) source-rate method and effective-wind calibration used in `ime_source_rate`.
- Lauvaux, T., Giron, C., Mazzolini, M., d'Aspremont, A., Duren, R., Cusworth, D., Shindell, D., & Ciais, P. (2022). Global assessment of oil and gas methane ultra-emitters. *Science*, 375(6580), 557–561. https://doi.org/10.1126/science.abj4351
  Shows TROPOMI can find the largest oil and gas releases worldwide; the role of `tropomi.py` as the tip-off stage.
- Thorpe, A. K., et al. (2023). Attribution of individual methane and carbon dioxide emission sources using EMIT observations from space. *Science Advances*, 9(46), eadh2391. https://doi.org/10.1126/sciadv.adh2391
  Demonstrates facility-scale attribution with EMIT, one of the providers whose detections `detections.py` ingests.
- Solberg, A. H. S., Storvik, G., Solberg, R., & Volden, E. (1999). Automatic detection of oil spills in ERS SAR images. *IEEE Transactions on Geoscience and Remote Sensing*, 37, 1916–1924.
  The dark-spot, feature and classification framework that `sar_slicks.py` follows.
- Brekke, C., & Solberg, A. H. S. (2005). Oil spill detection by satellite remote sensing. *Remote Sensing of Environment*, 95, 1–13.
  Review of SAR oil-spill detection and look-alikes; the basis for the wind-dependent down-weighting of low-wind spots.

## Citation and license

See [`CITATION.cff`](CITATION.cff). MIT-licensed.

---
Maintained by Michele Vittorio.
