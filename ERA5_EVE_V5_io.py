"""
ERA5_EVE_V5_io.py  (ERA5-EVE, version 5)
=======================================
Reading ERA5 / ERA5-Land files from the Copernicus Climate Data Store (CDS)
in every format the CDS delivers:

  * GRIB edition 1 or 2 (.grib, .grb, .grib1, .grib2, .grb2)
  * NetCDF4 from the new CDS converter (dims valid_time / latitude /
    longitude, attribute GRIB_paramId) and legacy NetCDF3 (time, expver dim)
  * .zip archives returned by the CDS (several NetCDF files, e.g. one per
    GRIB stepType, or one per variable for the daily statistics)
  * a folder holding any mix of the above (e.g. one file per year)

Two steps
---------
1. inspect(path) -> Inventory : opens the files lazily (no data values are
   read), recognises each variable (catalogue), its native time step,
   period, grid, product (ERA5 / ERA5-Land, hourly / daily / monthly) and
   the size it would take in memory.
2. load(inventory, ...) -> ClimateData : reads only the chosen variables,
   area (box and/or polygon mask), years and grid sampling, converts units
   (see CONVENTIONS) and returns (time, latitude, longitude) DataArrays.

Time stamps after loading
-------------------------
Every value is stamped with the START of the period it describes:
monthly means at the 1st of the month 00 UTC, daily statistics at 00 of the
day, accumulations and "since previous post-processing" maxima/minima at the
start of their accumulation interval (e.g. an ERA5 hourly tp stamped 01:00
covers 00-01 UTC and is re-stamped 00:00). Calendar bins (days, months...)
then contain the right values.
"""
from __future__ import annotations

import glob
import hashlib
import os
import re
import shutil
import zipfile
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
import xarray as xr

import ERA5_EVE_V5_catalogue as cat

GRIB_EXT = (".grib", ".grb", ".grib1", ".grib2", ".grb1", ".grb2")
NC_EXT = (".nc", ".nc4", ".netcdf", ".cdf")
ZIP_EXT = (".zip",)

PROGRAM_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(PROGRAM_DIR, "cache")

# ----------------------------------------------------------------------
# Accumulation conventions (ECMWF Confluence: "Conversion table for
# accumulated variables (total precipitation/fluxes)" and "ERA5 family
# post-processed daily statistics documentation").
# ----------------------------------------------------------------------
CONVENTIONS = {
    "monthly_mean": "Monthly means (ERA5 / ERA5-Land): accumulations are mean DAILY accumulations "
                    "(m/day, J m-2 per day) -> mm per month (x1000 x days in month); W m-2 (/86400).",
    "era5_hourly": "ERA5 hourly: accumulation over the hour ENDING at the time stamp -> mm per hour (x1000); "
                   "W m-2 (/3600). Re-stamped to the start of the hour.",
    "land_hourly": "ERA5-Land hourly: accumulated from 00 UTC up to the time stamp; de-accumulated "
                   "(difference with the previous step of the same day) -> mm per step; W m-2. "
                   "The 00 UTC value is the total of the previous day.",
    "daily_sum": "Daily statistics, daily_sum: total of the day (m, J m-2) -> mm per day; W m-2 (/86400).",
    "daily_mean": "Daily statistics, daily_mean of hourly accumulations -> mm per day (x1000 x 24); W m-2 (/3600).",
    "daily_extreme": "Daily statistics, daily_maximum / daily_minimum of hourly accumulations -> mm per hour; W m-2.",
    "none": "No accumulation conversion (only m -> mm, J m-2 kept).",
}

STEP_LABELS = ("hourly", "3-hourly", "6-hourly", "sub-daily", "daily", "monthly", "monthly-by-hour",
               "yearly", "single", "irregular")


# ----------------------------------------------------------------------
# Small helpers
# ----------------------------------------------------------------------
def spacing(values) -> float:
    """Grid spacing (absolute median difference); 0 for a single value."""
    v = np.asarray(values, dtype=float)
    return float(np.median(np.abs(np.diff(v)))) if v.size > 1 else 0.0


def _wrap_lon(lon):
    return ((np.asarray(lon, dtype=float) + 180.0) % 360.0) - 180.0


def detect_step(times) -> str:
    """Classify the native time step of a sorted time axis."""
    t = pd.DatetimeIndex(pd.unique(pd.DatetimeIndex(times))).sort_values()
    if t.size < 2:
        return "single"
    d = np.diff(t.values).astype("timedelta64[s]").astype(float) / 3600.0  # hours
    med = float(np.median(d))
    if (t.day == 1).all() and med < 24 * 27:
        # several values per month, all on the 1st: monthly means by hour of day
        if t.to_period("M").nunique() < t.size:
            return "monthly-by-hour"
    if med <= 1.01:
        return "hourly"
    if abs(med - 3) < 0.01:
        return "3-hourly"
    if abs(med - 6) < 0.01:
        return "6-hourly"
    if med < 23.9:
        return "sub-daily"
    if med <= 24.01:
        return "daily"
    if 27 * 24 <= med <= 31.5 * 24:
        return "monthly"
    if 365 * 24 <= med <= 366.5 * 24:
        return "yearly"
    return "irregular"


def step_hours(step: str) -> float | None:
    return {"hourly": 1.0, "3-hourly": 3.0, "6-hourly": 6.0, "daily": 24.0}.get(step)


