"""Oil-slick candidates in Sentinel-1 SAR: dark-spot detection, features, classification.

Follows the three-stage framework established for SAR oil-spill detection (Solberg et al.
1999; reviewed by Brekke & Solberg 2005):

1. **Dark-spot detection.** Oil damps short (Bragg) waves, lowering backscatter. A pixel is
   dark when its sigma0 (dB) is ``k_db`` below the local sea background.
2. **Feature extraction** per spot: area, perimeter complexity, contrast to surroundings,
   elongation, internal texture.
3. **Classification** of slicks versus look-alikes (low-wind areas, biogenic films, rain
   cells). Look-alikes are especially common at low wind, so wind is a key input.

Use VV-polarised, calibrated (sigma0) GRD imagery with land masked. Output is a
**candidate** list for analyst review, not a confirmed spill report.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import ndimage

FEATURES = ["area_px", "complexity", "contrast_db", "elongation", "spot_std_db", "wind_m_s"]


def to_db(sigma0_linear: np.ndarray) -> np.ndarray:
    with np.errstate(divide="ignore"):
        return 10.0 * np.log10(np.clip(sigma0_linear, 1e-6, None))


def dark_spots(sigma0_db: np.ndarray, window: int = 101, k_db: float = 3.0,
               min_pixels: int = 50, smooth: float = 1.5):
    """Label dark spots: smoothed sigma0 at least ``k_db`` below the local mean (window px)."""
    s = ndimage.gaussian_filter(sigma0_db, smooth) if smooth else sigma0_db
    background = ndimage.uniform_filter(sigma0_db, size=window, mode="reflect")
    lab, n = ndimage.label(s < background - k_db)
    if n:
        sizes = ndimage.sum(np.ones_like(lab), lab, index=np.arange(1, n + 1))
        small = np.isin(lab, np.nonzero(sizes < min_pixels)[0] + 1)
        lab[small] = 0
        lab, n = ndimage.label(lab > 0)
    return lab, n, background


def spot_features(sigma0_db: np.ndarray, labels: np.ndarray, background: np.ndarray,
                  wind_m_s: float | np.ndarray = np.nan) -> pd.DataFrame:
    rows = []
    for i in range(1, labels.max() + 1):
        m = labels == i
        if not m.any():
            continue
        area = m.sum()
        perim = (m & ~ndimage.binary_erosion(m)).sum()
        r, c = np.nonzero(m)
        cov = np.cov(np.vstack([r, c])) if area > 2 else np.eye(2)
        ev = np.sort(np.linalg.eigvalsh(cov))
        wind = float(np.nanmean(wind_m_s[m])) if np.ndim(wind_m_s) else float(wind_m_s)
        rows.append({"spot": i, "area_px": int(area),
                     "complexity": float(perim / (2 * np.sqrt(np.pi * area))),
                     "contrast_db": float(np.mean(background[m] - sigma0_db[m])),
                     "elongation": float(np.sqrt(ev[1] / max(ev[0], 1e-9))),
                     "spot_std_db": float(np.std(sigma0_db[m])), "wind_m_s": wind,
                     "row": float(r.mean()), "col": float(c.mean())})
    return pd.DataFrame(rows)


def train_classifier(features: pd.DataFrame, is_oil, random_state: int = 0):
    """Random forest on spot features. Train on analyst-labelled spots from your region."""
    from sklearn.ensemble import RandomForestClassifier
    X = features[FEATURES].fillna(features[FEATURES].median())
    clf = RandomForestClassifier(n_estimators=300, min_samples_leaf=2, random_state=random_state,
                                 class_weight="balanced")
    clf.fit(X, np.asarray(is_oil, int))
    return clf


def score_spots(features: pd.DataFrame, clf=None, low_wind: float = 3.0) -> pd.Series:
    """Oil likelihood in [0, 1]. Without a trained model, a transparent rule-based score:
    elongated, high-contrast spots score higher; spots under low wind are down-weighted."""
    if clf is not None:
        X = features[FEATURES].fillna(features[FEATURES].median())
        return pd.Series(clf.predict_proba(X)[:, 1], index=features.index)
    elong = np.clip((features["elongation"] - 1.5) / 4.0, 0, 1)
    contrast = np.clip((features["contrast_db"] - 2.0) / 6.0, 0, 1)
    wind_ok = np.where(features["wind_m_s"].fillna(6.0) < low_wind, 0.3, 1.0)
    return pd.Series(np.clip((0.55 * elong + 0.45 * contrast) * wind_ok, 0, 1), index=features.index)


def spot_polygon(labels: np.ndarray, spot: int, transform) -> list:
    """Convex-hull outline of a spot as [[lon, lat], ...] using an affine geotransform
    ``(x0, dx, y0, dy)``: lon = x0 + (col + 0.5) * dx, lat = y0 + (row + 0.5) * dy."""
    from scipy.spatial import ConvexHull
    r, c = np.nonzero(labels == spot)
    pts = np.column_stack([c, r]).astype(float)
    hull = pts[ConvexHull(pts).vertices] if len(pts) >= 3 else pts
    x0, dx, y0, dy = transform
    ring = [[x0 + (x + 0.5) * dx, y0 + (y + 0.5) * dy] for x, y in hull]
    return ring + [ring[0]]
