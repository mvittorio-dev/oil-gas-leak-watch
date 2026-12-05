"""Synthetic scenes with known truth, for tests, demos and teaching.

Nothing here is real data. Scenes are built so that each method can be checked against a
known answer (plume mass, slick location, emitter positions).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import ndimage

from .methane_s2 import CH4_KG_PER_MOL


def smooth_field(shape, scale, rng, lo, hi):
    f = ndimage.gaussian_filter(rng.normal(size=shape), scale)
    f = (f - f.min()) / (f.max() - f.min())
    return lo + (hi - lo) * f


def methane_scene(shape=(160, 160), pixel_m=20.0, rate_kg_h=8000.0, u_eff=3.0, wind_to_deg=60.0,
                  sensitivity=0.4, noise=0.002, seed=0):
    """Sentinel-2-like B11/B12 pair with a methane plume, plus a plume-free reference pass.

    The plume is a steady Gaussian puff integrated along the wind; its total mass equals
    ``rate * L / u_eff`` by construction so the IME method can be checked.
    Returns dict with b11, b12, b11_ref, b12_ref, true enhancement (mol/m2), source (row, col).
    """
    rng = np.random.default_rng(seed)
    ny, nx = shape
    surf = smooth_field(shape, 12, rng, 0.20, 0.35)
    ratio = smooth_field(shape, 20, rng, 0.85, 0.95)
    b11 = surf.copy()
    b12 = surf * ratio
    src = (ny // 2 + 25, nx // 2 - 35)
    rr, cc = np.indices(shape)
    th = np.radians(wind_to_deg)
    along = (cc - src[1]) * np.sin(th) - (rr - src[0]) * np.cos(th)
    across = (cc - src[1]) * np.cos(th) + (rr - src[0]) * np.sin(th)
    sigma = 1.5 + 0.18 * np.clip(along, 0, None)
    plume = np.where(along > 0, np.exp(-0.5 * (across / sigma) ** 2) / sigma, 0.0)
    plume *= np.exp(-np.clip(along, 0, None) / 60.0)
    length_px = 60.0
    target_kg = rate_kg_h / 3600.0 * (length_px * pixel_m) / u_eff
    mol = target_kg / CH4_KG_PER_MOL
    enh = plume / plume.sum() * mol / pixel_m ** 2          # mol/m2
    b12_obs = b12 * (1 - sensitivity * enh) + rng.normal(0, noise, shape)
    b11_obs = b11 + rng.normal(0, noise, shape)
    b11_ref = b11 + rng.normal(0, noise, shape)
    b12_ref = b12 + rng.normal(0, noise, shape)
    return {"b11": b11_obs, "b12": b12_obs, "b11_ref": b11_ref, "b12_ref": b12_ref,
            "enhancement": enh, "true_ime_kg": float(enh.sum() * pixel_m ** 2 * CH4_KG_PER_MOL),
            "source_rc": src, "pixel_m": pixel_m, "sensitivity": sensitivity, "rate_kg_h": rate_kg_h}


def sar_scene(shape=(400, 400), enl=4.4, seed=1):
    """Sentinel-1-like sigma0 (linear) with gamma speckle, one elongated oil slick and one
    compact low-wind look-alike. Returns sigma0, wind field (m/s) and truth masks."""
    rng = np.random.default_rng(seed)
    base_db = -18 + 1.5 * smooth_field(shape, 40, rng, -1, 1)
    wind = 7.0 + smooth_field(shape, 50, rng, -1, 1)
    rr, cc = np.indices(shape)
    # slick: thin, elongated, rotated ellipse (-7 dB)
    x, y = cc - 140, rr - 120
    a = np.radians(35)
    u, v = x * np.cos(a) + y * np.sin(a), -x * np.sin(a) + y * np.cos(a)
    slick = (u / 90) ** 2 + (v / 7) ** 2 < 1
    # look-alike: compact low-wind patch (-5 dB, wind 1.5 m/s)
    look = (cc - 300) ** 2 / 35 ** 2 + (rr - 300) ** 2 / 28 ** 2 < 1
    db = base_db.copy()
    db[slick] -= 7.0
    db[look] -= 5.0
    wind[look] = 1.5
    speckle = rng.gamma(enl, 1.0 / enl, shape)
    return {"sigma0": 10 ** (db / 10) * speckle, "wind": wind, "slick": slick, "lookalike": look}


def detections_table(seed=2):
    """Mixed-provider detection tables (different column names) around three emitters."""
    rng = np.random.default_rng(seed)
    emitters = [(5.95, 31.80, 2500), (6.12, 31.65, 900), (6.30, 31.95, 5000)]
    days = pd.date_range("2026-01-05", periods=60, freq="5D", tz="UTC")
    a, b = [], []
    for k, (lon, lat, q) in enumerate(emitters):
        p_detect = [0.8, 0.15, 0.5][k]
        for t in days:
            if rng.random() < p_detect:
                a.append({"plume_id": f"A{len(a)}", "plume_longitude": lon + rng.normal(0, 0.002),
                          "plume_latitude": lat + rng.normal(0, 0.002), "acquisition_time": t,
                          "emission_rate_kg_h": q * rng.lognormal(0, 0.3), "instrument": "S2-MSI"})
            if rng.random() < p_detect / 2:
                b.append({"id": f"B{len(b)}", "Longitude": lon + rng.normal(0, 0.003),
                          "Latitude": lat + rng.normal(0, 0.003), "datetime": t + pd.Timedelta(hours=3),
                          "emission_t_h": q / 1000 * rng.lognormal(0, 0.3)})
    assets = pd.DataFrame({"asset_id": ["WP-01", "CS-07", "WP-22", "WP-30"],
                           "lon": [5.951, 6.118, 6.301, 6.05], "lat": [31.799, 31.651, 31.951, 31.70],
                           "asset_type": ["well pad", "compressor", "well pad", "well pad"]})
    return pd.DataFrame(a), pd.DataFrame(b), assets