_STAT_RE = re.compile(r"daily[ _-]?(mean|maximum|max|minimum|min|sum)", re.I)


def daily_stat_from_path(path: str) -> str | None:
    """'mean' / 'max' / 'min' / 'sum' if the file or folder name says so
    (e.g. ...daily_maximum..., ...daily-sum...)."""
    m = _STAT_RE.search(path.replace("\\", "/"))
    if not m:
        return None
    s = m.group(1).lower()
    return {"maximum": "max", "minimum": "min"}.get(s, s)


# ----------------------------------------------------------------------
# Inventory
# ----------------------------------------------------------------------
@dataclass
class VarEntry:
    key: str                  # name used in ERA5-EVE (unique)
    file_name: str            # name in the file
    info: object              # catalogue VarInfo or None
    long_name: str
    units_raw: str
    kind: str
    step_type: str
    level: str                # "" or e.g. "850 hPa"
    daily_stat: str | None
    step: str                 # detected native step
    t0: pd.Timestamp
    t1: pd.Timestamp
    n_times: int
    shape: tuple              # (n_lat, n_lon)
    n_members: int = 1
    era5t_steps: int = 0
    convention: str = "none"
    convention_reason: str = ""
    files: list = field(default_factory=list)
    pieces: list = field(default_factory=list)   # lazy DataArrays (not shown)

    @property
    def size_mb(self) -> float:
        return self.n_times * self.shape[0] * self.shape[1] * 4 / 1e6

    def row(self) -> dict:
        return {"key": self.key, "description": self.long_name, "units (file)": self.units_raw,
                "kind": self.kind, "step": self.step + (f" ({self.daily_stat})" if self.daily_stat else ""),
                "first": f"{self.t0:%Y-%m-%d %H:%M}", "last": f"{self.t1:%Y-%m-%d %H:%M}",
                "steps": self.n_times, "grid (lat x lon)": f"{self.shape[0]} x {self.shape[1]}",
                "MB in memory": round(self.size_mb, 1),
                "in catalogue": "yes" if self.info else "no",
                "CDS name": self.info.cds if self.info else "-",
                "paramId": self.info.param_id if self.info else "-"}


@dataclass
class Inventory:
    path: str
    files: list
    entries: dict                 # key -> VarEntry
    product: str
    product_reason: str
    lat: np.ndarray
    lon: np.ndarray
    warnings: list = field(default_factory=list)

    def table(self) -> pd.DataFrame:
        return pd.DataFrame([e.row() for e in self.entries.values()])

    @property
    def bounds(self):
        """(north, west, south, east) of cell centres."""
        return (float(self.lat.max()), float(self.lon.min()), float(self.lat.min()), float(self.lon.max()))

    def text(self) -> str:
        n, w, s, e = self.bounds
        lines = [f"Source:   {self.path}",
                 f"Files:    {len(self.files)}" + ("" if len(self.files) > 3 else
                                                   "  (" + ", ".join(os.path.basename(f) for f in self.files) + ")"),
                 f"Product:  {self.product}   [{self.product_reason}]",
                 f"Grid:     lat {s:.3f} to {n:.3f}, lon {w:.3f} to {e:.3f}; "
                 f"{self.lat.size} x {self.lon.size} cells, spacing {spacing(self.lat):.4g}° x {spacing(self.lon):.4g}°",
                 "Variables:"]
        for v in self.entries.values():
            lines.append(f"  - {v.key}: {v.long_name} [{v.units_raw}] {v.step}"
                         f"{' ' + v.daily_stat if v.daily_stat else ''}, {v.t0:%Y-%m-%d} to {v.t1:%Y-%m-%d} "
                         f"({v.n_times} steps, {v.size_mb:.0f} MB)"
                         + (f", {v.n_members} ensemble members" if v.n_members > 1 else "")
                         + (f", ERA5T (preliminary) steps: {v.era5t_steps}" if v.era5t_steps else ""))
            if v.kind in ("water", "energy"):
                lines.append(f"      accumulation: {v.convention}  ({v.convention_reason})")
        if self.warnings:
            lines += ["Warnings:", *[f"  ! {w}" for w in self.warnings]]
        return "\n".join(lines)


# ----------------------------------------------------------------------
# File discovery and opening (lazy)
# ----------------------------------------------------------------------
def _cache_subdir(name: str) -> str:
    d = os.path.join(CACHE_DIR, name)
    os.makedirs(d, exist_ok=True)
    return d


def _unzip(path: str) -> list[str]:
    st = os.stat(path)
    h = hashlib.sha1(f"{os.path.abspath(path)}|{st.st_size}|{st.st_mtime}".encode()).hexdigest()[:10]
    out = _cache_subdir(os.path.join("unzipped", f"{os.path.splitext(os.path.basename(path))[0]}_{h}"))
    files = []
    with zipfile.ZipFile(path) as z:
        for m in z.infolist():
            name = os.path.basename(m.filename)
            if not name or not name.lower().endswith(GRIB_EXT + NC_EXT):
                continue
            target = os.path.join(out, name)
            if not os.path.exists(target) or os.path.getsize(target) != m.file_size:
                with z.open(m) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
            files.append(target)
    return sorted(files)


