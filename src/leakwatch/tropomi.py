"""Regional methane hotspot screening on gridded TROPOMI (Sentinel-5P) XCH4.

TROPOMI's ~5.5 x 7 km pixels cannot resolve facilities, but daily global coverage makes
it the tip-off sensor for very large releases ("ultra-emitters", Lauvaux et al. 2022) that
higher-resolution sensors (Sentinel-2, EMIT, GHGSat) then pinpoint. This module removes
the regional background with a wide median filter and flags connected clusters of
anomalously high XCH4.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import ndimage


def xch4_anomaly(xch4_ppb: np.ndarray, background_window: int = 15) -> np.ndarray:
    """XCH4 minus a moving-median background (ppb); NaNs (clouds, no data) are preserved."""
    filled = np.where(np.isfinite(xch4_ppb), xch4_ppb, np.nanmedian(xch4_ppb))
    bg = ndimage.median_filter(filled, size=background_window, mode="nearest")
    out = xch4_ppb - bg
    out[~np.isfinite(xch4_ppb)] = np.nan
    return out


def hotspots(xch4_ppb: np.ndarray, lon: np.ndarray, lat: np.ndarray, k_mad: float = 4.0,
             min_pixels: int = 2, background_window: int = 15) -> pd.DataFrame:
    """Clusters whose anomaly exceeds ``k_mad`` robust standard deviations.

    ``lon`` / ``lat`` are 2-D arrays of pixel centres. Returns one row per cluster with
    centroid, pixel count, peak and mean anomaly (ppb).
    """
    anom = xch4_anomaly(xch4_ppb, background_window)
    med = np.nanmedian(anom)
    sd = 1.4826 * np.nanmedian(np.abs(anom - med))
    lab, n = ndimage.label(np.nan_to_num(anom, nan=-np.inf) > med + k_mad * sd, structure=np.ones((3, 3)))
    rows = []
    for i in range(1, n + 1):
        m = lab == i
        if m.sum() < min_pixels:
            continue
        w = anom[m]
        rows.append({"lon": float(np.average(lon[m], weights=w)), "lat": float(np.average(lat[m], weights=w)),
                     "pixels": int(m.sum()), "peak_ppb": float(w.max()), "mean_ppb": float(w.mean())})
    return pd.DataFrame(rows, columns=["lon", "lat", "pixels", "peak_ppb", "mean_ppb"])
