# Learning with oil-gas-leak-watch

These are the questions and exercises I use when teaching with this repo. They are meant for students, but anyone learning satellite methane and oil-spill monitoring is welcome to use them. Each question points to the code where the idea lives. The answer sketches are short and deliberately incomplete: try first, then open them. If you find a better answer or a mistake, please open an issue or a pull request.

**Before you start:** `pip install -e ".[dev]"`, then run `python examples/demo.py`. The exercises use the synthetic scenes in `leakwatch.synthetic`:

- a Sentinel-2-like band 11/band 12 pair with a methane plume of known rate (8 t/h), plus a plume-free reference pass;
- a Sentinel-1-like radar scene with an oil slick and a low-wind look-alike.

**Levels:** ● foundations · ●● working with the code · ●●● open-ended

---

## 1. Seeing methane with a multispectral satellite

### 1.1 ● How can Sentinel-2, which was not designed for methane, see a plume? What are MBSP and MBMP?

*Look at:* `mbsp()`, `mbmp()` and `column_enhancement()` in [`src/leakwatch/methane_s2.py`](src/leakwatch/methane_s2.py).

<details><summary>Answer sketch</summary>

- **The physics.** Methane absorbs strongly near 2,200-2,300 nm (inside band 12) and weakly near 1,600 nm (band 11). A thick enough plume darkens band 12 slightly relative to band 11.
- **MBSP (multi-band, single-pass).** Scale B12 to match B11 across the scene by least squares, then take the fractional difference. Methane shows up as an anomaly. The catch: surfaces whose B11/B12 ratio differs from the scene average (wet soil, some minerals, roofs) look like methane too.
- **MBMP (multi-band, multi-pass).** Subtract the MBSP signal of a *plume-free reference date* over the same site. Persistent surface patterns cancel. Varon et al. (2021) found this the most robust variant.
- **From signal to methane.** A radiative-transfer *sensitivity* (fractional signal per mol/m² of methane) converts the signal into a column enhancement. It depends on sun angle, view angle and atmosphere, which is why the repo requires it explicitly and provides starting values by region and month (`calibration.py`).
- **Limits.** Only large sources (of the order of tonnes per hour), over bright, homogeneous surfaces. Snow, water and dark or wet surfaces fail.
</details>

### 1.2 ●● Single-pass against multi-pass on the synthetic scene

Run MBSP and MBMP on `methane_scene()`, build the plume mask with `plume_mask(..., source_rc=s["source_rc"])`, and plot the masks. Explain why the single-pass mask picks up surface patterns and the multi-pass mask does not. Which mask is larger, and why does that matter for the rate?

---

## 2. From a plume to an emission rate

### 2.1 ● How does the integrated mass enhancement (IME) method estimate a source rate, and where does the uncertainty come from?

*Look at:* `ime_source_rate()`, and `wind_scenarios()` and `ueff()` in [`calibration.py`](src/leakwatch/calibration.py).

<details><summary>Answer sketch</summary>

- **The formula.** Q = U_eff × IME / L.
  - *IME* is the total excess methane mass in the plume mask (enhancement × pixel area × molar mass).
  - *L* is a plume length scale, the square root of the mask area.
  - *U_eff* is an effective wind speed related to the 10 m wind by a calibration. For Sentinel-2 at 20 m, Varon et al. (2021) give U_eff = 0.33·U10 + 0.45.
- **Error sources:**
  - *Wind.* Q is proportional to U_eff, so a 50% wind error is a 50% rate error. Wind is the largest single error for individual plumes (Gorroño et al., 2023). Use reanalysis wind (ERA5) for the image hour, and report a range.
  - *Sensitivity:* the radiative-transfer factor.
  - *Mask:* too small loses mass, too large adds noise.
  - *Retrieval noise:* surface artefacts.
- **One image is a snapshot.** Many large leaks are intermittent, so a rate from a single overpass is not an annual emission.
</details>

### 2.2 ●● How much does the wind matter?