def find_files(path: str) -> list[str]:
    """Data files behind a path: a file, a zip, or a folder (searched recursively)."""
    path = path.strip().strip('"').strip("'")
    if os.path.isdir(path):
        found = []
        for ext in GRIB_EXT + NC_EXT + ZIP_EXT:
            found += glob.glob(os.path.join(path, "**", "*" + ext), recursive=True)
            found += glob.glob(os.path.join(path, "**", "*" + ext.upper()), recursive=True)
        files = []
        for f in sorted(set(found)):
            if os.path.abspath(f).startswith(os.path.abspath(CACHE_DIR)):
                continue
            files += _unzip(f) if f.lower().endswith(ZIP_EXT) else [f]
        return files
    if not os.path.exists(path):
        raise FileNotFoundError(f"Not found: {path}")
    low = path.lower()
    if low.endswith(ZIP_EXT) or zipfile.is_zipfile(path):
        return _unzip(path)
    return [path]


def _is_grib(path: str) -> bool:
    if path.lower().endswith(GRIB_EXT):
        return True
    with open(path, "rb") as f:
        return f.read(4) == b"GRIB"


def grib_header(path: str) -> dict:
    """class / stream / edition / centre of the first GRIB message (ecCodes)."""
    try:
        import eccodes
        with open(path, "rb") as f:
            h = eccodes.codes_grib_new_from_file(f)
            if h is None:
                return {}
            out = {}
            for k in ("class", "stream", "edition", "centre", "expver", "dataType"):
                try:
                    out[k] = eccodes.codes_get_string(h, k)
                except Exception:  # noqa: BLE001
                    pass
            eccodes.codes_release(h)
            return out
    except Exception:  # noqa: BLE001
        return {}


def _open_grib(path: str) -> list[xr.Dataset]:
    import cfgrib
    idx = os.path.join(_cache_subdir("grib_index"), os.path.basename(path) + ".{short_hash}.idx")
    try:
        return cfgrib.open_datasets(path, backend_kwargs={"indexpath": idx})
    except (PermissionError, OSError):
        return cfgrib.open_datasets(path, backend_kwargs={"indexpath": ""})


def _open_nc(path: str) -> list[xr.Dataset]:
    try:
        return [xr.open_dataset(path, chunks={}, decode_timedelta=True)]
    except Exception:  # noqa: BLE001 - some builds lack netCDF4: try h5netcdf
        return [xr.open_dataset(path, chunks={}, engine="h5netcdf", decode_timedelta=True)]


# ----------------------------------------------------------------------
# Standardising one variable (still lazy)
# ----------------------------------------------------------------------
_LEVEL_DIMS = ("isobaricInhPa", "pressure_level", "level", "plev")


def _standardise(da: xr.DataArray, ensemble: str | int = "mean") -> tuple[list, dict]:
    """Bring one DataArray to (time, latitude, longitude) pieces.

    Returns ([(level_label, DataArray), ...], meta)."""
    meta = {"n_members": 1, "era5t_steps": 0}
    ren = {}
    for a, b in (("lat", "latitude"), ("lon", "longitude"), ("valid_time", "time")):
        if a in da.dims and b not in da.dims:
            ren[a] = b
    if ren:
        da = da.rename(ren)
    # Monthly means in GRIB (stepType avgid/avgas/avgad/avgua ...): the
    # reference 'time' is the 1st of the month; 'valid_time' = time + step is
    # meaningless there, so it is not used.
    monthly_avg = str(da.attrs.get("GRIB_stepType", "")).startswith("avg")
    if monthly_avg and "valid_time" in da.coords and "time" in da.coords:
        da = da.drop_vars("valid_time")
    if "valid_time" in da.coords and "time" in da.dims and "step" not in da.dims and da["valid_time"].ndim == 1:
        da = da.assign_coords(time=da["valid_time"].values)

    # forecast-type GRIB: (time, step) -> one valid-time axis
    if "step" in da.dims:
        if da.sizes["step"] == 1:
            vt = da["valid_time"] if "valid_time" in da.coords else None
            da = da.isel(step=0)
            if vt is not None and "time" in da.dims:
                da = da.assign_coords(time=np.ravel(vt.values))
        elif "time" in da.dims:
            vt = (da["time"] + da["step"]).transpose("time", "step").values.ravel()
            da = da.stack(_vt=("time", "step"))
            da = da.drop_vars([c for c in ("_vt", "time", "step", "valid_time") if c in da.coords])
            da = da.rename(_vt="time").assign_coords(time=vt)
        else:
            vt = da["valid_time"].values if "valid_time" in da.coords else None
            da = da.rename(step="time")
            if vt is not None:
                da = da.assign_coords(time=vt)
    if "time" not in da.dims:
        t = da["time"].values if "time" in da.coords else (da["valid_time"].values if "valid_time" in da.coords else None)
        if t is None:
            raise ValueError("no time coordinate")
        da = da.drop_vars([c for c in ("time", "valid_time") if c in da.coords]).expand_dims(time=np.atleast_1d(t))

    # ensemble members
    if "number" in da.dims:
        meta["n_members"] = int(da.sizes["number"])
        if da.sizes["number"] == 1:
            da = da.isel(number=0)
        elif ensemble == "mean":
            da = da.mean("number")
        else:
            da = da.isel(number=int(ensemble))

    # legacy NetCDF: expver as a dimension (1 = final ERA5, 5 = ERA5T)
    if "expver" in da.dims:
        vals = [str(v) for v in da["expver"].values]
        order = sorted(range(len(vals)), key=lambda i: int(re.sub(r"\D", "", vals[i]) or 0))
        out = da.isel(expver=order[0])
        for i in order[1:]:
            out = out.combine_first(da.isel(expver=i))
        meta["era5t_steps"] = -1   # counted after loading
        da = out
    elif "expver" in da.coords and da["expver"].ndim == 1 and da["expver"].dims == ("time",):
        try:
            ev = np.array([int(re.sub(r"\D", "", str(v)) or 1) for v in da["expver"].values])
            meta["era5t_steps"] = int((ev == 5).sum())
        except Exception:  # noqa: BLE001
            pass

    # split vertical levels into separate variables
    lev_dim = next((d for d in _LEVEL_DIMS if d in da.dims), None)
    other = [d for d in da.dims if d not in ("time", "latitude", "longitude") and d != lev_dim]
    for d in other:   # any other leftover dimension: take the first element, but say so
        meta.setdefault("dropped", []).append(f"{d}={da[d].values[0]!s}")
        da = da.isel({d: 0})
    keep = {"time", "latitude", "longitude", lev_dim}
    da = da.drop_vars([c for c in da.coords if c not in keep])
    if lev_dim:
        pieces = [(f"{float(lv):g} hPa", da.sel({lev_dim: lv}).drop_vars(lev_dim)) for lv in da[lev_dim].values]
    else:
        pieces = [("", da)]
    return [(lab, p.transpose("time", "latitude", "longitude")) for lab, p in pieces], meta


