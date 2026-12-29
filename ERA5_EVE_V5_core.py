"""
ERA5_EVE_V5_core.py  (ERA5-EVE engine, version 5)
================================================
ERA5-EVE = ERA5 Explorer - Visualization - Exporter.

GUI-independent analysis engine for ERA5 / ERA5-Land data from the
Copernicus Climate Data Store, for any region of the world.

  ERA5_EVE_V5_catalogue.py  known variables and CDS datasets
  ERA5_EVE_V5_io.py         inspect + load (GRIB, NetCDF, zip, folders), units
  ERA5_EVE_V5_masks.py      polygon masks (shapefile, GeoJSON, KML/KMZ, drawn)
  ERA5_EVE_V5_core.py       this file: bins, climatology, anomalies, trends,
                            regional / point series, ENSO, export

Everything here can be used from a script or notebook, e.g.

    import ERA5_EVE_V5_core as eve
    inv = eve.inspect("data.grib")          # what is in the file?
    print(inv.text())
    data = eve.load(inv, keys=["t2m"], years=(1950, 2025))
    annual = eve.aggregate(data.variables["t2m"], "year", "mean", data.step("t2m"))
    tr = eve.trend(annual, "sen")

Conventions
-----------
* Every variable is an xarray.DataArray (time, latitude, longitude),
  latitude N->S, longitude -180..180 (0..360 only for boxes that cross
  the 180° meridian), WGS 84.
* Time stamps mark the START of the period a value describes.
* Units after loading: see ERA5_EVE_V5_io (temperature °C, water amounts in
  mm per native step, energy as W m-2, pressure hPa ...).
"""
from __future__ import annotations

import datetime as _dt
import io
import os
import zipfile

import numpy as np
import pandas as pd
import xarray as xr
from scipy import stats as _st

import ERA5_EVE_V5_catalogue as catalogue
from ERA5_EVE_V5_catalogue import VERSION
from ERA5_EVE_V5_io import ClimateData, Inventory, inspect, load, spacing, detect_step  # noqa: F401
from ERA5_EVE_V5_masks import grid_mask, read_mask  # noqa: F401

PROGRAM = "ERA5-EVE"
PROGRAM_LONG = "ERA5-EVE (Explorer - Visualization - Exporter)"

STATISTICS = {
    "sum": "Cumulative (sum)",
    "mean": "Mean",
    "min": "Minimum",
    "max": "Maximum",
    "std": "Standard deviation",
}

# Temporal bins: code -> (label, length in months; None = sub-monthly)
FREQUENCIES = {
    "native": ("Native (as in the file)", None),
    "day": ("Daily", None),
    "month": ("Monthly", 1),
    "season": ("Seasonal (DJF, MAM, JJA, SON)", 3),
    "year": ("Calendar year (Jan–Dec)", 12),
    "hydro": ("Hydrological year", 12),
    "5year": ("5-year bins", 60),
    "decade": ("Decadal bins", 120),
}
SEASON_START = {"DJF": 12, "MAM": 3, "JJA": 6, "SON": 9}
_STEP_RANK = {"hourly": 0, "3-hourly": 1, "6-hourly": 2, "sub-daily": 2, "daily": 3, "monthly": 4,
              "monthly-by-hour": 4, "yearly": 5, "single": 6, "irregular": 3}
_FREQ_RANK = {"day": 3, "month": 4, "season": 4.5, "year": 5, "hydro": 5, "5year": 6, "decade": 7}


def default_hydro_start(lat_centre: float) -> int:
    """April-March in the Southern Hemisphere (e.g. Chile, DGA), October-
    September in the Northern Hemisphere (e.g. USGS water year). Editable."""
    return 4 if lat_centre < 0 else 10


def frequencies_for(step: str) -> list[str]:
    """Bins that make sense for a native step (only coarser bins)."""
    r = _STEP_RANK.get(step, 3)
    return ["native"] + [f for f, fr in _FREQ_RANK.items() if fr > r]


def default_frequency(times, step: str) -> str:
    """A bin size that gives several complete bins for this record length."""
    t = pd.DatetimeIndex(times)
    span = (t.max() - t.min()).days if t.size > 1 else 0
    allowed = frequencies_for(step)
    for f, need in (("year", 2 * 365), ("month", 90), ("day", 3)):
        if f in allowed and span >= need:
            return f
    return "native"


def stats_for(meta: dict) -> list[str]:
    """Statistics that make physical sense for a variable (meta from ClimateData.meta)."""
    if meta.get("summable"):
        return ["sum", "mean", "min", "max", "std"]
    return ["mean", "min", "max", "std"]