```python
from leakwatch.synthetic import methane_scene
from leakwatch.methane_s2 import mbmp, column_enhancement, plume_mask, ime_source_rate

s = methane_scene()           # true source: 8,000 kg/h
enh = column_enhancement(mbmp(s["b11"], s["b12"], s["b11_ref"], s["b12_ref"]), s["sensitivity"])
mask = plume_mask(enh, source_rc=s["source_rc"])
for u in (2.0, 3.0, 4.0):     # the synthetic scene was built with U_eff = 3 m/s
    print(u, round(ime_source_rate(enh, mask, s["pixel_m"], u, ueff_slope=1.0, ueff_intercept=0.0).rate_kg_h))
```

With the right wind (3 m/s), the estimate is about 8.9 t/h for a true 8.0 t/h. At 2 and 4 m/s it is about 5.9 and 11.9 t/h. How would you report a rate when the wind is uncertain by ±1 m/s? Then repeat with MBSP instead of MBMP and explain the difference.

### 2.3 ●● Seasons and latitude

Using `preset_table()`, explain why the sensitivity is higher in winter at high latitudes, and why that does *not* make winter a good time to look. (Hint: low sun, dark scenes, snow.)

---

## 3. Oil slicks in radar images

### 3.1 ● Why do oil slicks look dark in SAR, and what are the look-alikes?

*Look at:* `dark_spots()`, `spot_features()` and `score_spots()` in [`sar_slicks.py`](src/leakwatch/sar_slicks.py).

<details><summary>Answer sketch</summary>

- **Why slicks are dark.** Radar backscatter from the sea comes from small capillary waves raised by the wind. Oil damps those waves, so a slick is *darker* than the surrounding sea.
- **Look-alikes:**
  - low-wind areas (below about 3 m/s the whole sea is dark);
  - biogenic films (algae);
  - rain cells, upwelling and wind shadows behind land.
- **Features that separate slicks from look-alikes:**
  - contrast with the local background;
  - shape: elongation, sharp edges, straight "tails" from moving ships;
  - local wind speed;
  - context: shipping lanes, platforms, pipelines.

  The code offers a transparent rule-based score and a trainable random forest, and down-weights spots in low wind (Solberg et al., 1999; Brekke & Solberg, 2005).
- **Confirmation.** Needs other evidence: optical imagery, AIS for a candidate polluter, aerial surveillance.
</details>

---

## 4. Combining detections

### 4.1 ●● Attribution and persistent sources

*Look at:* `attribute()` and `persistent_sources()` in [`attribution.py`](src/leakwatch/attribution.py), and `normalize()` in [`detections.py`](src/leakwatch/detections.py).

Explain why attribution checks that an asset lies *upwind* of the plume, not only that it is the nearest one. Then explain why clustering repeated detections into persistent sources is more useful to an operator or regulator than a list of single plumes.

### 4.2 ●●● Tip-off to confirmation

Design a monitoring chain for one basin:

1. TROPOMI hotspots (7 km pixels) as the tip-off.
2. Sentinel-2 or EMIT to find the plume and its source.
3. Attribution to an asset.
4. Notification.

At each step, name the detection limit, the main false-positive source, and what a human must check before anyone is contacted.

---

## 5. Responsible use

- ●●● A satellite detection is a lead, not proof. Write the short note you would send to an operator about a detected plume: what you saw, when, the estimated range, the uncertainty, and what you are asking them to check.
- ●●● Commercial detection data has licence limits. Which results can you publish from open data alone (Copernicus, Carbon Mapper, IMEO MARS, EMIT), and which need permission?

## Further reading

The references in the [README](README.md#references): Varon et al. (2018, 2021) on IME and the Sentinel-2 retrievals, Gorroño et al. (2023) on Sentinel-2 detection limits and wind error, Lauvaux et al. (2022) on ultra-emitters, Thorpe et al. (2023) on EMIT attribution, and Solberg et al. (1999) and Brekke & Solberg (2005) on SAR oil-spill detection.
