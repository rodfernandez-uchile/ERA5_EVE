"""
Automated tests for ERA5-EVE V5.

    python tests/make_samples.py        (once: writes tests/samples/)
    python -m pytest tests -q

The synthetic files have known answers (e.g. 1 mm of rain per hour gives
24 mm per day). If ERA5_EVE_DATA points to a real file (e.g. data.grib),
extra checks run on it.
"""
import os
import sys

import numpy as np
import pandas as pd
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import ERA5_EVE_V5_core as eve          # noqa: E402
import ERA5_EVE_V5_catalogue as cat     # noqa: E402
import ERA5_EVE_V5_masks as masks       # noqa: E402

S = os.path.join(ROOT, "tests", "samples")
needs_samples = pytest.mark.skipif(not os.path.isdir(S), reason="run tests/make_samples.py first")


def _load(name, **kw):
    inv = eve.inspect(os.path.join(S, name))
    return inv, eve.load(inv, **kw)


def test_catalogue_unique_and_lookup():
    ids = [v.param_id for v in cat.CATALOGUE]
    assert len(ids) == len(set(ids))
    assert cat.lookup(param_id=167).key == "t2m"
    assert cat.lookup("2t").key == "t2m"
    assert cat.lookup("mtpr").key == "avg_tprate"
    assert cat.kind_from_units("J m**-2") == "energy"


def test_detect_step():
    assert eve.detect_step(pd.date_range("2000", periods=48, freq="h")) == "hourly"
    assert eve.detect_step(pd.date_range("2000", periods=40, freq="D")) == "daily"
    assert eve.detect_step(pd.date_range("2000", periods=40, freq="MS")) == "monthly"
    t = pd.DatetimeIndex([pd.Timestamp(2000, m, 1, h) for m in range(1, 4) for h in range(24)])
    assert eve.detect_step(t) == "monthly-by-hour"


@needs_samples
def test_era5_hourly_grib_dateline_and_daily_sum():
    inv, d = _load("era5_hourly_dateline.grib")
    assert inv.product.startswith("ERA5 hourly")
    assert d.meta["tp"]["step"] == "hourly"
    lon = d.variables["tp"].longitude.values
    assert lon.min() == 170 and lon.max() == 190          # kept in 0..360 (crosses 180°)
    day = eve.aggregate(d.variables["tp"], "day", "sum", "hourly")
    assert np.allclose(day.values, 24.0, atol=1e-3)         # 1 mm per hour
    assert pd.Timestamp(day.time.values[0]) == pd.Timestamp("2020-01-01")   # partial 31 Dec dropped


@needs_samples
def test_land_hourly_deaccumulation():
    inv, d = _load("land_hourly_tp.grib")
    assert inv.entries["tp"].convention == "land_hourly"
    tp = d.variables["tp"]
    assert np.allclose(tp.values, 1.0, atol=1e-3)           # every hour 1 mm after de-accumulation
    day = eve.aggregate(tp, "day", "sum", "hourly")
    assert np.allclose(day.values, 24.0, atol=1e-2) and day.time.size == 3


@needs_samples
def test_new_cds_netcdf_monthly_and_trend():
    inv, d = _load("new_cds_monthly.nc")
    assert inv.entries["t2m"].era5t_steps == 12
    assert np.isclose(float(d.variables["tp"].sel(time="2001-02").mean()), 2 * 28, atol=1e-3)  # 2 mm/day x 28 d
    y = eve.aggregate(d.variables["t2m"], "year", "mean", "monthly")
    tr = eve.trend(y, "sen")
    assert np.isclose(float(tr.slope.mean()), 0.3, atol=0.03)  # 0.03 K/yr = 0.3 per decade


@needs_samples
def test_legacy_netcdf_expver_merge():
    _, d = _load("legacy_monthly.nc")
    tp = d.variables["tp"]
    assert tp.time.size == 36 and np.isfinite(tp.values).all()
    assert tp.longitude.values.max() < 0                      # 288..288.7 -> -72..-71.3


@needs_samples
def test_zip_split_and_daily_statistics():
    inv, _ = _load("cds_split.zip")
    assert set(inv.entries) == {"t2m", "tp"}
    inv, d = _load("daily_stats.zip")
    assert {"t2m_max", "t2m_mean", "tp_sum"} <= set(inv.entries)
    assert inv.entries["tp_sum"].convention == "daily_sum"
    assert np.isclose(float(d.variables["tp_sum"].mean()), 5.0)
    assert np.isclose(float(d.variables["t2m_max"].mean()), 275 - 273.15, atol=1e-3)