def _identify(name: str, da: xr.DataArray):
    pid = da.attrs.get("GRIB_paramId")
    info = cat.lookup(name, pid)
    if info is None:
        info = cat.lookup(da.attrs.get("GRIB_shortName") or da.attrs.get("GRIB_cfVarName"))
    step_type = str(da.attrs.get("GRIB_stepType", ""))
    units = info.units if info else str(da.attrs.get("units", da.attrs.get("GRIB_units", "")))
    kind = info.kind if info else cat.kind_from_units(units, step_type)
    long_name = info.name if info else str(da.attrs.get("long_name", da.attrs.get("GRIB_name", name)))
    return info, units, kind, long_name, step_type


def _product(headers: list[dict], lat, lon) -> tuple[str, str]:
    """ERA5 / ERA5-Land and stream, from GRIB keys or the grid spacing."""
    cls = {h.get("class") for h in headers if h.get("class")}
    stream = {h.get("stream") for h in headers if h.get("stream")}
    if cls:
        name = {"ea": "ERA5", "l5": "ERA5-Land", "ep": "ERA5 (CERA-type)"}.get(next(iter(cls)), f"class {cls}")
        s = {"oper": "hourly", "moda": "monthly means", "mnth": "monthly means by hour of day",
             "enda": "ensemble", "edmo": "ensemble monthly means", "wave": "ocean waves"}
        return f"{name} {', '.join(s.get(x, x) for x in sorted(stream))}".strip(), \
            f"GRIB keys class={','.join(sorted(cls))} stream={','.join(sorted(stream))}"
    dlat = spacing(lat)
    if abs(dlat - 0.1) < 1e-3:
        return "ERA5-Land", "guess from the 0.1° grid (NetCDF has no class key)"
    if abs(dlat - 0.25) < 1e-3:
        return "ERA5", "guess from the 0.25° grid (NetCDF has no class key)"
    if abs(dlat - 0.5) < 1e-3:
        return "ERA5 ensemble", "guess from the 0.5° grid"
    return "unknown (treated as ERA5)", f"grid spacing {dlat:g}° not typical of ERA5 / ERA5-Land"


def _guess_convention(kind, step, product, daily_stat, t: pd.DatetimeIndex) -> tuple[str, str]:
    if kind not in ("water", "energy"):
        return "none", "not an accumulated variable"
    land = product.startswith("ERA5-Land")
    if step in ("monthly", "monthly-by-hour", "yearly"):
        return "monthly_mean", f"{step} step"
    if step == "daily":
        if daily_stat == "sum":
            return "daily_sum", "file/folder name says daily_sum"
        if daily_stat == "mean":
            return "daily_mean", "file/folder name says daily_mean"
        if daily_stat in ("max", "min"):
            return "daily_extreme", f"file/folder name says daily_{daily_stat}"
        if land and (t.hour == 0).all():
            return "land_hourly", "ERA5-Land values at 00 UTC only: each one is the total of the previous day"
        return "daily_sum", "GUESS: daily step and no statistic in the file name; change it if wrong"
    if land:
        return "land_hourly", "ERA5-Land sub-daily data are accumulated from 00 UTC"
    return "era5_hourly", "ERA5 sub-daily accumulations cover the previous hour"


