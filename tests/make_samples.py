"""
Make small synthetic files that imitate what the CDS delivers, to test
ERA5-EVE without downloading anything. Values are chosen so that the right
answer is known exactly (e.g. 1 mm of rain every hour).

    python tests/make_samples.py [output folder]     (default tests/samples)

Files written
-------------
era5_hourly_dateline.grib  ERA5 class=ea stream=oper GRIB1: t2m (analysis) and
                           tp (forecast from 06/18 UTC, steps 1-12, 1 mm per hour),
                           2 days, box 170°E-170°W (crosses the 180° meridian, 0..360).
land_hourly_tp.grib        ERA5-Land class=l5 GRIB1, tp accumulated from 00 UTC
                           (1 mm per hour -> value = hours since 00 UTC), 3 days.
new_cds_monthly.nc         new CDS NetCDF4: valid_time, expver strings, GRIB_paramId,
                           t2m + tp monthly means (tp in m/day), 0.1° grid.
legacy_monthly.nc          legacy NetCDF: time + expver dimension (1 / 5), lon 0..360.
cds_split.zip              zip with two NetCDF files (stepType instant / accum).
daily_stats.zip            ERA5 daily statistics: t2m daily_mean / daily_maximum and
                           tp daily_sum, one file per variable and statistic.
pressure_levels_ens.nc     pressure_level (850, 500) and ensemble number (3 members).
land_daily_00utc/          ERA5-Land tp at 00 UTC only (daily_plan layout).
"""
import os
import sys
import zipfile

import numpy as np
import pandas as pd
import xarray as xr

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "samples")
os.makedirs(OUT, exist_ok=True)


def _grib_msg(f, pid, cls, stream, typ, date, time_h, step_start, step_end, lat0, lon0, nlat, nlon, d, values,
              step_type="instant"):
    import eccodes as ec
    h = ec.codes_grib_new_from_samples("regular_ll_sfc_grib1")
    for k, v in [("centre", "ecmf"), ("localDefinitionNumber", 1), ("class", cls), ("stream", stream),
                 ("expver", "0001"), ("type", typ), ("paramId", pid)]:
        ec.codes_set(h, k, v)
    ec.codes_set(h, "dataDate", int(date))
    ec.codes_set(h, "dataTime", int(time_h) * 100)
    if step_type == "accum":
        ec.codes_set(h, "stepType", "accum")
        ec.codes_set(h, "startStep", int(step_start))
        ec.codes_set(h, "endStep", int(step_end))
    else:
        ec.codes_set(h, "step", int(step_end))
    for k, v in [("Ni", nlon), ("Nj", nlat), ("latitudeOfFirstGridPointInDegrees", lat0),
                 ("longitudeOfFirstGridPointInDegrees", lon0),
                 ("latitudeOfLastGridPointInDegrees", lat0 - (nlat - 1) * d),
                 ("longitudeOfLastGridPointInDegrees", lon0 + (nlon - 1) * d),
                 ("iDirectionIncrementInDegrees", d), ("jDirectionIncrementInDegrees", d)]:
        ec.codes_set(h, k, v)
    ec.codes_set(h, "bitsPerValue", 24)
    ec.codes_set_values(h, np.asarray(values, float).ravel())
    ec.codes_write(h, f)
    ec.codes_release(h)


def era5_hourly_grib():
    path = os.path.join(OUT, "era5_hourly_dateline.grib")
    lat0, lon0, nlat, nlon, d = -10.0, 170.0, 5, 81, 0.25     # 170E .. 190E (= 170W)
    with open(path, "wb") as f:
        for day in pd.date_range("2020-01-01", "2020-01-02"):
            for hh in range(24):
                field = np.full((nlat, nlon), 273.15 + 20 + hh / 10.0)
                _grib_msg(f, 167, "ea", "oper", "an", day.strftime("%Y%m%d"), hh, 0, 0, lat0, lon0, nlat, nlon, d, field)
        # tp: forecasts from 06 and 18 UTC, steps 1..12, 1 mm each hour (0.001 m)
        for base in pd.date_range("2019-12-31 18:00", "2020-01-02 18:00", freq="12h"):
            for s in range(1, 13):
                _grib_msg(f, 228, "ea", "oper", "fc", base.strftime("%Y%m%d"), base.hour, s - 1, s,
                          lat0, lon0, nlat, nlon, d, np.full((nlat, nlon), 0.001), step_type="accum")
    return path


def land_hourly_grib():
    path = os.path.join(OUT, "land_hourly_tp.grib")
    lat0, lon0, nlat, nlon, d = -33.0, -71.0, 4, 5, 0.1
    with open(path, "wb") as f:
        for day in pd.date_range("2020-01-01", "2020-01-03"):
            for s in range(1, 25):     # accumulated from 00 UTC: step 1..24
                _grib_msg(f, 228, "l5", "oper", "fc", day.strftime("%Y%m%d"), 0, 0, s, lat0, lon0, nlat, nlon, d,
                          np.full((nlat, nlon), 0.001 * s), step_type="accum")
    return path


def _grid(lat0=-30.0, lon0=-72.0, nlat=6, nlon=8, d=0.1):
    return lat0 - d * np.arange(nlat), lon0 + d * np.arange(nlon)