@needs_samples
def test_pressure_levels_and_ensemble_mean():
    inv, d = _load("pressure_levels_ens.nc")
    assert {"t_850", "t_500"} <= set(inv.entries)
    assert np.isclose(float(d.variables["t_850"].mean()), 281 - 273.15, atol=1e-3)


@needs_samples
def test_land_00utc_folder():
    inv, d = _load("land_daily_00utc")
    tp = d.variables["tp"]
    assert pd.Timestamp(tp.time.values[0]) == pd.Timestamp("2000-12-31")   # 00 UTC 1 Jan = total of 31 Dec
    assert np.isclose(float(tp.mean()), 4.0)


@needs_samples
def test_load_subset_and_mask():
    from shapely.geometry import box
    inv = eve.inspect(os.path.join(S, "new_cds_monthly.nc"))
    d = eve.load(inv, keys=["t2m"], years=(2000, 2005), mask=box(-71.85, -30.35, -71.55, -30.05))
    t = d.variables["t2m"]
    assert pd.DatetimeIndex(t.time.values).year.min() == 2000
    assert 0 < np.isfinite(t.isel(time=0)).sum() < t.isel(time=0).size
    with pytest.raises(MemoryError):
        eve.load(inv, max_mb=1e-6)


def test_kml_reader(tmp_path):
    kml = tmp_path / "p.kml"
    kml.write_text('<?xml version="1.0"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark>'
                   '<name>box</name><Polygon><outerBoundaryIs><LinearRing><coordinates>'
                   '-71,-34,0 -70,-34,0 -70,-33,0 -71,-33,0 -71,-34,0</coordinates></LinearRing>'
                   '</outerBoundaryIs></Polygon></Placemark></Document></kml>')
    g = masks.read_mask(str(kml))
    m = masks.grid_mask(np.array([-33.5, -35.0]), np.array([-70.5, 289.5]), g)
    assert m.tolist() == [[True, True], [False, False]]    # 289.5 = -70.5 (0..360 grid)


def test_country_borders_file():
    f = os.path.join(ROOT, "masks", "countries", "ne_50m_admin_0_countries.geojson")
    names = [n for n, _ in masks.read_features(f)]
    assert "Chile" in names and len(names) > 200


DATA = os.environ.get("ERA5_EVE_DATA")


@pytest.mark.skipif(not DATA or not os.path.exists(DATA or ""), reason="set ERA5_EVE_DATA to data.grib")
def test_real_file_era5land_monthly():
    inv = eve.inspect(DATA)
    assert inv.product.startswith("ERA5-Land monthly")
    d = eve.load(inv)
    tp = d.variables["tp"]
    assert not pd.DatetimeIndex(tp.time.values).duplicated().any()
    assert (pd.DatetimeIndex(tp.time.values).day == 1).all()
    assert float(tp.min()) >= 0


def test_colour_limits():
    v = np.r_[np.arange(100.0), 10000.0, np.nan]            # one extreme cell
    good = v[np.isfinite(v)]
    m, sd = good.mean(), good.std()
    assert eve.colour_limits(v, "minmax") == (0.0, 10000.0)
    lo, hi = eve.colour_limits(v, "stddev", n_std=2)
    assert lo == 0.0                                        # mean - 2 sd < 0: cut to the data
    assert hi == pytest.approx(m + 2 * sd, rel=1e-5) and hi < 10000
    assert eve.colour_limits(v, "stddev", n_std=1)[1] < hi
    lo, hi = eve.colour_limits(v, "percentile")
    assert (lo, hi) == pytest.approx(tuple(np.percentile(good, [2, 98])), rel=1e-5)
    for method in ("percentile", "stddev", "minmax"):       # anomalies: symmetric around zero
        lo, hi = eve.colour_limits(v - 20, method, diverging=True)
        assert lo == -hi and hi > 0
        lo, hi = eve.colour_limits(np.full(5, 7.0), method)  # constant field
        assert hi > lo
    assert eve.colour_limits(np.array([np.nan])) == (0.0, 1.0)