# ----------------------------------------------------------------------
# Public: inspect
# ----------------------------------------------------------------------
def inspect(path: str, ensemble: str | int = "mean", progress=None) -> Inventory:
    """Look at a file / zip / folder without reading the data values."""
    files = find_files(path)
    if not files:
        raise FileNotFoundError(f"No GRIB, NetCDF or zip files found in {path}")
    raw: dict[tuple, dict] = {}
    headers, warnings = [], []
    lat = lon = None
    for i, f in enumerate(files):
        if progress:
            progress(f"Opening {os.path.basename(f)} ({i + 1}/{len(files)})")
        try:
            if _is_grib(f):
                headers.append(grib_header(f))
                dsets = _open_grib(f)
            else:
                dsets = _open_nc(f)
        except Exception as e:  # noqa: BLE001
            warnings.append(f"{os.path.basename(f)} could not be opened: {e}")
            continue
        dstat = daily_stat_from_path(os.path.relpath(f, path) if os.path.isdir(path) else f)
        for ds in dsets:
            for name in ds.data_vars:
                da = ds[name]
                dims = set(da.dims)
                if not ({"latitude", "longitude"} <= dims or {"lat", "lon"} <= dims):
                    continue
                try:
                    pieces, meta = _standardise(da, ensemble)
                except Exception as e:  # noqa: BLE001
                    warnings.append(f"{name} in {os.path.basename(f)} skipped: {e}")
                    continue
                if meta.get("dropped"):
                    warnings.append(f"{name}: extra dimension(s) reduced to the first value: {meta['dropped']}")
                info, units, kind, long_name, step_type = _identify(name, da)
                for lev, p in pieces:
                    k = (name, lev, dstat)
                    r = raw.setdefault(k, dict(info=info, units=units, kind=kind, long_name=long_name,
                                               step_type=set(), pieces=[], files=[], meta=meta))
                    r["step_type"].add(step_type)
                    r["pieces"].append(p)
                    r["files"].append(f)
                    r["meta"]["era5t_steps"] = max(r["meta"].get("era5t_steps", 0), meta.get("era5t_steps", 0)) \
                        if meta.get("era5t_steps", 0) >= 0 else -1
                    if lat is None:
                        lat, lon = p["latitude"].values, p["longitude"].values
    if not raw:
        raise ValueError("No gridded variables (latitude x longitude) found. " + " ".join(warnings))
    product, reason = _product(headers, lat, lon)

    entries = {}
    names_count: dict[str, int] = {}
    for (name, lev, dstat) in raw:
        names_count[name] = names_count.get(name, 0) + 1
    for (name, lev, dstat), r in raw.items():
        info = r["info"]
        base = info.key if info else name
        key = base + (f"_{lev.split()[0]}" if lev else "")
        if dstat and dstat != "mean":
            key += f"_{dstat}"
        elif dstat == "mean" and names_count[name] > 1:
            key += "_mean"
        while key in entries:
            key += "'"
        times = pd.DatetimeIndex(np.concatenate([p["time"].values for p in r["pieces"]]))
        tu = pd.DatetimeIndex(pd.unique(times)).sort_values()
        step = detect_step(tu)
        long_name = r["long_name"] + (f" at {lev}" if lev else "") + \
            ({"max": ", daily maximum", "min": ", daily minimum", "sum": ", daily sum",
              "mean": ", daily mean"}.get(dstat, "") if dstat else "")
        conv, creason = _guess_convention(r["kind"], step, product, dstat, tu)
        p0 = r["pieces"][0]
        e = VarEntry(key=key, file_name=name, info=info, long_name=long_name, units_raw=r["units"],
                     kind=r["kind"], step_type="/".join(sorted(s for s in r["step_type"] if s)), level=lev,
                     daily_stat=dstat, step=step, t0=tu.min(), t1=tu.max(), n_times=tu.size,
                     shape=(p0.sizes["latitude"], p0.sizes["longitude"]), n_members=r["meta"].get("n_members", 1),
                     era5t_steps=max(r["meta"].get("era5t_steps", 0), 0), convention=conv,
                     convention_reason=creason, files=sorted(set(r["files"])), pieces=r["pieces"])
        if len(r["pieces"]) > 1 and times.size != tu.size:
            warnings.append(f"{key}: {times.size - tu.size} duplicated time steps in the pieces; the first is kept.")
        if info is None:
            warnings.append(f"{key}: not in the catalogue; kind '{r['kind']}' guessed from units '{r['units']}'.")
        if info is not None and info.kind == "category":
            warnings.append(f"{key}: coded classes ({info.name}); averages and trends are not meaningful.")
        if conv in ("daily_sum",) and "GUESS" in creason:
            warnings.append(f"{key}: accumulation convention guessed (daily_sum). Check it before loading.")
        if step == "monthly-by-hour":
            warnings.append(f"{key}: monthly means by hour of day; ERA5-EVE averages the hours into one monthly value.")
        entries[key] = e
    return Inventory(os.path.abspath(path), files, entries, product, reason,
                     np.asarray(lat), np.asarray(lon), warnings)


