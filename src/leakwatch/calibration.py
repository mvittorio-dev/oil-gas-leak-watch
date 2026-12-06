"""Starting values for the two calibrations the Sentinel-2 methane method needs.

Nothing here replaces a radiative-transfer run for your scene or a wind calibration for your
instrument. These functions give defensible first values that you can change, and make the
dependence on place, season and weather explicit.

1. Sensitivity (fractional band-12 signal per mol/m2 of methane)

   Varon et al. (2021) report, for nadir view (VZA 0), solar zenith 40 degrees, sea level and a
   background column of 0.65 mol/m2, that doubling the column changes the MBSP signal by
   -0.029 for Sentinel-2A and -0.022 for Sentinel-2B. Dividing by 0.65 mol/m2 gives about
   0.045 and 0.034 per mol/m2. Methane absorption scales with the light path, so for other
   geometries the value is scaled by the two-way air-mass factor
   AMF = 1/cos(SZA) + 1/cos(VZA) relative to the reference AMF (1/cos 40 + 1 = 2.31).
   This optically-thin scaling ignores surface spectra, aerosols, water vapour and terrain
   height; use it for screening, not for reported rates.

2. Effective wind (U_eff = slope * U10 + intercept)

   Varon et al. (2021) calibrated U_eff = 0.33 U10 + 0.45 m/s for Sentinel-2 (20 m pixels)
   from large-eddy simulations. U10 should come from a reanalysis or forecast for the plume
   time (e.g. ERA5 or GEOS-FP). Wind is the largest error source for single plumes over
   homogeneous surfaces (Gorrono et al., 2023), so run several U10 values (``wind_scenarios``).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

S2_REFERENCE = {"S2A": 0.029 / 0.65, "S2B": 0.022 / 0.65}   # per mol/m2 at SZA 40, VZA 0
REFERENCE_AMF = 1 / np.cos(np.radians(40.0)) + 1.0
UEFF_S2_VARON2021 = {"ueff_slope": 0.33, "ueff_intercept": 0.45}
S2_LOCAL_TIME_H = 10.5   # Sentinel-2 descending-node mean local solar time (10:30)

# Example oil and gas regions (approximate centre latitude). Add your own.
REGIONS = {
    "Permian Basin (USA)": 31.9,
    "Hassi Messaoud (Algeria)": 31.7,
    "Korpezhe / South Caspian (Turkmenistan)": 38.5,
    "Kuwait / Basra (Gulf)": 29.5,
    "Niger Delta (Nigeria)": 5.0,
    "Alberta (Canada)": 55.0,
    "West Siberia (Russia)": 61.0,
    "Neuquen / Vaca Muerta (Argentina)": -38.5,
    "Cooper Basin (Australia)": -27.8,
}
MONTHS = {"Jan": 15, "Apr": 105, "Jul": 196, "Oct": 288}


def solar_zenith(lat_deg: float, day_of_year: int, local_solar_hour: float = S2_LOCAL_TIME_H) -> float:
    """Solar zenith angle (degrees) from the standard declination approximation."""
    decl = np.radians(23.44) * np.sin(2 * np.pi * (284 + day_of_year) / 365.0)
    hour_angle = np.radians(15.0 * (local_solar_hour - 12.0))
    lat = np.radians(lat_deg)
    cos_z = np.sin(lat) * np.sin(decl) + np.cos(lat) * np.cos(decl) * np.cos(hour_angle)
    return float(np.degrees(np.arccos(np.clip(cos_z, -1, 1))))


def air_mass_factor(sza_deg: float, vza_deg: float = 0.0) -> float:
    return float(1 / np.cos(np.radians(sza_deg)) + 1 / np.cos(np.radians(vza_deg)))


def s2_sensitivity(sza_deg: float, vza_deg: float = 0.0, satellite: str = "S2A") -> float:
    """Approximate MBSP sensitivity (per mol/m2) scaled from Varon et al. (2021) by AMF.

    Only S2A and S2B have published reference values; for Sentinel-2C or other sensors run a
    radiative-transfer model.
    """
    if satellite not in S2_REFERENCE:
        raise ValueError(f"no published reference for {satellite}; use a radiative-transfer model")
    if sza_deg >= 75:
        raise ValueError("solar zenith >= 75 degrees: too low sun for a reliable SWIR retrieval")
    return S2_REFERENCE[satellite] * air_mass_factor(sza_deg, vza_deg) / REFERENCE_AMF


def ueff(u10: float, slope: float = UEFF_S2_VARON2021["ueff_slope"],
         intercept: float = UEFF_S2_VARON2021["ueff_intercept"]) -> float:
    return slope * u10 + intercept


def wind_scenarios(u10: float, rel_uncertainty: float = 0.5) -> dict:
    """Low / central / high U10 for a sensitivity run (default +/-50%, a cautious spread)."""
    return {"low": max(u10 * (1 - rel_uncertainty), 0.5), "central": u10, "high": u10 * (1 + rel_uncertainty)}


def preset_table(regions: dict = REGIONS, months: dict = MONTHS, vza_deg: float = 5.0) -> pd.DataFrame:
    """Sensitivity by region and month at the Sentinel-2 overpass time (S2A and S2B)."""
    rows = []
    for name, lat in regions.items():
        for m, doy in months.items():
            sza = solar_zenith(lat, doy)
            row = {"region": name, "lat": lat, "month": m, "sza_deg": round(sza, 1)}
            for sat in S2_REFERENCE:
                row[f"sensitivity_{sat}"] = round(s2_sensitivity(sza, vza_deg, sat), 4) if sza < 75 else np.nan
            rows.append(row)
    return pd.DataFrame(rows)
