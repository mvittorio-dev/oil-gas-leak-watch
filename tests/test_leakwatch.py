import numpy as np
import pandas as pd
import pytest

from leakwatch import (attribute, column_enhancement, combine, dark_spots, hotspots, ime_source_rate,
                       mbmp, mbsp, normalize, persistent_sources, plume_mask, score_spots,
                       spot_features, train_classifier)
from leakwatch.cli import create_service, main
from leakwatch.gis_layers import build_layer
from leakwatch.methane_s2 import plume_axis_bearing
from leakwatch.sar_slicks import to_db
from leakwatch import synthetic as S


@pytest.fixture(scope="module")
def scene():
    return S.methane_scene()


def _estimate(scene, multipass=True):
    sig = (mbmp(scene["b11"], scene["b12"], scene["b11_ref"], scene["b12_ref"]) if multipass
           else mbsp(scene["b11"], scene["b12"]))
    enh = column_enhancement(sig, scene["sensitivity"])
    m = plume_mask(enh, z_threshold=2.5, min_pixels=10, source_rc=scene["source_rc"])
    return enh, m, ime_source_rate(enh, m, scene["pixel_m"], 3.0, 1.0, 0.0)


def test_mbmp_recovers_masked_plume_mass(scene):
    enh, m, est = _estimate(scene)
    masked_truth = scene["enhancement"][m].sum() * scene["pixel_m"] ** 2 * 0.01604
    assert est.ime_kg == pytest.approx(masked_truth, rel=0.15)
    assert m[scene["source_rc"][0], scene["source_rc"][1] + 3] or m.sum() > 100


def test_multipass_beats_single_pass(scene):
    _, m1, _ = _estimate(scene, multipass=False)
    _, m2, _ = _estimate(scene, multipass=True)
    assert m2.sum() > m1.sum()          # reference pass removes surface clutter


def test_rate_is_plausible(scene):
    _, _, est = _estimate(scene)
    assert 0.5 * scene["rate_kg_h"] < est.rate_kg_h < 2 * scene["rate_kg_h"]


def test_plume_direction(scene):
    _, m, _ = _estimate(scene)
    _, bearing = plume_axis_bearing(m)
    assert abs(bearing - 60.0) < 20


def test_requires_explicit_calibration(scene):
    with pytest.raises(ValueError):
        column_enhancement(np.zeros(3), 0.0)
    with pytest.raises(TypeError):
        ime_source_rate(np.zeros((2, 2)), np.ones((2, 2), bool), 20, 3.0)  # no U_eff coefficients


def test_tropomi_hotspots():
    rng = np.random.default_rng(0)
    lat, lon = np.meshgrid(np.linspace(30, 34, 60), np.linspace(4, 8, 60), indexing="ij")
    x = 1900 + 15 * (lat - 32) + rng.normal(0, 6, lat.shape)
    x[40:43, 20:23] += 60
    x[5:10, 50:55] = np.nan
    hs = hotspots(x, lon, lat, k_mad=4)
    assert len(hs) == 1 and abs(hs.iloc[0]["lat"] - lat[41, 21]) < 0.2


def test_sar_detects_slick_and_downweights_lookalike():
    sc = S.sar_scene()
    db = to_db(sc["sigma0"])
    lab, n, bg = dark_spots(db)
    f = spot_features(db, lab, bg, sc["wind"])
    f["score"] = score_spots(f)
    slick = f.loc[f.apply(lambda r: sc["slick"][int(r.row), int(r.col)], axis=1)]
    look = f.loc[f.apply(lambda r: sc["lookalike"][int(r.row), int(r.col)], axis=1)]
    assert len(slick) == 1 and len(look) == 1
    assert slick["score"].iat[0] > 0.6 > look["score"].iat[0]


def test_classifier_trains():
    rng = np.random.default_rng(1)
    n = 80
    oil = rng.random(n) < 0.5
    f = pd.DataFrame({"area_px": rng.integers(50, 3000, n), "complexity": rng.uniform(1, 3, n),
                      "contrast_db": np.where(oil, 6, 3) + rng.normal(0, 0.5, n),
                      "elongation": np.where(oil, 6, 1.5) + rng.normal(0, 0.5, n),
                      "spot_std_db": rng.uniform(1, 3, n), "wind_m_s": np.where(oil, 7, 2.0)})
    clf = train_classifier(f, oil)
    assert (score_spots(f, clf).round() == oil).mean() > 0.95