# ----------------------------------------------------------------------
# Loading
# ----------------------------------------------------------------------
@dataclass
class ClimateData:
    """Loaded variables, in display units, dims (time, latitude, longitude)."""
    variables: dict            # key -> DataArray
    meta: dict                 # key -> dict(kind, units, summable, step, long_name, convention, cmap, anom_cmap)
    source: str
    product: str
    log: list = field(default_factory=list)
    inventory: Inventory | None = None
    subset: dict = field(default_factory=dict)
    mask_geometry: object = None   # shapely geometry used at load (or None)

    @property
    def any(self) -> xr.DataArray:
        return next(iter(self.variables.values()))

    def step(self, var: str) -> str:
        return self.meta[var]["step"]

    def spatial_info(self) -> dict:
        da = self.any
        lon, lat = da.longitude.values, da.latitude.values
        valid = np.isfinite(da).any("time").values
        return dict(lon_min=float(lon.min()), lon_max=float(lon.max()), lat_min=float(lat.min()),
                    lat_max=float(lat.max()), lon_res=spacing(lon), lat_res=spacing(lat), n_lon=int(lon.size),
                    n_lat=int(lat.size), valid_fraction=float(valid.mean()))

    def metadata_text(self) -> str:
        s = self.spatial_info()
        lines = [
            f"Source:          {self.source}",
            f"Product:         {self.product}",
            f"Longitude:       {s['lon_min']:.3f} to {s['lon_max']:.3f}  ({s['n_lon']} columns, {s['lon_res']:.4g}°)",
            f"Latitude:        {s['lat_min']:.3f} to {s['lat_max']:.3f}  ({s['n_lat']} rows, {s['lat_res']:.4g}°)",
            f"Valid cells:     {100 * s['valid_fraction']:.1f} % (with a value at any time)",
            "CRS:             WGS 84 (EPSG:4326), regular latitude-longitude grid",
        ]
        if self.subset:
            lines.append("Subset at load:  " + ", ".join(f"{k}={v}" for k, v in self.subset.items()))
        lines += ["", "Variables (after conversion):"]
        for k, da in self.variables.items():
            m = self.meta[k]
            t = pd.DatetimeIndex(da.time.values)
            lines.append(f"  - {k}: {m['long_name']} [{m['units']}], {m['step']}, "
                         f"{t.min():%Y-%m-%d %H:%M} to {t.max():%Y-%m-%d %H:%M} ({t.size} steps)"
                         + (f", ERA5T steps: {m['era5t']}" if m.get("era5t") else ""))
            if m.get("info"):
                i = m["info"]
                lines.append(f"      CDS name {i.cds}, GRIB {i.grib} (paramId {i.param_id})")
        if self.log:
            lines += ["", "Conversions and notes:", *[f"  - {g}" for g in self.log]]
        if self.inventory and self.inventory.warnings:
            lines += ["", "Warnings from inspection:", *[f"  ! {w}" for w in self.inventory.warnings]]
        return "\n".join(lines)


def _tidy_lon(da: xr.DataArray) -> xr.DataArray:
    """-180..180 when that keeps the grid contiguous; otherwise keep 0..360
    (boxes crossing the 180° meridian)."""
    lon = da.longitude.values
    if lon.max() > 180:
        w = _wrap_lon(lon)
        ws = np.sort(w)
        d = spacing(lon)
        if ws.size < 2 or np.allclose(np.diff(ws), d, atol=d * 1e-3 + 1e-9):
            da = da.assign_coords(longitude=w).sortby("longitude")
        else:
            da = da.sortby("longitude")
    else:
        da = da.sortby("longitude")
    return da


def _combine_pieces(pieces: list) -> xr.DataArray:
    pieces = [_tidy_lon(p).sortby("latitude", ascending=False) for p in pieces]
    da = xr.concat(pieces, dim="time", join="outer", coords="minimal", compat="override") \
        if len(pieces) > 1 else pieces[0]
    t = da.time.values
    order = np.argsort(t, kind="stable")
    t_sorted = t[order]
    first = np.r_[True, t_sorted[1:] != t_sorted[:-1]]
    return da.isel(time=order[first])


def _box_select(da, bbox):
    """bbox = (north, west, south, east) in degrees (west > east = crosses 180°)."""
    n, w, s, e = bbox
    lat = da.latitude.values
    da = da.isel(latitude=np.where((lat <= n) & (lat >= s))[0])
    lon = da.longitude.values
    lw = _wrap_lon(lon)
    w, e = float(_wrap_lon(w)), float(_wrap_lon(e)) if e != 180 else 180.0
    sel = (lw >= w) & (lw <= e) if w <= e else (lw >= w) | (lw <= e)
    return da.isel(longitude=np.where(sel)[0])


def _deaccumulate_land(da: xr.DataArray):
    """ERA5-Land: accumulated from 00 UTC of the day of (t - 1 h). Returns
    (increments, interval start times, interval length in seconds)."""
    t = pd.DatetimeIndex(da.time.values)
    cycle = (t - pd.Timedelta(seconds=1)).floor("D")
    prev_t = np.concatenate([np.array(["NaT"], dtype="datetime64[ns]"), t.values[:-1].astype("datetime64[ns]")])
    same = np.zeros(t.size, bool)
    same[1:] = (prev_t[1:] > cycle.values[1:]) & ((t.values[1:] - prev_t[1:]) <= np.timedelta64(24, "h"))
    x = da.values
    inc = x.copy()
    inc[1:][same[1:]] = x[1:][same[1:]] - x[:-1][same[1:]]
    start = np.where(same, prev_t, cycle.values)
    dur = (t.values - start).astype("timedelta64[s]").astype(float)
    return da.copy(data=inc), pd.DatetimeIndex(start), dur


