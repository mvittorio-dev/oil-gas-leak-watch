# Technical notes

How the methane and oil-slick methods work, where their errors come from, and what a detection can and cannot support. Each section points to the code. Corrections are welcome as issues or pull requests.

To reproduce the numbers below: `pip install -e ".[dev]"`, then `python examples/demo.py`. The synthetic scenes in `leakwatch.synthetic` are a Sentinel-2-like band 11/band 12 pair with a methane plume of known rate (8 t/h) plus a plume-free reference pass, and a Sentinel-1-like radar scene with an oil slick and a low-wind look-alike.

---

## 1. Methane from Sentinel-2

*Code:* `mbsp()`, `mbmp()`, `column_enhancement()` and `plume_mask()` in [`methane_s2.py`](src/leakwatch/methane_s2.py); [`calibration.py`](src/leakwatch/calibration.py).

- **Physics.** Methane absorbs strongly near 2,200-2,300 nm (band 12) and weakly near 1,600 nm (band 11). A large enough plume darkens band 12 slightly relative to band 11.
- **MBSP (single pass).** B12 is scaled to B11 across the scene by least squares, and the fractional difference is taken. Surfaces whose B11/B12 ratio differs from the scene average (wet soil, some minerals, roofs) also show up as "methane".
- **MBMP (multi-pass).** The MBSP signal of a plume-free reference date over the same site is subtracted, so persistent surface patterns cancel. Varon et al. (2021) found this the most robust variant. Choose a reference date with similar sun angle and surface conditions.
- **Signal to column.** A radiative-transfer sensitivity (fractional signal per mol/m²) converts the signal into a column enhancement. It depends on sun angle, view angle and atmosphere, so the code requires it explicitly; `calibration.py` gives starting values by region and month (table in the README).
- **Season and latitude.** Low sun lengthens the light path and raises the sensitivity, but winter scenes at high latitude are darker and noisier, and snow is dark in the short-wave infrared. `s2_sensitivity` refuses solar zenith angles of 75° or more. A higher sensitivity in winter does not make winter a good time to look.
- **Detection limit.** Sentinel-2 sees only large sources, of the order of tonnes per hour, over bright, homogeneous surfaces. Water, snow and dark or wet surfaces fail.

---

## 2. From a plume to an emission rate

*Code:* `ime_source_rate()` in `methane_s2.py`; `ueff()`, `wind_scenarios()` and `UEFF_S2_VARON2021` in `calibration.py`.

- **Integrated mass enhancement (IME).** Q = U_eff × IME / L, where IME is the excess methane mass in the plume mask, L is the square root of the mask area, and U_eff is an effective wind. For Sentinel-2 at 20 m, Varon et al. (2021) give U_eff = 0.33 × U10 + 0.45 m/s, with U10 from a reanalysis such as ERA5 at the image hour.
- **Error sources:**
  - *Wind.* Q is proportional to U_eff, so a 50% wind error is a 50% rate error. Wind is the largest single error for individual plumes (Gorroño et al., 2023).
  - *Sensitivity:* the radiative-transfer factor.
  - *Mask:* too small loses mass, too large adds noise.
  - *Retrieval artefacts* from the surface.
- **One image is a snapshot.** Many large leaks are intermittent, so a rate from one overpass is not an annual emission.

### Wind sensitivity on the synthetic plume

```python
from leakwatch.synthetic import methane_scene
from leakwatch.methane_s2 import mbmp, column_enhancement, plume_mask, ime_source_rate

s = methane_scene()           # true source: 8,000 kg/h, built with U_eff = 3 m/s
enh = column_enhancement(mbmp(s["b11"], s["b12"], s["b11_ref"], s["b12_ref"]), s["sensitivity"])
mask = plume_mask(enh, source_rc=s["source_rc"])
for u in (2.0, 3.0, 4.0):
    print(u, round(ime_source_rate(enh, mask, s["pixel_m"], u, ueff_slope=1.0, ueff_intercept=0.0).rate_kg_h))
```

| U_eff (m/s) | MBMP estimate (kg/h) | MBSP estimate (kg/h) |
|---|---|---|
| 2 | about 5,900 | about 7,100 |
| 3 (correct) | about 8,900 | about 10,700 |
| 4 | about 11,900 | about 14,200 |

With the correct wind, the multi-pass retrieval gives about 8.9 t/h for a true 8.0 t/h. A ±1 m/s wind error moves it by about ±3 t/h, so report a range from `wind_scenarios()`, not a single number. The single-pass mask is much smaller here (172 pixels against 684) and lands on surface patterns, which is why its estimate is biased even with the correct wind.

---

## 3. TROPOMI screening

*Code:* `xch4_anomaly()` and `hotspots()` in [`tropomi.py`](src/leakwatch/tropomi.py).

TROPOMI's 7 km pixels cannot resolve a facility, but they find regions with persistent excess methane, including the largest "ultra-emitter" events (Lauvaux et al., 2022). Use them as a tip-off for where to look with Sentinel-2, EMIT or commercial sensors, not as a source location.

---

## 4. Oil slicks in radar images

*Code:* `dark_spots()`, `spot_features()`, `train_classifier()` and `score_spots()` in [`sar_slicks.py`](src/leakwatch/sar_slicks.py).

- **Why slicks are dark.** Sea-surface backscatter comes from small capillary waves raised by the wind; oil damps them, so a slick is darker than the sea around it.
- **Look-alikes:**
  - low-wind areas (below about 3 m/s the whole sea is dark);
  - biogenic films (algae);
  - rain cells, upwelling and wind shadows behind land.
- **Features used:** contrast with the local background, shape (elongation, sharp edges, straight tails from moving ships) and local wind. A transparent rule-based score is the default; a random forest can be trained on labelled spots. Spots in low wind are down-weighted (Solberg et al., 1999; Brekke & Solberg, 2005).
- **Confirmation** needs other evidence: optical imagery, AIS to identify a candidate vessel, or aerial surveillance.

---

## 5. Combining detections

*Code:* `normalize()` and `combine()` in [`detections.py`](src/leakwatch/detections.py); `attribute()` and `persistent_sources()` in [`attribution.py`](src/leakwatch/attribution.py).

- **One schema.** `normalize` maps provider column names (Carbon Mapper, IMEO MARS, EMIT, GHGSat and others) onto one schema, reports the mapping it chose and converts t/h to kg/h. Check the mapping against the provider's documentation.
- **Attribution** takes the nearest asset within `max_km` that lies upwind of the plume. Nearest alone is not enough: in a dense field the nearest well can be downwind of the real source.
- **Persistent sources.** Repeated detections within a radius are clustered. A source seen several times is far more useful to an operator or regulator than a list of single plumes, and less likely to be an artefact.

A practical chain for one basin: TROPOMI hotspots as tip-off → Sentinel-2 or EMIT to find the plume and its source → attribution → human review → notification. At each step note the detection limit and the main source of false positives.

---

## 6. Responsible use

- A detection is a lead for verification, not a finding of wrongdoing. A note to an operator should state what was seen, when, the estimated range and its uncertainty, and what they are asked to check.
- Commercial detections come with licence limits. Results built only on open data (Copernicus, Carbon Mapper, IMEO MARS, EMIT) can be published more freely; check each licence.

---

## References

See the [README](README.md#references): Varon et al. (2018, 2021) on IME and the Sentinel-2 retrievals, Gorroño et al. (2023) on detection limits and wind error, Lauvaux et al. (2022) on ultra-emitters, Thorpe et al. (2023) on EMIT attribution, and Solberg et al. (1999) and Brekke & Solberg (2005) on SAR oil-spill detection.