def test_normalize_and_sources():
    a, b, assets = S.detections_table()
    na, used = normalize(a, "A")
    nb, _ = normalize(b, "B")
    assert used["lon"] == "plume_longitude" and nb["rate_kg_h"].median() > 100   # t/h -> kg/h
    det = combine(na, nb)
    src = persistent_sources(det, radius_km=1.0)
    assert len(src) == 3 and src["persistent"].sum() >= 2
    att = attribute(det, assets, max_km=1.0)
    assert att["asset_id"].notna().mean() > 0.95
    with pytest.raises(ValueError):
        normalize(pd.DataFrame({"foo": [1]}), "X")


def test_upwind_check():
    assets = pd.DataFrame({"asset_id": ["UP", "DOWN"], "lon": [0.0, 0.010], "lat": [0.0, 0.0]})
    det = pd.DataFrame({"lon": [0.005], "lat": [0.0], "wind_from": [270.0]})  # wind blows to the east
    out = attribute(det, assets, max_km=2, wind_from_deg="wind_from")
    assert out["asset_id"].iat[0] == "UP"


def test_layers_and_service():
    for lid, geom in [("methane_detections", "Point"), ("emission_sources", "Point"), ("oil_slicks", "Polygon")]:
        fc = build_layer(lid)
        assert fc["features"] and fc["features"][0]["geometry"]["type"] == geom
    from fastapi.testclient import TestClient
    c = TestClient(create_service())
    ids = [col["id"] for col in c.get("/collections").json()["collections"]]
    assert ids == ["methane_detections", "emission_sources", "oil_slicks"]
    page = c.get("/collections/oil_slicks/items").json()
    assert page["numberMatched"] == 2


def test_cli(tmp_path):
    a, b, _ = S.detections_table()
    a.to_csv(tmp_path / "a.csv", index=False)
    b.to_csv(tmp_path / "b.csv", index=False)
    assert main(["normalize", str(tmp_path / "det.csv"), f"A={tmp_path/'a.csv'}", f"B={tmp_path/'b.csv'}"]) == 0
    assert main(["sources", str(tmp_path / "det.csv"), str(tmp_path / "src.csv")]) == 0
    assert main(["export", str(tmp_path / "layers")]) == 0
    assert (tmp_path / "layers" / "oil_slicks.geojson").exists()


def test_calibration_presets():
    from leakwatch.calibration import (preset_table, s2_sensitivity, solar_zenith, ueff, wind_scenarios)
    assert s2_sensitivity(40, 0, "S2A") == pytest.approx(0.029 / 0.65)
    assert s2_sensitivity(60, 0, "S2A") > s2_sensitivity(20, 0, "S2A")      # longer light path
    assert 20 < solar_zenith(31.9, 196) < 26 and solar_zenith(31.9, 15) > 50
    assert ueff(4.0) == pytest.approx(0.33 * 4 + 0.45)
    w = wind_scenarios(4.0)
    assert w["low"] < w["central"] < w["high"]
    with pytest.raises(ValueError):
        s2_sensitivity(80)
    with pytest.raises(ValueError):
        s2_sensitivity(30, satellite="S2C")
    assert {"sensitivity_S2A", "sensitivity_S2B"} <= set(preset_table().columns)


def test_flat_or_empty_field_has_no_plume():
    import warnings
    import numpy as np
    from leakwatch.methane_s2 import plume_mask
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        assert plume_mask(np.zeros((40, 40))).sum() == 0
        assert plume_mask(np.full((40, 40), np.nan)).sum() == 0


def test_detection_without_coordinates_is_not_attributed():
    import numpy as np
    import pandas as pd
    from leakwatch.attribution import attribute, persistent_sources
    assets = pd.DataFrame({"asset_id": ["A"], "lon": [6.0], "lat": [31.8]})
    det = pd.DataFrame({"lon": [np.nan, 6.001], "lat": [np.nan, 31.801]})
    out = attribute(det, assets)
    assert out["asset_id"].isna().tolist() == [True, False] and out["asset_id"].iat[1] == "A"
    assert attribute(det, assets.iloc[:0])["asset_id"].isna().all()
    empty = persistent_sources(pd.DataFrame({"lon": [], "lat": [], "time": [], "provider": [], "rate_kg_h": []}))
    assert empty.empty and "persistent" in empty
