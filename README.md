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

## Calibration: starting values you can change

The quantification needs two calibrations. They are required arguments with no hidden defaults, because a wrong value biases every rate. `leakwatch.calibration` gives starting values derived from the published Sentinel-2 calibration, adjusted for place, season and weather:

**1. Sensitivity** (fractional band-12 signal per mol/m² of methane). Varon et al. (2021) give, for nadir view, a solar zenith angle (SZA) of 40° and sea level, a signal of −0.029 (Sentinel-2A) and −0.022 (Sentinel-2B) for a doubling of the 0.65 mol/m² background column: about 0.045 and 0.034 per mol/m². Absorption grows with the light path, so `s2_sensitivity(sza, vza, satellite)` scales these by the two-way air-mass factor 1/cos(SZA) + 1/cos(VZA). The sun angle depends on latitude and season; `solar_zenith(lat, day_of_year)` computes it at the 10:30 Sentinel-2 overpass.

Sentinel-2A / 2B sensitivity at the overpass, view angle 5°, by region and month (SZA → S2A / S2B):

| Region | Lat | Jan | Apr | Jul | Oct |
|---|---|---|---|---|---|
| Permian Basin (USA) | +31.9 | 57° → 0.055 / 0.042 | 31° → 0.042 / 0.032 | 23° → 0.040 / 0.031 | 47° → 0.048 / 0.036 |
| Hassi Messaoud (Algeria) | +31.7 | 57° → 0.055 / 0.042 | 30° → 0.042 / 0.032 | 22° → 0.040 / 0.031 | 47° → 0.048 / 0.036 |
| Korpezhe / South Caspian (Turkmenistan) | +38.5 | 63° → 0.063 / 0.048 | 35° → 0.043 / 0.033 | 26° → 0.041 / 0.031 | 52° → 0.051 / 0.039 |
| Kuwait / Basra (Gulf) | +29.5 | 55° → 0.053 / 0.041 | 29° → 0.042 / 0.032 | 22° → 0.040 / 0.030 | 45° → 0.047 / 0.035 |
| Niger Delta (Nigeria) | +5.0 | 34° → 0.043 / 0.033 | 23° → 0.040 / 0.031 | 27° → 0.041 / 0.031 | 27° → 0.041 / 0.031 |
| Alberta (Canada) | +55.0 | 79° → sun too low | 49° → 0.049 / 0.037 | 38° → 0.044 / 0.033 | 67° → 0.070 / 0.053 |
| West Siberia (Russia) | +61.0 | 84° → sun too low | 54° → 0.052 / 0.040 | 42° → 0.046 / 0.035 | 73° → 0.085 / 0.064 |
| Neuquen / Vaca Muerta (Argentina) | -38.5 | 26° → 0.041 / 0.031 | 52° → 0.051 / 0.039 | 64° → 0.063 / 0.048 | 35° → 0.043 / 0.033 |
| Cooper Basin (Australia) | -27.8 | 21° → 0.040 / 0.030 | 43° → 0.046 / 0.035 | 54° → 0.052 / 0.040 | 28° → 0.041 / 0.031 |

Low sun (winter at high latitude) lengthens the light path and raises the sensitivity, but the scenes are darker and noisier; `s2_sensitivity` refuses solar zenith angles of 75° or more (sun below 15°). Snow, wet soil and water are dark in the SWIR and fail regardless of the number above. These values are an optically thin approximation without aerosols, water vapour or terrain height: use them to screen and to rank, and run a radiative-transfer model for rates you will report. Sentinel-2C has no published reference value yet.

**2. Effective wind.** Varon et al. (2021) calibrated `U_eff = 0.33 × U10 + 0.45` m/s for Sentinel-2 20 m pixels (`UEFF_S2_VARON2021`). Take U10 for the image time from a reanalysis such as ERA5. Wind is the largest single error source for individual plumes over homogeneous surfaces (Gorroño et al. 2023), so `wind_scenarios(u10)` returns low, central and high values (±50% by default) to carry through:

