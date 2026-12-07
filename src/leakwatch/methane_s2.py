"""Methane plume detection and quantification from Sentinel-2 SWIR bands.

Implements the band-ratio retrievals of Varon et al. (2021) and the integrated mass
enhancement (IME) source-rate method of Varon et al. (2018):

* **MBSP** (multi-band, single-pass): methane absorbs strongly in band 12 (~2200 nm) and
  weakly in band 11 (~1600 nm). Scaling B12 to B11 over the scene and taking the
  fractional difference isolates methane absorption, with the scaling ``c`` fitted by
  least squares across the scene. Varon et al. write ``dR = (c*B12 - B11) / B11``
  (negative over plumes); this module returns ``-dR`` so plumes are positive.
* **MBMP** (multi-band, multi-pass): subtracting the MBSP signal of a plume-free reference
  date of the same site removes most surface artefacts. Varon et al. (2021) found this
  the most robust variant, quantifying sources down to about 3 t/h over quasi-homogeneous
  surfaces.

Converting ``dR`` to a methane column enhancement needs a radiative-transfer sensitivity
for the scene geometry and atmosphere. This module takes that factor as an explicit input
(``sensitivity``, fractional reflectance change per mol/m2) and never assumes a default.
Likewise, the effective wind ``U_eff`` relation must be calibrated for the instrument and
pixel size (Varon et al. 2018); the coefficients are required arguments.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import ndimage

CH4_KG_PER_MOL = 0.01604


def mbsp(b11: np.ndarray, b12: np.ndarray, mask: np.ndarray | None = None) -> np.ndarray:
    """Fractional methane absorption signal from a single scene (negative = absorption).

    Returned sign convention: values are **positive where methane absorbs**, i.e.
    ``(B11 - c*B12) / B11`` with ``c = sum(B11*B12) / sum(B12^2)`` over valid pixels.
    """
    valid = np.isfinite(b11) & np.isfinite(b12) & (b11 > 0)
    if mask is not None:
        valid &= mask
    c = np.sum(b11[valid] * b12[valid]) / np.sum(b12[valid] ** 2)
    with np.errstate(divide="ignore", invalid="ignore"):
        return (b11 - c * b12) / b11


def mbmp(b11, b12, b11_ref, b12_ref) -> np.ndarray:
    """Multi-pass signal: MBSP of the target date minus MBSP of a plume-free reference date."""
    return mbsp(b11, b12) - mbsp(b11_ref, b12_ref)


def column_enhancement(signal: np.ndarray, sensitivity: float) -> np.ndarray:
    """Methane column enhancement (mol/m2) from the fractional signal.

    ``sensitivity`` is the fractional band-12 reflectance decrease per mol/m2 of methane,
    from a radiative-transfer calculation for the scene (solar/viewing geometry, surface,
    atmosphere). The linear relation is a small-signal approximation.
    """
    if not sensitivity > 0:
        raise ValueError("sensitivity must be a positive radiative-transfer factor")
    return signal / sensitivity


def robust_z(x: np.ndarray) -> np.ndarray:
    """(x - median) / (1.4826 * MAD). Returns zeros for a constant or empty field, where
    no pixel stands out, instead of dividing by zero."""
    x = np.asarray(x, float)
    if not np.isfinite(x).any():
        return np.zeros_like(x)
    med = np.nanmedian(x)
    mad = 1.4826 * np.nanmedian(np.abs(x - med))
    if not mad > 0:
        return np.zeros_like(x)
    return (x - med) / mad


def plume_mask(enhancement: np.ndarray, z_threshold: float = 3.0, min_pixels: int = 10,
               source_rc: tuple | None = None, smooth: float = 1.0) -> np.ndarray:
    """Boolean plume mask: lightly smoothed robust z-score above threshold, connected pixels.

    If ``source_rc`` (row, col of the suspected source) is given, keep the connected
    component nearest to it; otherwise keep the largest component.
    """
    field = ndimage.gaussian_filter(np.nan_to_num(enhancement), smooth) if smooth else enhancement
    lab, n = ndimage.label(robust_z(field) > z_threshold, structure=np.ones((3, 3)))
    if n == 0:
        return np.zeros_like(lab, bool)
    sizes = ndimage.sum(np.ones_like(lab), lab, index=range(1, n + 1))
    keep = [i + 1 for i, s in enumerate(sizes) if s >= min_pixels]
    if not keep:
        return np.zeros_like(lab, bool)
    if source_rc is None:
        best = max(keep, key=lambda i: sizes[i - 1])
    else:
        rr, cc = np.indices(lab.shape)
        dist = {i: np.min(np.hypot(rr[lab == i] - source_rc[0], cc[lab == i] - source_rc[1])) for i in keep}
        best = min(dist, key=dist.get)
    return lab == best


@dataclass
class PlumeEstimate:
    ime_kg: float           # integrated mass enhancement
    length_m: float         # plume length scale L = sqrt(area)
    u_eff_m_s: float        # effective wind speed
    rate_kg_h: float        # source rate Q
    n_pixels: int


def ime_source_rate(enhancement_mol_m2: np.ndarray, mask: np.ndarray, pixel_size_m: float,
                    u10_m_s: float, ueff_slope: float, ueff_intercept: float) -> PlumeEstimate:
    """IME method: Q = U_eff * IME / L, with U_eff = slope * U10 + intercept.

    ``ueff_slope`` / ``ueff_intercept`` must come from a calibration for your instrument and
    pixel size (e.g. large-eddy simulations, as in Varon et al. 2018). There is no default
    because an uncalibrated relation would silently bias every rate.
    """
    area = pixel_size_m ** 2
    ime = float(np.nansum(enhancement_mol_m2[mask]) * area * CH4_KG_PER_MOL)
    L = float(np.sqrt(mask.sum() * area))
    u_eff = ueff_slope * u10_m_s + ueff_intercept
    q = u_eff * ime / L * 3600.0 if L > 0 else float("nan")
    return PlumeEstimate(ime, L, u_eff, q, int(mask.sum()))


def plume_axis_bearing(mask: np.ndarray, pixel_size_m: float = 20.0):
    """Centroid (row, col) and axis orientation (degrees, 0 = north/up, clockwise) of a mask."""
    r, c = np.nonzero(mask)
    cy, cx = r.mean(), c.mean()
    cov = np.cov(np.vstack([c - cx, -(r - cy)]))
    w, v = np.linalg.eigh(cov)
    ex, ey = v[:, np.argmax(w)]
    bearing = (np.degrees(np.arctan2(ex, ey)) + 360) % 180
    return (cy, cx), bearing