def _convert(da: xr.DataArray, e: VarEntry, convention: str, log: list) -> tuple[xr.DataArray, str, bool]:
    """Unit conversion. Returns (data, display units, summable)."""
    kind, k = e.kind, e.key
    units, summable = cat.DISPLAY_UNITS.get(kind, e.units_raw), False
    step = e.step
    sub_daily = step in ("hourly", "3-hourly", "6-hourly", "sub-daily")
    if kind == "temp":
        da = da - 273.15
        log.append(f"{k}: K -> °C (-273.15)")
    elif kind == "pressure":
        da = da / 100.0
        log.append(f"{k}: Pa -> hPa")
    elif kind == "geopot":
        da = da / 9.80665
        log.append(f"{k}: geopotential / 9.80665 -> geopotential height (m)")
    elif kind == "frac":
        da = da * 100.0
        log.append(f"{k}: fraction 0-1 -> %")
    elif kind == "we":
        da = da * 1000.0
        log.append(f"{k}: m of water equivalent -> mm w.e.")
    elif kind == "wrate":
        da = da * 86400.0
        log.append(f"{k}: kg m-2 s-1 -> mm/day (x 86400)")
    elif kind in ("water", "energy"):
        water = kind == "water"
        if convention == "monthly_mean":
            if water:
                da = da * 1000.0 * da.time.dt.days_in_month
                units, summable = "mm", True
                log.append(f"{k}: mean daily accumulation (m/day) -> monthly total mm (x1000 x days in month)")
            else:
                da = da / 86400.0
                log.append(f"{k}: J m-2 per day -> W m-2 (/86400)")
        elif convention == "daily_sum":
            da = da * 1000.0 if water else da / 86400.0
            units, summable = ("mm", True) if water else ("W m-2", False)
            log.append(f"{k}: daily total -> " + ("mm per day" if water else "W m-2 (/86400)"))
        elif convention == "daily_mean":
            da = da * 1000.0 * 24 if water else da / 3600.0
            units, summable = ("mm", True) if water else ("W m-2", False)
            log.append(f"{k}: daily mean of hourly accumulations -> " + ("mm per day (x1000 x24)" if water else "W m-2 (/3600)"))
        elif convention == "daily_extreme":
            da = da * 1000.0 if water else da / 3600.0
            units = "mm/h" if water else "W m-2"
            log.append(f"{k}: daily extreme of hourly accumulations -> " + ("mm per hour" if water else "W m-2"))
        elif convention == "era5_hourly":
            da = da * 1000.0 if water else da / 3600.0
            da = da.assign_coords(time=pd.DatetimeIndex(da.time.values) - pd.Timedelta(hours=1))
            units = "mm" if water else "W m-2"
            summable = water and step == "hourly"
            log.append(f"{k}: ERA5 hourly accumulation -> " + ("mm per hour" if water else "W m-2 (/3600)")
                       + "; re-stamped to the start of the hour")
            if water and step != "hourly":
                units = "mm/h"
                log.append(f"{k}: sampled every {step}: each value covers only the previous hour, so sums over "
                           "days would be incomplete (treated as a rate in mm/h)")
        elif convention == "land_hourly":
            inc, start, dur = _deaccumulate_land(da)
            if water:
                da = inc * 1000.0
                units, summable = "mm", True
            else:
                da = inc / xr.DataArray(dur, dims="time", coords={"time": inc.time})
            da = da.assign_coords(time=start)
            log.append(f"{k}: ERA5-Land accumulation from 00 UTC de-accumulated -> "
                       + ("mm per interval" if water else "W m-2") + "; stamped at the start of each interval")
            if step == "daily":
                log.append(f"{k}: 00 UTC values = totals of the previous day (re-stamped to that day)")
        else:  # none
            if water:
                da = da * 1000.0
                units = "mm"
                log.append(f"{k}: m -> mm (no accumulation convention applied)")
            else:
                units = e.units_raw
        if water and e.info is not None and e.info.nonneg:
            da = da.clip(min=0)
            log.append(f"{k}: small negative values (GRIB packing noise) set to 0")
    if (e.info is not None and e.info.prev_step and sub_daily):
        da = da.assign_coords(time=pd.DatetimeIndex(da.time.values) - pd.Timedelta(hours=1))
        log.append(f"{k}: value refers to the previous hour; re-stamped to the start of the hour")
    if kind == "water" and step == "monthly-by-hour":
        summable = False
    return da, units, summable