```python
from leakwatch.calibration import s2_sensitivity, solar_zenith, wind_scenarios, UEFF_S2_VARON2021
sza = solar_zenith(lat=31.9, day_of_year=196)            # Permian, mid-July: about 23°
sens = s2_sensitivity(sza, vza_deg=5, satellite="S2A")    # about 0.040 per mol/m2
for label, u10 in wind_scenarios(4.0).items():            # U10 from ERA5 for the image hour
    est = ime_source_rate(column_enhancement(signal, sens), mask, 20, u10, **UEFF_S2_VARON2021)
    print(label, round(est.rate_kg_h))
```

Edit `REGIONS`, `MONTHS` or the reference values to match your area and your own radiative-transfer results. The synthetic demo uses its own illustrative values, which apply only to the synthetic scene.

## Responsible use

Detections are leads for verification, not findings of wrongdoing. Sentinel-2 detects only large sources, of the order of tonnes per hour over favourable, homogeneous surfaces (Varon et al. 2021). Bright or heterogeneous surfaces cause false positives. Radar look-alikes (low wind, biogenic films, rain cells) are common. Attribution to a facility is a hypothesis until confirmed on site or by the operator. Publish uncertainties with every rate.

## Learning with this repo

If you are studying satellite emissions monitoring, this repo doubles as a course module: how Sentinel-2 sees methane, how a plume becomes a rate (and why the wind decides the error), oil slicks in radar, and the line between a detection and an accusation. The questions and exercises are in [LEARNING.md](LEARNING.md), with answer sketches you can open after trying them. Corrections and better answers are welcome.

## References

- Varon, D. J., Jervis, D., McKeever, J., Spence, I., Gains, D., & Jacob, D. J. (2021). High-frequency monitoring of anomalous methane point sources with multispectral Sentinel-2 satellite observations. *Atmospheric Measurement Techniques*, 14(4), 2771–2785. https://doi.org/10.5194/amt-14-2771-2021
  Defines the MBSP and MBMP retrievals in `methane_s2.py` and their detection limits.
- Varon, D. J., Jacob, D. J., McKeever, J., Jervis, D., Durak, B. O. A., Xia, Y., & Huang, Y. (2018). Quantifying methane point sources from fine-scale satellite observations of atmospheric methane plumes. *Atmospheric Measurement Techniques*, 11(10), 5673–5686. https://doi.org/10.5194/amt-11-5673-2018
  The integrated mass enhancement (IME) source-rate method and effective-wind calibration used in `ime_source_rate`.
- Gorroño, J., Varon, D. J., Irakulis-Loitxate, I., & Guanter, L. (2023). Understanding the potential of Sentinel-2 for monitoring methane point emissions. *Atmospheric Measurement Techniques*, 16(1), 89–107. https://doi.org/10.5194/amt-16-89-2023
  Quantifies Sentinel-2 detection limits and error sources and shows that wind dominates the error for single plumes; the reason `calibration.wind_scenarios` exists.
- Lauvaux, T., Giron, C., Mazzolini, M., d'Aspremont, A., Duren, R., Cusworth, D., Shindell, D., & Ciais, P. (2022). Global assessment of oil and gas methane ultra-emitters. *Science*, 375(6580), 557–561. https://doi.org/10.1126/science.abj4351
  Shows TROPOMI can find the largest oil and gas releases worldwide; the role of `tropomi.py` as the tip-off stage.
- Thorpe, A. K., et al. (2023). Attribution of individual methane and carbon dioxide emission sources using EMIT observations from space. *Science Advances*, 9(46), eadh2391. https://doi.org/10.1126/sciadv.adh2391
  Demonstrates facility-scale attribution with EMIT, one of the providers whose detections `detections.py` ingests.
- Solberg, A. H. S., Storvik, G., Solberg, R., & Volden, E. (1999). Automatic detection of oil spills in ERS SAR images. *IEEE Transactions on Geoscience and Remote Sensing*, 37(4), 1916–1924. https://doi.org/10.1109/36.774704
  The dark-spot, feature and classification framework that `sar_slicks.py` follows.
- Brekke, C., & Solberg, A. H. S. (2005). Oil spill detection by satellite remote sensing. *Remote Sensing of Environment*, 95(1), 1–13. https://doi.org/10.1016/j.rse.2004.11.015
  Review of SAR oil-spill detection and look-alikes; the basis for the wind-dependent down-weighting of low-wind spots.

## Citation and license

See [`CITATION.cff`](CITATION.cff). MIT-licensed.

---
Maintained by Michele Vittorio.