def new_cds_monthly():
    lat, lon = _grid()
    t = pd.date_range("1991-01-01", "2020-12-01", freq="MS")
    rng = np.random.default_rng(1)
    t2m = 288.0 + 5 * np.cos(2 * np.pi * (t.month.values - 1) / 12)[:, None, None] + \
        0.03 * (t.year.values - 1991)[:, None, None] + rng.normal(0, 0.2, (t.size, lat.size, lon.size))
    tp = np.full((t.size, lat.size, lon.size), 0.002)          # 2 mm/day
    ds = xr.Dataset(
        {"t2m": (("valid_time", "latitude", "longitude"), t2m.astype("float32"),
                 {"GRIB_paramId": 167, "units": "K", "long_name": "2 metre temperature", "GRIB_stepType": "avgua"}),
         "tp": (("valid_time", "latitude", "longitude"), tp.astype("float32"),
                {"GRIB_paramId": 228, "units": "m", "long_name": "Total precipitation", "GRIB_stepType": "avgad"})},
        coords={"valid_time": t, "latitude": lat, "longitude": lon, "number": 0,
                "expver": ("valid_time", np.where(t.year == 2020, "0005", "0001"))},
        attrs={"GRIB_centre": "ecmf", "Conventions": "CF-1.7"})
    path = os.path.join(OUT, "new_cds_monthly.nc")
    ds.to_netcdf(path)
    return path


def legacy_monthly():
    lat, lon = _grid(lon0=288.0)        # 0..360 longitudes
    t = pd.date_range("2018-01-01", "2020-12-01", freq="MS")
    v = np.full((t.size, 2, lat.size, lon.size), np.nan, "float32")
    v[t.year < 2020, 0] = 0.003
    v[t.year == 2020, 1] = 0.004        # last year only in expver 5 (ERA5T)
    ds = xr.Dataset({"tp": (("time", "expver", "latitude", "longitude"), v, {"units": "m"})},
                    coords={"time": t, "expver": [1, 5], "latitude": lat, "longitude": lon})
    path = os.path.join(OUT, "legacy_monthly.nc")
    ds.to_netcdf(path, format="NETCDF3_64BIT")
    return path


def cds_split_zip():
    src = xr.open_dataset(os.path.join(OUT, "new_cds_monthly.nc"))
    a = os.path.join(OUT, "data_stream-moda_stepType-avgua.nc")
    b = os.path.join(OUT, "data_stream-moda_stepType-avgad.nc")
    src[["t2m"]].to_netcdf(a)
    src[["tp"]].to_netcdf(b)
    src.close()
    path = os.path.join(OUT, "cds_split.zip")
    with zipfile.ZipFile(path, "w") as z:
        z.write(a, os.path.basename(a))
        z.write(b, os.path.basename(b))
    os.remove(a)
    os.remove(b)
    return path


def daily_stats_zip():
    lat, lon = _grid(lat0=-62.0, lon0=-60.0, nlat=4, nlon=4, d=0.25)
    t = pd.date_range("2000-01-01", "2001-12-31", freq="D")
    files = []
    for var, stat, val, units, pid in (("t2m", "daily_mean", 270.0, "K", 167), ("t2m", "daily_maximum", 275.0, "K", 167),
                                       ("tp", "daily_sum", 0.005, "m", 228)):
        ds = xr.Dataset({var: (("valid_time", "latitude", "longitude"),
                               np.full((t.size, lat.size, lon.size), val, "float32"),
                               {"units": units, "GRIB_paramId": pid})},
                        coords={"valid_time": t, "latitude": lat, "longitude": lon})
        p = os.path.join(OUT, f"{var}_0_{stat}.nc")
        ds.to_netcdf(p)
        files.append(p)
    path = os.path.join(OUT, "daily_stats.zip")
    with zipfile.ZipFile(path, "w") as z:
        for p in files:
            z.write(p, os.path.basename(p))
            os.remove(p)
    return path


def pressure_levels_ens():
    lat, lon = _grid(lat0=10.0, lon0=0.0, nlat=3, nlon=3, d=0.5)
    t = pd.date_range("2020-01-01", periods=48, freq="h")
    v = np.zeros((t.size, 3, 2, lat.size, lon.size), "float32")
    v[:, :, 0] = 280.0 + np.arange(3)[None, :, None, None]       # 850 hPa, members 280, 281, 282
    v[:, :, 1] = 250.0
    ds = xr.Dataset({"t": (("valid_time", "number", "pressure_level", "latitude", "longitude"), v,
                           {"units": "K", "GRIB_paramId": 130})},
                    coords={"valid_time": t, "number": [0, 1, 2], "pressure_level": [850.0, 500.0],
                            "latitude": lat, "longitude": lon})
    path = os.path.join(OUT, "pressure_levels_ens.nc")
    ds.to_netcdf(path)
    return path


def land_daily_00utc():
    folder = os.path.join(OUT, "land_daily_00utc", "tp_00utc")
    os.makedirs(folder, exist_ok=True)
    lat, lon = _grid()
    for y in (2001, 2002):
        t = pd.date_range(f"{y}-01-01", f"{y}-12-31", freq="D")
        ds = xr.Dataset({"tp": (("valid_time", "latitude", "longitude"),
                                np.full((t.size, lat.size, lon.size), 0.004, "float32"),
                                {"units": "m", "GRIB_paramId": 228})},
                        coords={"valid_time": t, "latitude": lat, "longitude": lon})
        ds.to_netcdf(os.path.join(folder, f"tp_{y}.nc"))
    return os.path.dirname(folder)


if __name__ == "__main__":
    for fn in (era5_hourly_grib, land_hourly_grib, new_cds_monthly, legacy_monthly, cds_split_zip,
               daily_stats_zip, pressure_levels_ens, land_daily_00utc):
        print("wrote", fn())