def estimate_mb(inv: Inventory, keys, bbox=None, years=None, stride: int = 1) -> float:
    lat, lon = inv.lat, inv.lon
    if bbox:
        n, w, s, e = bbox
        ny = int(((lat <= n) & (lat >= s)).sum())
        lw = _wrap_lon(lon)
        ww, ee = float(_wrap_lon(w)), float(_wrap_lon(e)) if e != 180 else 180.0
        nx = int((((lw >= ww) & (lw <= ee)) if ww <= ee else ((lw >= ww) | (lw <= ee))).sum())
    else:
        ny, nx = lat.size, lon.size
    ny, nx = -(-ny // stride), -(-nx // stride)
    total = 0.0
    for k in keys:
        e = inv.entries[k]
        nt = e.n_times
        if years:
            frac = max(0.0, min(e.t1.year, years[1]) - max(e.t0.year, years[0]) + 1) / max(1, e.t1.year - e.t0.year + 1)
            nt = int(np.ceil(nt * frac))
        total += nt * ny * nx * 4 / 1e6
    return total


def load(inv: Inventory, keys=None, bbox=None, years=None, stride: int = 1, mask=None,
         conventions: dict | None = None, max_mb: float = 4000.0, derived: bool = True,
         progress=None) -> ClimateData:
    """Read the chosen variables into memory, converted to display units.

    keys        : variable keys from the inventory (None = all)
    bbox        : (north, west, south, east) in degrees, or None
    years       : (first, last) calendar years, or None
    stride      : keep every n-th row/column (1 = full resolution)
    mask        : shapely (multi)polygon in lon/lat: cells outside -> NaN and
                  the grid is cropped to the polygon's bounding box
    conventions : {key: convention} to override the detected convention
    max_mb      : refuse to load more than this (MB) - protects small laptops
    """
    from ERA5_EVE_V5_masks import grid_mask   # local import: optional geometry stack
    keys = list(keys or inv.entries)
    if mask is not None:
        mw, ms, me, mn = mask.bounds
        pad = 2 * max(spacing(inv.lat), spacing(inv.lon))
        mb = (mn + pad, mw - pad, ms - pad, me + pad)
        bbox = mb if bbox is None else (min(bbox[0], mb[0]), max(bbox[1], mb[1]), max(bbox[2], mb[2]), min(bbox[3], mb[3]))
    est = estimate_mb(inv, keys, bbox, years, stride)
    if est > max_mb:
        raise MemoryError(f"The selection needs about {est:,.0f} MB in memory (limit {max_mb:,.0f} MB). "
                          "Choose fewer variables, a smaller area or period, or set Sampling to 2 or more.")
    variables, meta, log = {}, {}, []
    conventions = conventions or {}
    for k in keys:
        e = inv.entries[k]
        if progress:
            progress(f"Reading {k} ...")
        pieces = []
        for p in e.pieces:
            p = _tidy_lon(p)
            if bbox:
                p = _box_select(p, bbox)
            if years:
                yr = pd.DatetimeIndex(p.time.values).year
                # one step of margin before the first year for de-accumulation and re-stamping
                p = p.isel(time=np.where((yr >= years[0] - (1 if e.step != "monthly" else 0)) & (yr <= years[1] + 1))[0])
            if stride > 1:
                p = p.isel(latitude=slice(None, None, stride), longitude=slice(None, None, stride))
            if p.sizes["time"] and p.sizes["latitude"] and p.sizes["longitude"]:
                pieces.append(p)
        if not pieces:
            log.append(f"{k}: nothing inside the chosen area/period")
            continue
        da = _combine_pieces(pieces).astype("float32").load()
        if e.step == "monthly-by-hour":
            t = pd.DatetimeIndex(da.time.values)
            da = da.groupby(xr.DataArray(t.to_period("M").to_timestamp(), dims="time", name="m")).mean() \
                .rename(m="time")
            log.append(f"{k}: monthly means by hour of day averaged over the hours")
        conv = conventions.get(k, e.convention)
        da, units, summable = _convert(da, e, conv, log)
        if years:
            yr = pd.DatetimeIndex(da.time.values).year
            da = da.isel(time=np.where((yr >= years[0]) & (yr <= years[1]))[0])
        if mask is not None:
            m = grid_mask(da.latitude.values, da.longitude.values, mask)
            da = da.where(xr.DataArray(m, dims=("latitude", "longitude"),
                                       coords={"latitude": da.latitude, "longitude": da.longitude}))
        cm = cat.CMAPS.get(e.kind, ("viridis", "RdBu_r"))
        era5t = e.era5t_steps
        da.name = k
        da.attrs = dict(units=units, long_name=e.long_name)
        variables[k] = da
        meta[k] = dict(kind=e.kind, units=units, summable=summable, step=detect_step(da.time.values)
                       if e.step != "monthly-by-hour" else "monthly",
                       long_name=e.long_name, convention=conv, cmap=cm[0], anom_cmap=cm[1], info=e.info, era5t=era5t)
    if not variables:
        raise ValueError("Nothing was loaded: the area/period/mask selects no data.")
    if derived:
        for name, (inputs, desc) in cat.DERIVED.items():
            if all(i in variables for i in inputs) and name not in variables:
                a, b = (variables[i] for i in inputs)
                if a.shape == b.shape and (a.time.values == b.time.values).all():
                    ws = np.hypot(a, b).astype("float32")
                    ws.name = name
                    ws.attrs = dict(units="m s-1", long_name=desc.split(" =")[0])
                    variables[name] = ws
                    meta[name] = dict(kind="state", units="m s-1", summable=False, step=meta[inputs[0]]["step"],
                                      long_name=ws.attrs["long_name"], convention="none", cmap="viridis",
                                      anom_cmap="RdBu_r", info=None, era5t=0)
                    log.append(f"{name}: derived, {desc}")
    subset = {}
    if bbox:
        subset["box N,W,S,E"] = tuple(round(float(x), 3) for x in bbox)
    if years:
        subset["years"] = tuple(years)
    if stride > 1:
        subset["sampling"] = f"1 of every {stride} rows and columns"
    if mask is not None:
        subset["polygon mask"] = "yes"
    return ClimateData(variables, meta, inv.path, inv.product, log, inv, subset, mask)