# ----------------------------------------------------------------------
# Temporal aggregation
# ----------------------------------------------------------------------
def _bin_labels(times: pd.DatetimeIndex, freq: str, hydro_start: int = 4):
    """Return (bin start timestamps, bin length in months or None for days)."""
    y, m = times.year.values, times.month.values
    if freq == "day":
        return times.floor("D"), None
    if freq == "month":
        return pd.to_datetime(dict(year=y, month=m, day=1)), 1
    if freq == "season":
        sm = np.select([np.isin(m, [12, 1, 2]), np.isin(m, [3, 4, 5]), np.isin(m, [6, 7, 8])], [12, 3, 6], 9)
        sy = np.where(m < 3, y - 1, y)          # Jan/Feb belong to the DJF that started in December
        return pd.to_datetime(dict(year=sy, month=sm, day=1)), 3
    if freq == "year":
        return pd.to_datetime(dict(year=y, month=1, day=1)), 12
    if freq == "hydro":
        sy = np.where(m < hydro_start, y - 1, y)
        return pd.to_datetime(dict(year=sy, month=np.full_like(m, hydro_start), day=1)), 12
    if freq == "5year":
        return pd.to_datetime(dict(year=(y // 5) * 5, month=1, day=1)), 60
    if freq == "decade":
        return pd.to_datetime(dict(year=(y // 10) * 10, month=1, day=1)), 120
    raise ValueError(freq)


def _expected_steps(starts: pd.DatetimeIndex, freq: str, nmonths, step: str) -> np.ndarray:
    """Number of native steps a complete bin holds."""
    ends = starts + (pd.Timedelta(days=1) if freq == "day" else pd.DateOffset(months=nmonths))
    if step in ("monthly", "monthly-by-hour"):
        return np.full(starts.size, nmonths or 1, dtype=float)
    if step == "yearly":
        return np.full(starts.size, (nmonths or 12) / 12.0)
    h = {"hourly": 1, "3-hourly": 3, "6-hourly": 6, "daily": 24}.get(step, 24)
    return np.array([(e - s).total_seconds() / 3600.0 / h for s, e in zip(starts, ends)])


def bin_label(t, freq: str, step: str = "monthly") -> str:
    t = pd.Timestamp(t)
    if freq == "native":
        if step in ("monthly", "monthly-by-hour"):
            return f"{t:%Y-%m}"
        if step == "yearly":
            return f"{t:%Y}"
        if step == "daily" or (t.hour == 0 and t.minute == 0 and step not in ("hourly", "3-hourly", "6-hourly")):
            return f"{t:%Y-%m-%d}"
        return f"{t:%Y-%m-%d %H:%M}"
    if freq == "day":
        return f"{t:%Y-%m-%d}"
    if freq == "month":
        return f"{t:%Y-%m}"
    if freq == "season":
        s = {12: "DJF", 3: "MAM", 6: "JJA", 9: "SON"}[t.month]
        return f"{s} {t.year}/{str(t.year + 1)[2:]}" if s == "DJF" else f"{s} {t.year}"
    if freq == "year":
        return f"{t.year}"
    if freq == "hydro":
        return f"{t:%b} {t.year}/{str(t.year + 1)[2:]}"
    if freq == "5year":
        return f"{t.year}–{t.year + 4}"
    if freq == "decade":
        return f"{t.year}s"
    return str(t)


def aggregate(da: xr.DataArray, freq: str, stat: str, step: str = "monthly",
              season: str | None = None, months: list[int] | None = None,
              years: tuple[int, int] | None = None, min_coverage: float = 1.0,
              hydro_start: int = 4) -> xr.DataArray:
    """Aggregate a (time, lat, lon) array into temporal bins.

    freq   : "native", "day", "month", "season", "year", "hydro", "5year", "decade"
    stat   : "sum", "mean", "min", "max", "std" over the native steps inside
             each bin (e.g. stat="max" of monthly t2m = warmest monthly mean
             of the bin, NOT the absolute Tmax).
    step   : native step of `da` ("hourly", "daily", "monthly", ...)
    season : for freq="season", keep only "DJF"/"MAM"/"JJA"/"SON" (None = all)
    months : keep only these calendar months (native, day and month bins)
    years  : (first, last) year of bins to keep
    min_coverage : fraction of the native steps that must be present for a
             bin to be kept (1.0 = only complete bins).
    """
    if months and freq in ("native", "day", "month"):
        da = da.sel(time=da.time.dt.month.isin(months))
    if freq == "native":
        out = da
    else:
        times = pd.DatetimeIndex(da.time.values)
        labels, nmonths = _bin_labels(times, freq, hydro_start)
        labels = pd.DatetimeIndex(labels)
        uniq = labels.unique()
        expected = _expected_steps(uniq, freq, nmonths, step)
        present = pd.Series(1, index=labels).groupby(level=0).sum().reindex(uniq).values
        keep_bins = uniq[present >= min_coverage * expected - 1e-9]
        mask = labels.isin(keep_bins)
        if not mask.any():
            raise ValueError(f"No complete '{FREQUENCIES[freq][0]}' bins in the data: choose a shorter bin "
                             "or lower the minimum bin coverage.")
        sub = da.isel(time=np.where(mask)[0])
        lab = xr.DataArray(labels[mask].values, dims="time", coords={"time": sub.time}, name="bin")
        g = sub.groupby(lab)
        if stat == "sum":
            out = g.sum(skipna=True, min_count=1)
        elif stat == "std":
            out = g.std(ddof=1)
        else:
            out = getattr(g, stat)(skipna=True)
        out = out.rename(bin="time")
        if freq == "season" and season and season != "All":
            out = out.sel(time=out.time.dt.month == SEASON_START[season])
    if years:
        out = out.sel(time=(out.time.dt.year >= years[0]) & (out.time.dt.year <= years[1]))
    out.attrs = dict(da.attrs)
    out.attrs.update(freq=freq, stat=stat, native_step=step)
    if stat == "std" and freq != "native":
        out.attrs["long_name"] = f"Std. dev. of {da.attrs.get('long_name', '')}"
    out.name = da.name
    return out


def _position_in_year(times, freq, step="monthly"):
    """Climatology key: calendar month, month-day, month-day-hour, season or
    a single key, depending on the bin size (month-day instead of
    day-of-year, so 29 February does not shift the rest of leap years)."""
    t = pd.DatetimeIndex(times)
    if freq in ("month", "season"):
        return t.month.values
    if freq == "day":
        return t.month.values * 100 + t.day.values
    if freq == "native":
        if step in ("monthly", "monthly-by-hour"):
            return t.month.values
        if step == "daily":
            return t.month.values * 100 + t.day.values
        if step in ("hourly", "3-hourly", "6-hourly", "sub-daily"):
            return (t.month.values * 100 + t.day.values) * 100 + t.hour.values
    return np.zeros(t.size, dtype=int)


def _key(agg):
    return xr.DataArray(_position_in_year(agg.time.values, agg.attrs.get("freq", "native"),
                                          agg.attrs.get("native_step", "monthly")),
                        dims="time", coords={"time": agg.time}, name="pos")


def is_sub_annual(agg) -> bool:
    freq = agg.attrs.get("freq", "native")
    if freq == "season":
        return len(np.unique(agg.time.dt.month)) > 1
    if freq in ("day", "month"):
        return True
    if freq == "native":
        return agg.attrs.get("native_step", "monthly") not in ("yearly", "single")
    return False


def climatology(agg: xr.DataArray, baseline: tuple[int, int], stat: str = "mean") -> xr.DataArray:
    """Mean (or std, ddof=1) of the bins whose start year is inside the
    baseline, one value per month / month-day / season (sub-annual bins) or
    a single field. Pass the FULL record so the baseline does not depend on
    the analysis period."""
    t = pd.DatetimeIndex(agg.time.values)
    sel = np.where((t.year >= baseline[0]) & (t.year <= baseline[1]))[0]
    if sel.size == 0:
        raise ValueError(f"No bins inside the baseline {baseline[0]}-{baseline[1]}")
    sub, key = agg.isel(time=sel), _key(agg).isel(time=sel)
    g = sub.groupby(key)
    return g.std("time", ddof=1) if stat == "std" else g.mean("time")


def anomalies(agg: xr.DataArray, baseline: tuple[int, int], relative: bool = False,
              reference: xr.DataArray | None = None) -> xr.DataArray:
    """Anomalies w.r.t. the baseline climatology (absolute, or % if relative).
    reference: the same aggregated variable over the full record."""
    clim = climatology(agg if reference is None else reference, baseline)
    key = _key(agg)
    present = np.isin(key.values, clim.pos.values)
    c = clim.reindex(pos=key.values).rename(pos="time").assign_coords(time=agg.time)
    if not present.all():
        c = c.where(xr.DataArray(present, dims="time", coords={"time": agg.time}))
    out = (agg - c) / c.where(c != 0) * 100 if relative else agg - c
    out.attrs = dict(agg.attrs)
    out.attrs["units"] = "%" if relative else agg.attrs.get("units", "")
    out.attrs["baseline"] = f"{baseline[0]}-{baseline[1]}"
    out.name = agg.name
    return out


# ----------------------------------------------------------------------
# Trends
# ----------------------------------------------------------------------
def decimal_years(times) -> np.ndarray:
    t = pd.DatetimeIndex(times)
    start = pd.to_datetime(dict(year=t.year, month=1, day=1))
    end = pd.to_datetime(dict(year=t.year + 1, month=1, day=1))
    return t.year.values + ((t - start) / (end - start)).values


def _ols(x, Y):
    """Vectorised OLS slope, intercept and two-sided p-value. Y: (n, p)."""
    n = x.size
    xm = x - x.mean()
    ym = Y - Y.mean(0)
    sxx = (xm ** 2).sum()
    slope = (xm[:, None] * ym).sum(0) / sxx
    intercept = Y.mean(0) - slope * x.mean()
    resid = Y - (intercept + slope * x[:, None])
    s2 = (resid ** 2).sum(0) / (n - 2)
    se = np.sqrt(s2 / sxx)
    with np.errstate(divide="ignore", invalid="ignore"):
        tval = slope / se
    p = 2 * _st.t.sf(np.abs(tval), n - 2)
    return slope, intercept, p


def _sen_mk(x, Y, block_bytes=2e8):
    """Theil–Sen slope and Mann–Kendall two-sided p-value (normal
    approximation with tie correction). Y: (n, p) without NaNs."""
    n, p = Y.shape
    i, j = np.triu_indices(n, k=1)
    dx = (x[j] - x[i])[:, None]
    npairs = i.size
    slope = np.empty(p)
    S = np.empty(p)
    block = max(1, int(block_bytes / (8 * npairs)))
    for a in range(0, p, block):
        d = Y[j, a:a + block] - Y[i, a:a + block]
        slope[a:a + block] = np.median(d / dx, axis=0)
        S[a:a + block] = np.sign(d).sum(0)
    intercept = np.median(Y, 0) - slope * np.median(x)
    var = np.full(p, n * (n - 1) * (2 * n + 5) / 18.0)
    Ys = np.sort(Y, axis=0)
    has_ties = (np.diff(Ys, axis=0) == 0).any(0)
    for k in np.where(has_ties)[0]:
        _, c = np.unique(Ys[:, k], return_counts=True)
        c = c[c > 1]
        var[k] -= (c * (c - 1) * (2 * c + 5)).sum() / 18.0
    z = np.where(S > 0, (S - 1) / np.sqrt(var), np.where(S < 0, (S + 1) / np.sqrt(var), 0.0))
    pval = 2 * _st.norm.sf(np.abs(z))
    return slope, intercept, pval, S / npairs


MAX_N_SEN = 400        # Theil–Sen on longer series is slow (pairs grow as n²)
MAX_N_TREND = 20000    # map trends on more steps than this: aggregate first


def trend(agg: xr.DataArray, method: str = "ols", deseasonalize: bool = True,
          baseline: tuple[int, int] = (1991, 2020), reference: xr.DataArray | None = None) -> xr.Dataset:
    """Per-cell linear trend of an aggregated cube. Sub-annual series are
    deseasonalised first (anomalies w.r.t. baseline). Cells with any missing
    value get NaN. Returns Dataset(slope [units/decade], intercept, p_value)."""
    series = agg
    sub_annual = is_sub_annual(agg)
    if deseasonalize and sub_annual:
        series = anomalies(agg, baseline, reference=reference)
    x = decimal_years(series.time.values)
    n = x.size
    if n < 8:
        raise ValueError(f"Only {n} time steps: too short for a trend")
    if n > MAX_N_TREND:
        raise ValueError(f"{n} time steps: aggregate to days, months or years before computing a trend map.")
    Y = series.values.reshape(n, -1).astype("float64")
    ok = np.isfinite(Y).all(0)
    slope = np.full(Y.shape[1], np.nan)
    inter, pval = slope.copy(), slope.copy()
    if ok.any():
        if method == "ols":
            s, b, pv = _ols(x, Y[:, ok])
        elif method == "sen":
            if n > MAX_N_SEN:
                raise ValueError(f"Theil–Sen/Mann–Kendall limited to {MAX_N_SEN} steps (series has {n}). "
                                 "Aggregate to seasons/years first, or use OLS.")
            s, b, pv, _ = _sen_mk(x, Y[:, ok])
        else:
            raise ValueError(method)
        slope[ok], inter[ok], pval[ok] = s, b, pv
    shape = agg.shape[1:]
    coords = dict(latitude=agg.latitude, longitude=agg.longitude)
    units = agg.attrs.get("units", "")
    ds = xr.Dataset(
        dict(slope=(("latitude", "longitude"), (slope * 10).reshape(shape), dict(units=f"{units}/decade")),
             intercept=(("latitude", "longitude"), inter.reshape(shape)),
             p_value=(("latitude", "longitude"), pval.reshape(shape))),
        coords=coords)
    ds.attrs = dict(method="OLS" if method == "ols" else "Theil-Sen + Mann-Kendall", n=n,
                    period=f"{int(x.min())}-{int(x.max())}", deseasonalized=str(deseasonalize and sub_annual))
    return ds


def trend_1d(t, y, method="ols"):
    """Trend of one series. Returns dict(slope_per_decade, intercept, p, n, fitted, method)."""
    x = decimal_years(t)
    ok = np.isfinite(y)
    x, yy = x[ok], np.asarray(y, float)[ok]
    if yy.size < 8:
        return None
    if method == "sen" and yy.size <= MAX_N_SEN:
        s, b, p, _ = _sen_mk(x, yy[:, None])
        s, b, p = s[0], b[0], p[0]
    else:
        method = "ols"
        r = _st.linregress(x, yy)
        s, b, p = r.slope, r.intercept, r.pvalue
    return dict(slope_per_decade=10 * s, intercept=b, p=p, n=int(yy.size),
                fitted=b + s * decimal_years(t), method=method)


# ----------------------------------------------------------------------
# Spatial selection: regions and points
# ----------------------------------------------------------------------
# Optional presets (rough latitude/longitude boxes, NOT official borders).
# Only presets that overlap the loaded data are offered in the GUI.
REGION_PRESETS = {
    "Chile – Norte Grande (17.5–27°S)": (-17.5, -76.0, -27.0, -66.0),
    "Chile – Norte Chico (27–32°S)": (-27.0, -76.0, -32.0, -68.0),
    "Chile – Centro (32–38°S)": (-32.0, -76.0, -38.0, -69.0),
    "Chile – Sur (38–43.5°S)": (-38.0, -76.0, -43.5, -70.0),
    "Chile – Austral (43.5–56°S)": (-43.5, -76.0, -56.0, -66.0),
    "Antarctic Peninsula (60–75°S, 80–54°W)": (-60.0, -80.0, -75.0, -54.0),
}


def presets_for(bounds) -> list[str]:
    """Presets whose box overlaps (north, west, south, east)."""
    n, w, s, e = bounds
    out = []
    for k, (pn, pw, ps, pe) in REGION_PRESETS.items():
        if pn >= s and ps <= n and pe >= w and pw <= e:
            out.append(k)
    return out


def box_mask(da: xr.DataArray, bbox) -> xr.DataArray:
    n, w, s, e = bbox
    lat, lon = da.latitude, ((da.longitude + 180) % 360) - 180
    w, e = ((w + 180) % 360) - 180, ((e + 180) % 360) - 180 if e != 180 else 180
    inlon = ((lon >= w) & (lon <= e)) if w <= e else ((lon >= w) | (lon <= e))
    return (lat <= n) & (lat >= s) & inlon


def region_mean(agg: xr.DataArray, bbox=None, mask: xr.DataArray | np.ndarray | None = None) -> xr.DataArray:
    """Area-weighted (cos latitude) mean over the valid cells of a region
    (box and/or boolean mask)."""
    sub = agg
    if mask is not None:
        if not isinstance(mask, xr.DataArray):
            mask = xr.DataArray(mask, dims=("latitude", "longitude"),
                                coords={"latitude": agg.latitude, "longitude": agg.longitude})
        sub = sub.where(mask)
    if bbox:
        sub = sub.where(box_mask(sub, bbox))
    w = np.cos(np.deg2rad(sub.latitude))
    out = sub.weighted(w.fillna(0)).mean(("latitude", "longitude"), skipna=True)
    out.attrs = dict(agg.attrs)
    return out


def point_series(agg: xr.DataArray, lat: float, lon: float, search_cells: int = 3):
    """Series at the nearest cell with data, searching up to `search_cells`
    cells around the point. Returns (series, lat, lon)."""
    lonv = agg.longitude.values
    if lonv.max() > 180 and lon < 0:
        lon = lon + 360
    la = int(np.abs(agg.latitude.values - lat).argmin())
    lo = int(np.abs(lonv - lon).argmin())
    valid = np.isfinite(agg).any("time").values
    best = None
    for r in range(search_cells + 1):
        for di in range(-r, r + 1):
            for dj in range(-r, r + 1):
                i, j = la + di, lo + dj
                if 0 <= i < valid.shape[0] and 0 <= j < valid.shape[1] and valid[i, j]:
                    d = di * di + dj * dj
                    if best is None or d < best[0]:
                        best = (d, i, j)
        if best:
            break
    if best is None:          # nothing close: take the nearest cell with data anywhere
        ii, jj = np.nonzero(valid)
        if ii.size == 0:
            return None, float(agg.latitude[la]), float(agg.longitude[lo])
        k = int(np.argmin((ii - la) ** 2 + (jj - lo) ** 2))
        best = (0, ii[k], jj[k])
    _, i, j = best
    s = agg.isel(latitude=i, longitude=j)
    return s, float(s.latitude), float(s.longitude)


# ----------------------------------------------------------------------
# Anomalous steps and ENSO
# ----------------------------------------------------------------------
def standardized_anomalies(series: xr.DataArray, baseline: tuple[int, int],
                           reference: xr.DataArray | None = None):
    """Anomaly and z = (x - baseline mean) / baseline std (ddof=1) of a 1-D
    series, per calendar month / month-day / season for sub-annual bins."""
    ref = series if reference is None else reference
    x2 = lambda a: a.expand_dims(latitude=[0], longitude=[0])  # noqa: E731
    mu = climatology(x2(ref), baseline)
    sd = climatology(x2(ref), baseline, stat="std")
    key = _key(series)
    m = mu.reindex(pos=key.values).squeeze(drop=True).values
    d = sd.reindex(pos=key.values).squeeze(drop=True).values
    an = series - m
    with np.errstate(divide="ignore", invalid="ignore"):
        z = an / np.where(d > 0, d, np.nan)
    return an, z


def anomalous_steps(series: xr.DataArray, threshold: float = 1.5, baseline: tuple[int, int] | None = None,
                    reference: xr.DataArray | None = None) -> pd.DataFrame:
    """Steps whose standardised anomaly |z| >= threshold."""
    if baseline is not None:
        an, z = standardized_anomalies(series, baseline, reference)
        s, z = an.to_series(), z.to_series()
        ok = s.notna() & z.notna()
        s, z = s[ok], z[ok]
    else:
        s = series.to_series().dropna()
        z = (s - s.mean()) / s.std(ddof=1)
    df = pd.DataFrame({"value": s, "z": z})
    return df[np.abs(df.z) >= threshold].sort_values("z")


ONI_URL = "https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt"
_SEAS_CENTER = {"DJF": 1, "JFM": 2, "FMA": 3, "MAM": 4, "AMJ": 5, "MJJ": 6, "JJA": 7,
                "JAS": 8, "ASO": 9, "SON": 10, "OND": 11, "NDJ": 12}


def read_oni(path_or_url: str = ONI_URL) -> pd.Series:
    """NOAA CPC Oceanic Niño Index (3-month running mean of ERSSTv5 Niño-3.4
    anomalies), indexed by the centre month."""
    df = pd.read_csv(path_or_url, sep=r"\s+")
    t = pd.to_datetime(dict(year=df.YR, month=df.SEAS.map(_SEAS_CENTER), day=1))
    return pd.Series(df.ANOM.values, index=t, name="ONI")


def enso_lag_correlation(series: xr.DataArray, oni: pd.Series, freq: str, max_lag: int = 6,
                         step: str = "monthly", hydro_start: int = 4) -> pd.DataFrame:
    """Pearson r (and nominal p) between ONI (leading) and the series
    anomalies at lags 0..max_lag. Sub-monthly series are first averaged to
    calendar months, lags are then in months; for coarser bins ONI is
    averaged over the same bins. p-values ignore autocorrelation."""
    s = series.to_series().dropna()
    sub_monthly = (freq == "day") or (freq == "native" and step not in ("monthly", "monthly-by-hour", "yearly"))
    if sub_monthly:
        s = s.groupby(s.index.to_period("M").to_timestamp()).mean()
        freq = "month"
    if freq in ("native", "month"):
        o = oni.reindex(s.index)
    else:
        labels, _ = _bin_labels(pd.DatetimeIndex(oni.index), freq, hydro_start)
        o = oni.groupby(pd.DatetimeIndex(labels)).mean().reindex(s.index)
    rows = []
    for lag in range(0, max_lag + 1):
        a = o.shift(lag)
        ok = a.notna() & s.notna()
        if ok.sum() > 5:
            r, p = _st.pearsonr(a[ok], s[ok])
            rows.append(dict(lag=lag, r=r, p_nominal=p, n=int(ok.sum())))
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------
# Export
# ----------------------------------------------------------------------
def _ensure_dir(path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)


def export_geotiff(field2d: xr.DataArray, path: str, description: str = "", tags: dict | None = None):
    """Single-band float32 GeoTIFF, EPSG:4326, NaN as nodata, DEFLATE."""
    import rioxarray  # noqa: F401  (registers .rio)
    _ensure_dir(path)
    g = field2d.astype("float32").rio.set_spatial_dims(x_dim="longitude", y_dim="latitude")
    g = g.rio.write_crs("EPSG:4326").rio.write_nodata(np.nan, encoded=False)
    g.attrs = {k: str(v) for k, v in {**field2d.attrs, **(tags or {}), "description": description}.items()}
    g.rio.to_raster(path, compress="DEFLATE")
    return path


def export_geotiff_stack(cube: xr.DataArray, path: str, labels: list[str], tags: dict | None = None):
    """Multi-band GeoTIFF: one band per bin, band description = bin label."""
    import rioxarray  # noqa: F401
    import rasterio
    _ensure_dir(path)
    g = cube.astype("float32").rename(time="band").assign_coords(band=np.arange(1, cube.sizes["time"] + 1))
    g = g.rio.set_spatial_dims(x_dim="longitude", y_dim="latitude").rio.write_crs("EPSG:4326")
    g = g.rio.write_nodata(np.nan, encoded=False)
    g.attrs = {k: str(v) for k, v in {**cube.attrs, **(tags or {})}.items()}
    g.rio.to_raster(path, compress="DEFLATE")
    with rasterio.open(path, "r+") as r:
        for i, lab in enumerate(labels, start=1):
            r.set_band_description(i, str(lab))
    return path


def colour_limits(values, method="percentile", diverging=False, n_std=2.0):
    """(min, max) of a linear colour scale, as the contrast stretches of QGIS / ArcGIS:
      percentile  2nd to 98th percentile (cumulative count cut / percent clip)
      stddev      mean ± n_std standard deviations, cut to the range of the data so that no
                  colours are spent on values that do not occur (e.g. negative rain)
      minmax      smallest to largest value
    diverging=True (anomalies, trends) makes the limits symmetric around zero, so that the
    neutral colour always means "no change". Every cell counts the same (no area weights)."""
    v = np.asarray(values, dtype=float)
    v = v[np.isfinite(v)]
    if v.size == 0:
        return 0.0, 1.0
    if method == "percentile":
        if diverging:
            hi = float(np.percentile(np.abs(v), 98))
            lo = -hi
        else:
            lo, hi = (float(x) for x in np.percentile(v, [2, 98]))
    elif method == "stddev":
        m, sd = float(v.mean()), float(v.std())
        lo, hi = max(m - n_std * sd, float(v.min())), min(m + n_std * sd, float(v.max()))
    elif method == "minmax":
        lo, hi = float(v.min()), float(v.max())
    else:
        raise ValueError(f"Unknown colour scaling: {method}")
    if diverging:
        hi = max(abs(lo), abs(hi))
        lo = -hi
    lo, hi = float(f"{lo:.6g}"), float(f"{hi:.6g}")
    if hi <= lo:                      # constant field: any small interval will do
        d = abs(lo) * 1e-3 or 1e-6
        lo, hi = (-d, d) if diverging else (lo, lo + d)
    return lo, hi


def _render_png(field2d, cmap, vmin, vmax):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    norm = matplotlib.colors.Normalize(vmin=vmin, vmax=vmax)
    cm = matplotlib.colormaps[cmap].copy()
    cm.set_bad(alpha=0)
    rgba = cm(norm(np.ma.masked_invalid(field2d.values)))
    buf = io.BytesIO()
    plt.imsave(buf, rgba, format="png")
    fig, ax = plt.subplots(figsize=(1.3, 3.2), dpi=120)
    fig.colorbar(matplotlib.cm.ScalarMappable(norm=norm, cmap=cm), cax=ax)
    ax.set_ylabel(field2d.attrs.get("units", ""))
    fig.subplots_adjust(left=0.05, right=0.4, top=0.95, bottom=0.05)
    lbuf = io.BytesIO()
    fig.savefig(lbuf, format="png", transparent=False)
    plt.close(fig)
    return buf.getvalue(), lbuf.getvalue()


def export_kmz(field2d: xr.DataArray, path: str, name: str, cmap="viridis", vmin=None, vmax=None,
               description: str = ""):
    """Google Earth KMZ: coloured GroundOverlay + colour-bar ScreenOverlay.
    Longitudes are written in -180..180 as KML requires; a box crossing the
    180° meridian has west > east, which Google Earth accepts."""
    _ensure_dir(path)
    v = field2d.values
    vmin = float(np.nanpercentile(v, 2)) if vmin is None else vmin
    vmax = float(np.nanpercentile(v, 98)) if vmax is None else vmax
    img, legend = _render_png(field2d.sortby("latitude", ascending=False).sortby("longitude"), cmap, vmin, vmax)
    lon, lat = field2d.longitude.values, field2d.latitude.values
    hx, hy = spacing(lon) / 2 or 0.05, spacing(lat) / 2 or 0.05
    wrap = lambda x: ((x + 180.0) % 360.0) - 180.0 if not -180.0 <= x <= 180.0 else x  # noqa: E731
    north, south = min(90.0, lat.max() + hy), max(-90.0, lat.min() - hy)
    west, east = wrap(lon.min() - hx), wrap(lon.max() + hx)
    kml = f"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
<Document><name>{name}</name><description><![CDATA[{description}]]></description>
<GroundOverlay><name>{name}</name><color>ccffffff</color>
<Icon><href>overlay.png</href></Icon>
<LatLonBox><north>{north}</north><south>{south}</south>
<east>{east}</east><west>{west}</west></LatLonBox></GroundOverlay>
<ScreenOverlay><name>Legend</name><Icon><href>legend.png</href></Icon>
<overlayXY x="0" y="0" xunits="fraction" yunits="fraction"/>
<screenXY x="0.01" y="0.05" xunits="fraction" yunits="fraction"/>
<size x="0" y="0" xunits="pixels" yunits="pixels"/></ScreenOverlay>
</Document></kml>"""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("doc.kml", kml)
        z.writestr("overlay.png", img)
        z.writestr("legend.png", legend)
    return path


def export_series_csv(df: pd.DataFrame, path: str):
    _ensure_dir(path)
    df.to_csv(path, float_format="%.5g")
    return path


def export_series_png(df: pd.DataFrame, path: str, title: str, ylabel: str, dpi: int = 200):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    _ensure_dir(path)
    fig, ax = plt.subplots(figsize=(10, 4), dpi=dpi)
    for c in df.columns:
        style = dict(lw=1.0) if c == df.columns[0] else dict(lw=1.6, ls="--")
        ax.plot(df.index, df[c], label=c, **style)
    ax.set_title(title, fontsize=10)
    ax.set_ylabel(ylabel)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)
    fig.text(0.99, 0.01, f"{PROGRAM} v{VERSION} · Contains modified Copernicus Climate Change Service information",
             ha="right", va="bottom", fontsize=6, color="#777")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def export_netcdf(da: xr.DataArray, path: str):
    _ensure_dir(path)
    da = da.astype("float32")
    da.attrs = {k: (str(v) if not isinstance(v, (int, float, str)) else v) for k, v in da.attrs.items()}
    name = str(da.name or "value")
    da.to_dataset(name=name).assign_attrs(
        source=f"{PROGRAM} v{VERSION}", history=f"created {_dt.datetime.now():%Y-%m-%d %H:%M}",
        acknowledgement="Contains modified Copernicus Climate Change Service information").to_netcdf(
        path, encoding={name: {"zlib": True, "complevel": 4}})
    return path


def write_report(path: str, data: ClimateData, settings: dict, files: list[str], notes: list[str] | None = None):
    """Plain-text processing report saved next to the exported files."""
    _ensure_dir(path)
    lines = [
        "=" * 70, f"{PROGRAM_LONG} v{VERSION} – PROCESSING & METADATA REPORT", "=" * 70,
        f"Generated: {_dt.datetime.now():%Y-%m-%d %H:%M:%S}",
        "", "1. INPUT", "-" * 70, data.metadata_text(),
        "", "2. SETTINGS", "-" * 70, *[f"  {k}: {v}" for k, v in settings.items()],
        "", "3. FILES", "-" * 70, *[f"  - {os.path.basename(f)}" for f in files],
        "", "4. METHOD NOTES", "-" * 70,
        "  - Time stamps mark the start of the period a value describes.",
        "  - Bins keep only complete periods unless min coverage < 100 %.",
        "  - DJF is assigned to the year of its December.",
        "  - Area means use cos(latitude) weights over valid cells; a cell",
        "    belongs to a polygon mask when its centre is inside it.",
        "  - Trends: OLS (t-test) or Theil–Sen slope with Mann–Kendall test",
        "    (normal approximation, tie-corrected). Sub-annual series are",
        "    deseasonalised against the baseline first. p-values assume",
        "    independent residuals (no autocorrelation correction).",
        "  - Analysis period: bins whose START year is inside it. Baseline:",
        "    used only for climatologies (anomalies, z, deseasonalising),",
        "    taken from the full record, independent of the analysis period.",
        "  - Map colours: linear mapping between the colour limits; values",
        "    outside the limits get the end colours.",
        *[f"  - {n}" for n in (notes or [])],
        "",
        "Data: Contains modified Copernicus Climate Change Service information",
        f"{_dt.date.today().year}. Cite Hersbach et al. (2020) for ERA5 and",
        "Muñoz-Sabater et al. (2021) for ERA5-Land (see references/).",
        "=" * 70,
    ]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return path


# ----------------------------------------------------------------------
# Command line: python ERA5_EVE_V5_core.py --inspect <file or folder>
# ----------------------------------------------------------------------
if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=f"{PROGRAM_LONG} v{VERSION}: inspect ERA5 files")
    ap.add_argument("path", help="GRIB / NetCDF / zip file or a folder")
    ap.add_argument("--catalogue", action="store_true", help="print the variable catalogue (Markdown)")
    a = ap.parse_args()
    if a.catalogue:
        print(catalogue.catalogue_markdown())
    print(inspect(a.path).text())
