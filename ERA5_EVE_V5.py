"""
ERA5_EVE_V5.py  (ERA5-EVE, version 5)
====================================
ERA5-EVE – ERA5 Explorer · Visualization · Exporter.
Browser GUI (Panel + HoloViews/GeoViews) on top of ERA5_EVE_V5_core.py.
Version history: CHANGELOG.txt in this folder.

Run inside the conda environment "era5eve" (see INSTALL.txt):

    python -m panel serve ERA5_EVE_V5.py --show --args "D:\\data\\my_era5_file.grib"
or
    python ERA5_EVE_V5.py "D:\\data\\my_era5_file.nc"
or double-click Start_ERA5-EVE.bat (Windows).

Layout
------
  left sidebar : 1 Data (inspect, choose variables/area/years/mask, load)
                 2 Time domain calculations  3 Map product
                 4 Map display settings
  centre       : interactive map (click a cell -> series below; draw polygons)
  bottom       : tabs "Time series" | "Anomalous steps" | "ENSO (ONI)"
  right        : tabs "Help" | "Series" | "Mask" | "Metadata" | "Export" |
                 "Session" | "Log"

Program sub-folders: docs, references, masks/countries,
masks/user, sessions, logs, cache, tests, tools.
"""
import os
import sys

# On Windows, make conda's C libraries (GDAL, ecCodes) visible when the
# script is launched from VS Code or another non-activated shell.
if os.name == "nt":
    _lib = os.path.join(sys.prefix, "Library")
    os.environ["PATH"] = os.path.join(_lib, "bin") + os.pathsep + os.environ.get("PATH", "")
    os.environ.setdefault("GDAL_DATA", os.path.join(_lib, "share", "gdal"))
    os.environ.setdefault("ECCODES_DEFINITION_PATH", os.path.join(_lib, "share", "eccodes", "definitions"))

import contextlib
import datetime as dt
import json
import traceback

import numpy as np
import pandas as pd
import panel as pn
import param
import holoviews as hv
import geoviews as gv
import cartopy.crs as ccrs

CODE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, CODE_DIR)
import ERA5_EVE_V5_core as core          # noqa: E402
import ERA5_EVE_V5_io as eio             # noqa: E402
import ERA5_EVE_V5_masks as masks        # noqa: E402
from ERA5_EVE_V5_help import (SAMPLING_TIP, VARIABLE_TIP, SCALING_TIP,  # noqa: E402
                              HELP_TEXT, BIN_NOTE, PERIOD_NOTE, EXPORT_NOTE, DATA_NOTE,  # noqa: E402
                              MASK_NOTE, SESSION_NOTE)

VERSION = core.VERSION
TITLE = f"ERA5-EVE v{VERSION} – Explorer · Visualization · Exporter"

hv.extension("bokeh")
gv.extension("bokeh")
pn.extension("tabulator", notifications=True, sizing_mode="stretch_width")

DIRS = {k: os.path.join(CODE_DIR, *k.split("/")) for k in
        ("docs", "references", "masks/countries", "masks/user", "sessions", "logs", "cache")}
for _d in DIRS.values():
    os.makedirs(_d, exist_ok=True)
COUNTRIES = os.path.join(DIRS["masks/countries"], "ne_50m_admin_0_countries.geojson")

PRODUCTS = {
    "step": "Selected time step",
    "step_anom": "Anomaly of selected step (vs baseline)",
    "mean": "Mean over period",
    "std": "Std. deviation over period",
    "min": "Minimum over period",
    "max": "Maximum over period",
    "trend": "Trend slope (per decade)",
    "trend_p": "Trend p-value",
}
BASEMAPS = {
    "Esri imagery": "EsriImagery",
    "OpenStreetMap": "OSM",
    "Carto light": "CartoLight",
    "Esri terrain": "EsriTerrain",
    "None (country borders only)": None,
}
PROJECTIONS = {
    "Web Mercator (basemap tiles)": "merc",
    "Plate Carrée (lon/lat, global)": "pc",
    "South Polar Stereographic": "sps",
    "North Polar Stereographic": "nps",
}
COLOUR_SCALES = {
    "Percentile cut (2–98 %)": "percentile",
    "Mean ± n standard deviations": "stddev",
    "Minimum – maximum": "minmax",
    "Manual limits (min, max below)": "manual",
}
CONVENTION_CHOICES = {"Automatic (as detected)": "auto", **{k: k for k in eio.CONVENTIONS}}
MAX_DISPLAY_CELLS = 1_500_000    # larger fields are thinned for display only (exports keep all cells)
MONTHS = {pd.Timestamp(2000, m, 1).strftime("%B"): m for m in range(1, 13)}


def _inv(d):
    return {v: k for k, v in d.items()}


def _proj(code, lon0=0.0):
    return {"merc": ccrs.GOOGLE_MERCATOR, "pc": ccrs.PlateCarree(central_longitude=lon0),
            "sps": ccrs.SouthPolarStereo(central_longitude=lon0),
            "nps": ccrs.NorthPolarStereo(central_longitude=lon0)}[code]


class _QuietTap(hv.streams.Tap):
    """Tap stream that does not make HoloViews redraw the map on every click.

    A plain Tap stream subscribes the plot's refresh(), so each click redrew the map and
    reset the user's zoom to the whole data area. The click is read
    by our own subscriber instead, and the marker is moved in place (_move_marker)."""

    def add_subscriber(self, subscriber, precedence=0):
        if getattr(subscriber, "__name__", "") == "refresh":
            return
        super().add_subscriber(subscriber, precedence)


class Explorer:
    def __init__(self, path: str = ""):
        self.inv = None
        self.data = None
        self.cache = {}
        self.oni = None
        self.field = None
        self.series_df = None
        self.series_title = ""
        self.series_units = ""
        self.mask_geom = None          # shapely geometry of the active mask
        self.mask_label = ""
        self.mask_features = None
        self._log = []
        self._borders = None
        self._logfile = os.path.join(DIRS["logs"], f"ERA5-EVE_V5_{dt.datetime.now():%Y%m%d_%H%M%S}.log")
        self._batching, self._in_redraw = 0, False
        self._pending_redraw = self._pending_series = False
        self._fresh = False            # True while loading: the first map shows the whole data area
        w = pn.widgets

        # ---------------- 1 · Data ----------------
        self.w_path = w.TextInput(name="Data: file (.grib, .nc, .zip) or folder", value=path)
        self.w_inspect = w.Button(name="1) Inspect", button_type="primary")
        self.inv_table = w.Tabulator(pd.DataFrame(), height=180, disabled=True, show_index=False,
                                     sizing_mode="stretch_width", visible=False)
        self.w_vars = w.MultiChoice(name="Variables to load", options=[], value=[])
        self.w_north = w.FloatInput(name="North", value=90.0, step=0.5, width=70)
        self.w_south = w.FloatInput(name="South", value=-90.0, step=0.5, width=70)
        self.w_west = w.FloatInput(name="West", value=-180.0, step=0.5, width=70)
        self.w_east = w.FloatInput(name="East", value=180.0, step=0.5, width=70)
        self.w_load_years = w.IntRangeSlider(name="Years to load", start=1940, end=2030, value=(1940, 2030))
        self.w_stride = w.IntInput(name="", value=1, start=1, end=20, width=80, align="center", margin=(0, 5))
        self.stride_help = w.TooltipIcon(value=SAMPLING_TIP, align="center", margin=(0, 0))
        self.w_cropmask = w.Checkbox(name="Crop to the active mask polygon (Mask tab)", value=False)
        self.w_conv = w.Select(name="Accumulation convention (accumulated variables)", options=CONVENTION_CHOICES,
                               value="auto")
        self.w_maxmb = w.IntInput(name="Memory limit (MB)", value=4000, start=200, end=64000, step=500)
        self.size_note = pn.pane.Markdown("", styles={"font-size": "11px"})
        self.w_load = w.Button(name="2) Load", button_type="success", disabled=True)
        self.status = pn.pane.Markdown("", styles={"font-size": "12px"})

        # ---------------- 2 · Time domain calculations ----------------
        self.w_var = w.Select(name="Variable", options={}, description=VARIABLE_TIP)
        self.w_freq = w.Select(name="Temporal resolution (bin size)",
                               options=_inv({k: v[0] for k, v in core.FREQUENCIES.items()}), value="year",
                               description="Length of the time blocks ('bins') into which the native steps are "
                                           "grouped. Each bin is labelled by its START date.")
        self.w_season = w.Select(name="Season", options=["All", "DJF", "MAM", "JJA", "SON"], value="All",
                                 visible=False)
        self.w_months = w.MultiChoice(name="Months (empty = all)",
                                      options={k[:3]: v for k, v in MONTHS.items()}, visible=False)
        self.w_hydro = w.Select(name="Hydrological year starts in", options=MONTHS, value=4, visible=False)
        self.w_stat = w.Select(name="Aggregation within each bin", options={},
                               description="How the native values inside one bin are combined into one value per "
                                           "pixel: sum (only for amounts such as precipitation), mean, min, max or std.")
        self.stat_note = pn.pane.Markdown("", styles={"font-size": "11px", "color": "#555"}, margin=(0, 10))
        self.w_cov = w.FloatSlider(name="Minimum bin coverage", start=0.5, end=1.0, step=0.05, value=1.0)
        self.w_years = w.IntRangeSlider(name="Analysis period", start=1940, end=2030, value=(1940, 2030))
        self.w_base = w.IntRangeSlider(name="Baseline (climatology)", start=1940, end=2030, value=(1991, 2020))
        self.base_note = pn.pane.Markdown("", styles={"font-size": "11px", "color": "#a35"}, margin=(0, 10))
        self.w_usemask = w.Checkbox(name="Apply the active mask to maps, statistics and exports", value=False)

        # ---------------- 3 · Map product ----------------
        self.w_product = w.Select(name="Map product", options=_inv(PRODUCTS), value="mean")
        self.w_step = w.DiscreteSlider(name="Time step (bin)", options=["-"], value="-")
        self.w_relative = w.Checkbox(name="Anomalies in % (amounts such as precipitation)", value=False)
        self.w_method = w.RadioButtonGroup(name="Trend method", options={"OLS": "ols", "Theil–Sen + Mann–Kendall": "sen"},
                                           value="ols")
        self.w_alpha = w.FloatInput(name="Significance level α", value=0.05, step=0.01, start=0.001, end=0.5)
        self.w_sigmask = w.Checkbox(name="Hide non-significant cells", value=False)

        # ---------------- 4 · Map display settings ----------------
        self.w_proj = w.Select(name="Map projection", options=PROJECTIONS, value="merc")
        self.w_basemap = w.Select(name="Basemap (Web Mercator only)", options=BASEMAPS, value="EsriImagery")
        self.w_borders = w.Checkbox(name="Country borders", value=True)
        self.w_cmap = w.Select(name="Colour map", options=["auto", "viridis", "cividis", "RdYlBu_r", "RdBu_r",
                                                          "YlGnBu", "BrBG", "Spectral_r", "turbo", "inferno"],
                               value="auto")
        self.w_opacity = w.FloatSlider(name="Map opacity", start=0.1, end=1.0, step=0.05, value=0.85)
        self.w_scale = w.Select(name="Colour scaling", options=COLOUR_SCALES, value="percentile",
                                description=SCALING_TIP)
        self.w_nstd = w.FloatInput(name="n (number of standard deviations)", value=2.0, step=0.5, start=0.5,
                                   end=10.0, visible=False)
        self.w_vmin = w.FloatInput(name="min", value=0.0, width=90, disabled=True)
        self.w_vmax = w.FloatInput(name="max", value=1.0, width=90, disabled=True)
        self.clim_note = pn.pane.Markdown("", styles={"font-size": "11px", "color": "#555"}, margin=(0, 10))
        self.w_update = w.Button(name="Update map", button_type="success")

        # ---------------- Series tab ----------------
        self.w_where = w.RadioButtonGroup(options=["Clicked cell", "Region mean"], value="Clicked cell")
        self.w_region = w.Select(name="Region", options=["Whole domain", "Active mask polygon", "Custom box (below)"],
                                 value="Whole domain")
        self.w_rn = w.FloatInput(name="N", value=0.0, width=70)
        self.w_rs = w.FloatInput(name="S", value=0.0, width=70)
        self.w_rw = w.FloatInput(name="W", value=0.0, width=70)
        self.w_re = w.FloatInput(name="E", value=0.0, width=70)
        self.w_tsanom = w.Checkbox(name="Plot anomalies", value=False)
        self.w_tstrend = w.Checkbox(name="Trend line", value=True)
        self.w_roll = w.IntInput(name="Running mean (steps, 0 = off)", value=0, start=0, end=240)
        self.w_z = w.FloatInput(name="|z| threshold", value=1.5, step=0.1, start=0.5)
        self.w_oni_path = w.TextInput(name="ONI file or URL", value=core.ONI_URL)
        self.w_oni_load = w.Button(name="Load ONI", button_type="default")
        self.w_maxlag = w.IntInput(name="Max lag (steps)", value=6, start=0, end=24)

        # ---------------- Mask tab ----------------
        self.w_maskfile = w.Select(name="Mask file (masks folder)", options=self._mask_files())
        self.w_maskpath = w.TextInput(name="… or full path to a .shp / .geojson / .gpkg / .kml / .kmz",
                                      placeholder=r"C:\my_polygons\basin.kml")
        self.w_maskread = w.Button(name="Read polygons", button_type="default")
        self.w_masknames = w.MultiChoice(name="Polygons to use (empty = all)", options=[], value=[],
                                         search_option_limit=300)
        self.w_maskuse = w.Button(name="Use as active mask", button_type="primary")
        self.w_drawuse = w.Button(name="Use drawn polygon(s) as mask", button_type="primary")
        self.w_drawname = w.TextInput(name="Save drawn polygon(s) as", value="my_polygon")
        self.w_drawsave = w.Button(name="Save to masks/user", button_type="default")
        self.w_drawclear = w.Button(name="Clear drawing", button_type="warning")
        self.w_maskclear = w.Button(name="No mask", button_type="default")
        self.mask_status = pn.pane.Markdown("**Active mask:** none", styles={"font-size": "12px"})

        # ---------------- Export tab ----------------
        self.w_outdir = w.TextInput(name="Export folder", value="")
        self.w_base_name = w.TextInput(name="File base name", value="")
        self.w_formats = w.CheckBoxGroup(
            name="Formats",
            options=["Map: GeoTIFF (.tif)", "Map: Google Earth (.kmz)", "Cube: GeoTIFF, one band per bin (.tif)",
                     "Cube: NetCDF (.nc)", "Series: CSV (.csv)", "Series: figure (.png)", "Report (.txt)"],
            value=["Map: GeoTIFF (.tif)", "Map: Google Earth (.kmz)", "Series: CSV (.csv)",
                   "Series: figure (.png)", "Report (.txt)"])
        self.w_export = w.Button(name="Export", button_type="primary")

        # ---------------- Session tab ----------------
        self.w_sess_name = w.TextInput(name="Session name", value="my_session")
        self.w_sess_save = w.Button(name="Save session", button_type="primary")
        self.w_sess_file = w.Select(name="Saved sessions", options=self._session_files())
        self.w_sess_load = w.Button(name="Load session", button_type="success")

        # ---------------- panes ----------------
        self.meta_pane = pn.pane.Str("No data loaded.", styles={"font-size": "11px"})
        self.folders_pane = pn.pane.Markdown("", styles={"font-size": "12px"})
        self.help_pane = pn.pane.Markdown(HELP_TEXT, styles={"font-size": "12.5px"})
        self.log_pane = pn.pane.Str("", styles={"font-size": "11px"})
        self.trend_info = pn.pane.Markdown("")
        self.extreme_table = w.Tabulator(pd.DataFrame(), height=300, disabled=True, show_index=True)
        self.enso_table = w.Tabulator(pd.DataFrame(), height=260, disabled=True, show_index=False)
        self.enso_plot = pn.pane.HoloViews(None, height=260)

        # map, click stream, drawing stream
        self.tap_xy = (0.0, 0.0)
        self.drawn = {"xs": [], "ys": []}
        self.rev = pn.widgets.IntInput(value=0, visible=False)
        self.marker_rev = pn.widgets.IntInput(value=0, visible=False)
        self.map_pane = self._new_map_pane()
        self.map_box = pn.Column(self.map_pane, sizing_mode="stretch_width", margin=0)
        self._build_map()
        self.series_pane = pn.pane.HoloViews(None, height=330)

        # ---------------- callbacks ----------------
        self.w_inspect.on_click(lambda *e: self.inspect())
        self.w_load.on_click(lambda *e: self.load())
        self.w_update.on_click(lambda *e: self.redraw())
        self.w_export.on_click(lambda *e: self.export())
        self.w_oni_load.on_click(lambda *e: self.load_oni())
        self.w_maskread.on_click(lambda *e: self.read_mask_file())
        self.w_maskuse.on_click(lambda *e: self.use_mask_file())
        self.w_drawuse.on_click(lambda *e: self.use_drawn())
        self.w_drawsave.on_click(lambda *e: self.save_drawn())
        self.w_drawclear.on_click(lambda *e: self.clear_drawn())
        self.w_maskclear.on_click(lambda *e: self.set_mask(None, ""))
        self.w_sess_save.on_click(lambda *e: self.save_session())
        self.w_sess_load.on_click(lambda *e: self.load_session())
        for wd in (self.w_vars, self.w_north, self.w_south, self.w_west, self.w_east, self.w_load_years,
                   self.w_stride, self.w_cropmask):
            wd.param.watch(lambda *e: self._update_size_note(), "value")
        self.w_var.param.watch(self._on_var, "value")
        self.w_freq.param.watch(self._on_freq, "value")
        self.w_scale.param.watch(lambda *e: self._toggle_clim(), "value")
        for wd in (self.w_basemap, self.w_proj, self.w_borders):
            wd.param.watch(lambda *e: self._rebuild_map(), "value")
        for wd in (self.w_season, self.w_months, self.w_stat, self.w_cov, self.w_years, self.w_base,
                   self.w_product, self.w_step, self.w_relative, self.w_method, self.w_alpha, self.w_sigmask,
                   self.w_cmap, self.w_opacity, self.w_nstd, self.w_vmin, self.w_vmax, self.w_hydro, self.w_usemask):
            wd.param.watch(lambda *e: self.redraw(), "value")
        for wd in (self.w_where, self.w_region, self.w_tsanom, self.w_tstrend, self.w_roll, self.w_z,
                   self.w_maxlag, self.w_rn, self.w_rs, self.w_rw, self.w_re):
            wd.param.watch(lambda *e: self.update_series(), "value")

        self.log(f"{TITLE} started. Program folder: {CODE_DIR}")
        # The theme button (and the browser's reload) opens a new page, i.e. a new session.
        # Keep the data and settings of the previous page instead of starting from zero
        prev = pn.state.cache.get("era5eve_last")
        pn.state.cache["era5eve_last"] = self
        if prev is not None and prev is not self and prev.data is not None:
            prev_view = prev._capture_view()
            if self._restore_from(prev):    # widgets are copied now, before the page is built
                pn.state.onload(lambda: self._restore_map(prev_view))
        elif path and os.path.exists(path.strip().strip('"')):
            pn.state.onload(lambda: (self.inspect(), self.load()))

    # ------------------------------------------------------------------
    # logging
    # ------------------------------------------------------------------
    def log(self, msg):
        line = f"{dt.datetime.now():%H:%M:%S}  {msg}"
        self._log.append(line)
        if os.environ.get("ERA5_LOG_STDOUT"):
            print(line, flush=True)
        try:
            with open(self._logfile, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
        self.log_pane.object = "\n".join(self._log[-300:])

    def notify(self, msg, kind="info"):
        self.log(msg)
        if pn.state.notifications is not None:
            getattr(pn.state.notifications, kind)(msg, duration=6000)

    @contextlib.contextmanager
    def batch(self):
        """One redraw per user action (several redraws in one round trip make the browser fail
        with "reference pNNNN isn't known")."""
        self._batching += 1
        try:
            with pn.io.hold():
                yield
        finally:
            self._batching -= 1
        if self._batching == 0:
            redraw, series = self._pending_redraw, self._pending_series
            self._pending_redraw = self._pending_series = False
            if redraw:
                self.redraw()
            elif series:
                self.update_series()

    def _toggle_clim(self):
        self.w_vmin.disabled = self.w_vmax.disabled = self.w_scale.value != "manual"
        self.w_nstd.visible = self.w_scale.value == "stddev"
        self.redraw()

    @staticmethod
    def _mask_files():
        files = masks.list_mask_files(masks.MASK_DIR)
        return {os.path.relpath(f, masks.MASK_DIR): f for f in files} or {"(no files in masks/)": ""}

    @staticmethod
    def _session_files():
        files = sorted(f for f in os.listdir(DIRS["sessions"]) if f.endswith(".json"))
        return files or ["(none saved yet)"]

    # ------------------------------------------------------------------
    # 1 · inspect and load
    # ------------------------------------------------------------------
    def _path(self):
        return self.w_path.value.strip().strip('"').strip("'")

    def inspect(self):
        path = self._path()
        self.log(f"Inspect: {path}")
        if not path:
            self.status.object = "⚠️ Enter the path of a GRIB / NetCDF / zip file or a folder first."
            return
        self.status.object = "⏳ Inspecting …"
        try:
            self.inv = core.inspect(path, progress=self.log)
        except Exception as e:  # noqa: BLE001
            self.inv = None
            self.w_load.disabled = True
            self.status.object = f"❌ {e}"
            self.notify(f"Inspect failed: {e}", "error")
            self.log(traceback.format_exc())
            return
        inv = self.inv
        tab = inv.table()
        self.inv_table.value = tab[["key", "description", "step", "first", "last", "MB in memory"]]
        self.inv_table.visible = True
        n, w_, s, e = inv.bounds
        y0 = min(v.t0.year for v in inv.entries.values())
        y1 = max(v.t1.year for v in inv.entries.values())
        with self.batch():
            self.w_vars.param.update(options=list(inv.entries), value=list(inv.entries))
            self.w_north.value, self.w_south.value = round(n, 3), round(s, 3)
            self.w_west.value, self.w_east.value = round(w_, 3), round(e, 3)
            self.w_load_years.param.update(start=y0, end=max(y1, y0 + 1), value=(y0, y1))
            self.meta_pane.object = "INSPECTION (nothing loaded yet)\n\n" + inv.text()
        self.w_load.disabled = False
        self._update_size_note()
        msg = f"🔎 {len(inv.entries)} variable(s), {inv.product}. Choose what to load, then **2) Load**."
        if inv.warnings:
            msg += f"  ⚠️ {len(inv.warnings)} warning(s): see Metadata."
        self.status.object = msg
        self.log(inv.text())

    def _load_args(self):
        n, s, w_, e = self.w_north.value, self.w_south.value, self.w_west.value, self.w_east.value
        bbox = None
        if self.inv is not None:
            bn, bw, bs, be = self.inv.bounds
            if (n, w_, s, e) != (round(bn, 3), round(bw, 3), round(bs, 3), round(be, 3)):
                bbox = (n, w_, s, e)
        years = tuple(self.w_load_years.value)
        if self.inv is not None:
            y0 = min(v.t0.year for v in self.inv.entries.values())
            y1 = max(v.t1.year for v in self.inv.entries.values())
            if years == (y0, y1):
                years = None
        mask = self.mask_geom if self.w_cropmask.value else None
        return bbox, years, mask

    def _update_size_note(self):
        if self.inv is None or not self.w_vars.value:
            self.size_note.object = ""
            return
        bbox, years, mask = self._load_args()
        if mask is not None:
            mw, ms, me, mn = mask.bounds
            bbox = (mn, mw, ms, me) if bbox is None else bbox
        mb = eio.estimate_mb(self.inv, self.w_vars.value, bbox, years, self.w_stride.value)
        warn = " ⚠️ above the memory limit: reduce area, years or variables, or thin the grid." \
            if mb > self.w_maxmb.value else ""
        self.size_note.object = f"Estimated memory: **{mb:,.0f} MB**{warn}"

    def load(self):
        if self.inv is None:
            self.inspect()
            if self.inv is None:
                return
        bbox, years, mask = self._load_args()
        conv = None
        if self.w_conv.value != "auto":
            conv = {k: self.w_conv.value for k, v in self.inv.entries.items() if v.kind in ("water", "energy")}
        self.log(f"Load: vars={self.w_vars.value} box={bbox} years={years} stride={self.w_stride.value} "
                 f"mask={'yes' if mask is not None else 'no'} convention={self.w_conv.value}")
        self.status.object = "⏳ Loading data …"
        try:
            with pn.param.set_values(self.map_pane, loading=True):
                self.data = core.load(self.inv, self.w_vars.value or None, bbox=bbox, years=years,
                                      stride=self.w_stride.value, mask=mask, conventions=conv,
                                      max_mb=self.w_maxmb.value, progress=self.log)
        except Exception as e:  # noqa: BLE001
            self.status.object = f"❌ {e}"
            self.notify(f"Load failed: {e}", "error")
            self.log(traceback.format_exc())
            return
        d = self.data
        self._last_var_step = (None, None)
        self._fresh = True
        try:
            self._load_ui(d, mask)
        finally:
            self._fresh = False

    def _load_ui(self, d, mask):
        with self.batch():
            self.cache.clear()
            times = [pd.DatetimeIndex(v.time.values) for v in d.variables.values()]
            y0, y1 = min(t.year.min() for t in times), max(t.year.max() for t in times)
            y1 = max(y1, y0 + 1)
            self.w_years.param.update(start=int(y0), end=int(y1), value=(int(y0), int(y1)))
            b0, b1 = self.w_base.value
            b0, b1 = max(b0, y0), min(b1, y1)
            if b1 <= b0:
                b0, b1 = int(y0), int(y1)
            self.w_base.param.update(start=int(y0), end=int(y1), value=(int(b0), int(b1)))
            self.base_note.object = ("⚠️ Baseline shorter than 30 years (WMO normals use 30 years)."
                                     if b1 - b0 + 1 < 30 else "")
            s = d.spatial_info()
            latc = (s["lat_min"] + s["lat_max"]) / 2
            self.w_hydro.value = core.default_hydro_start(latc)
            self.tap_xy = ((s["lon_min"] + s["lon_max"]) / 2, latc)
            self.w_rn.value, self.w_rs.value = round(s["lat_max"], 2), round(s["lat_min"], 2)
            self.w_rw.value, self.w_re.value = round(s["lon_min"], 2), round(s["lon_max"], 2)
            presets = core.presets_for((s["lat_max"], s["lon_min"], s["lat_min"], s["lon_max"]))
            self.w_region.options = ["Whole domain", "Active mask polygon", "Custom box (below)", *presets]
            if s["lat_max"] > 84 or s["lat_min"] < -84:
                self.w_proj.value = "pc"
            if not self.w_outdir.value:
                path = self._path()
                base = path if os.path.isdir(path) else os.path.dirname(os.path.abspath(path))
                self.w_outdir.value = os.path.join(base, "outputs_ERA5-EVE")
            self.meta_pane.object = d.metadata_text()
            self.w_var.param.update(
                options={f"{d.meta[k]['long_name']} ({k}) [{d.meta[k]['units']}]": k for k in d.variables},
                value=next(iter(d.variables)))
            self.w_usemask.value = mask is not None
            self._on_var()
            self._update_folders()
            self._rebuild_map()
            self.status.object = f"✅ Loaded {len(d.variables)} variable(s) from {os.path.basename(d.source)}"
            self.notify(f"Loaded {d.source}", "success")
            self.redraw()

    def _update_folders(self):
        self.folders_pane.object = (
            f"**Program:** `{CODE_DIR}`  \n"
            f"**Raw data:** `{self._path() or '-'}`  \n"
            f"**Exports:** `{self.w_outdir.value or '-'}`  \n"
            f"**Masks:** `{masks.MASK_DIR}`  \n"
            f"**Sessions:** `{DIRS['sessions']}` · **Logs:** `{DIRS['logs']}`")

    def _meta(self):
        return self.data.meta[self.w_var.value]

    def _on_var(self, *e):
        if not self.data or self.w_var.value is None:
            return
        m = self._meta()
        opts = {core.STATISTICS[s]: s for s in core.stats_for(m)}
        freqs = core.frequencies_for(m["step"])
        with self.batch():
            fopts = {core.FREQUENCIES[f][0]: f for f in freqs}
            if self.w_freq.value in freqs and m["step"] == getattr(self, "_last_var_step", (None, None))[1]:
                fval = self.w_freq.value
            else:
                fval = core.default_frequency(self.data.variables[self.w_var.value].time.values, m["step"])
            self._last_var_step = (self.w_var.value, m["step"])
            self.w_freq.param.update(options=fopts, value=fval)
            self.w_stat.param.update(options=opts, value="sum" if "sum" in opts.values() else "mean")
            self.w_relative.visible = bool(m.get("summable"))
            self._on_freq()
            self.redraw()

    def _on_freq(self, *e):
        f = self.w_freq.value
        self.w_season.visible = f == "season"
        self.w_months.visible = f in ("native", "day", "month")
        self.w_hydro.visible = f == "hydro"
        self.w_stat.disabled = f == "native"
        step = self._meta()["step"] if self.data and self.w_var.value else "native"
        self.stat_note.object = (f"*Native: each bin is one {step} value, so no aggregation is applied.*"
                                 if f == "native" else "")
        self.redraw()

    # ------------------------------------------------------------------
    # masks
    # ------------------------------------------------------------------
    def _mask_source(self):
        return self.w_maskpath.value.strip().strip('"') or self.w_maskfile.value

    def read_mask_file(self):
        src = self._mask_source()
        if not src:
            self.notify("Choose a mask file first", "warning")
            return
        try:
            feats = masks.read_features(src)
        except Exception as e:  # noqa: BLE001
            self.notify(f"Could not read {src}: {e}", "error")
            self.log(traceback.format_exc())
            return
        self.mask_features = (src, feats)
        names = sorted({n for n, _ in feats})
        self.w_masknames.param.update(options=names, value=[])
        self.log(f"Read {len(feats)} polygon(s) from {src}")
        self.notify(f"{len(feats)} polygon(s) read. Pick names (or none = all), then 'Use as active mask'.")

    def use_mask_file(self):
        if self.mask_features is None or self.mask_features[0] != self._mask_source():
            self.read_mask_file()
            if self.mask_features is None:
                return
        src, feats = self.mask_features
        try:
            g = masks.union(feats, self.w_masknames.value)
        except Exception as e:  # noqa: BLE001
            self.notify(str(e), "error")
            return
        label = os.path.basename(src) + (f" [{', '.join(self.w_masknames.value)}]" if self.w_masknames.value else "")
        self.set_mask(g, label)

    def _drawn_geom(self):
        data = self.draw_stream.data if self.draw_stream is not None else None
        xs, ys = (data or {}).get("xs", []), (data or {}).get("ys", [])
        if not xs:
            xs, ys = self.drawn["xs"], self.drawn["ys"]
        xs2, ys2 = [], []
        for x, y in zip(xs, ys):
            x, y = np.asarray(x, float), np.asarray(y, float)
            if x.size and (np.abs(x).max() > 360 or np.abs(y).max() > 90):   # projected metres -> degrees
                pts = ccrs.PlateCarree().transform_points(self._projection(), x, y)
                x, y = pts[:, 0], pts[:, 1]
            xs2.append(list(x))
            ys2.append(list(y))
        self.drawn = {"xs": xs2, "ys": ys2}
        return masks.polygons_from_xy(xs2, ys2)

    def use_drawn(self):
        try:
            g = self._drawn_geom()
        except Exception as e:  # noqa: BLE001
            self.notify(str(e), "warning")
            return
        self.set_mask(g, "drawn polygon(s)")

    def save_drawn(self):
        try:
            g = self._drawn_geom()
            name = "".join(c for c in self.w_drawname.value if c.isalnum() or c in "-_ ") or "my_polygon"
            p = masks.save_geojson(g, os.path.join(masks.USER_MASK_DIR, name + ".geojson"), name)
        except Exception as e:  # noqa: BLE001
            self.notify(str(e), "warning")
            return
        self.w_maskfile.options = self._mask_files()
        self.notify(f"Saved {p}", "success")

    def clear_drawn(self):
        self.drawn = {"xs": [], "ys": []}
        self._rebuild_map()

    def set_mask(self, geom, label):
        self.mask_geom, self.mask_label = geom, label
        self.mask_status.object = ("**Active mask:** none" if geom is None else
                                   f"**Active mask:** {label}  \n{masks.describe(geom)}")
        self.log(f"Mask: {label or 'none'}")
        with self.batch():
            self.cache.clear()
            self.w_usemask.value = geom is not None
            if geom is not None and self.w_where.value == "Region mean":
                self.w_region.value = "Active mask polygon"
            self._rebuild_map()
            self._update_size_note()
            self.redraw()

    def _grid_mask(self, da):
        if self.mask_geom is None:
            return None
        key = ("mask", id(self.mask_geom), da.latitude.size, da.longitude.size,
               float(da.latitude[0]), float(da.longitude[0]))
        if key not in self.cache:
            m = masks.grid_mask(da.latitude.values, da.longitude.values, self.mask_geom)
            self.cache[key] = m
            if m.sum() == 0:
                self.notify("The mask does not cover any grid cell of the data", "warning")
        return self.cache[key]

    # ------------------------------------------------------------------
    # computation (cached)
    # ------------------------------------------------------------------
    def settings(self):
        f = self.w_freq.value
        return dict(variable=self.w_var.value, resolution=f, statistic=self.w_stat.value,
                    season=self.w_season.value if f == "season" else None,
                    months=tuple(self.w_months.value) if f in ("native", "day", "month") else (),
                    hydro_start=self.w_hydro.value if f == "hydro" else None,
                    period=tuple(self.w_years.value), baseline=tuple(self.w_base.value),
                    min_coverage=self.w_cov.value, product=self.w_product.value,
                    trend_method=self.w_method.value, alpha=self.w_alpha.value,
                    relative_anomaly=self.w_relative.value and self.w_relative.visible,
                    mask=self.mask_label if (self.w_usemask.value and self.mask_geom is not None) else "")

    def agg_full(self):
        """Aggregated bins over the whole record (used for the baseline climatology)."""
        s = self.settings()
        key = ("agg", s["variable"], s["resolution"], s["statistic"], s["season"], s["months"], s["min_coverage"],
               s["hydro_start"], s["mask"])
        if key not in self.cache:
            da = self.data.variables[s["variable"]]
            if s["mask"]:
                m = self._grid_mask(da)
                da = da.where(np.asarray(m)[None, :, :])
            stat = s["statistic"] if s["resolution"] != "native" else "mean"
            self.cache[key] = core.aggregate(da, s["resolution"], stat, self._meta()["step"],
                                             season=s["season"], months=list(s["months"]) or None,
                                             years=None, min_coverage=s["min_coverage"],
                                             hydro_start=s["hydro_start"] or 4)
        return self.cache[key]

    @staticmethod
    def _cut(da, period):
        out = da.sel(time=(da.time.dt.year >= period[0]) & (da.time.dt.year <= period[1]))
        out.attrs = dict(da.attrs)
        return out

    def agg(self):
        return self._cut(self.agg_full(), self.settings()["period"])

    def trend(self):
        s = self.settings()
        key = ("trend", s["variable"], s["resolution"], s["statistic"], s["season"], s["months"], s["period"],
               s["min_coverage"], s["trend_method"], s["baseline"], s["hydro_start"], s["mask"])
        if key not in self.cache:
            self.cache[key] = core.trend(self.agg(), s["trend_method"], baseline=s["baseline"],
                                         reference=self.agg_full())
        return self.cache[key]

    def _label(self, t):
        return core.bin_label(t, self.w_freq.value, self._meta()["step"])

    def compute_field(self):
        s = self.settings()
        agg = self.agg()
        if agg.time.size == 0:
            raise ValueError("No complete bins in the analysis period: widen the period or lower the coverage.")
        labels = [self._label(t) for t in agg.time.values]
        if list(self.w_step.options) != labels:
            self.w_step.param.update(options=labels or ["-"], value=labels[-1] if labels else "-")
        idx = labels.index(self.w_step.value) if self.w_step.value in labels else len(labels) - 1
        var, units = s["variable"], agg.attrs.get("units", "")
        m = self._meta()
        cmap, anom_cmap = m["cmap"], m["anom_cmap"]
        p, diverging = s["product"], False
        stat_lbl = "value" if s["resolution"] == "native" else core.STATISTICS.get(s["statistic"], s["statistic"])
        res_lbl = core.FREQUENCIES[s["resolution"]][0]
        if p == "step":
            f = agg.isel(time=idx)
            title = f"{var} {stat_lbl.lower()} – {labels[idx]}"
        elif p == "step_anom":
            an = core.anomalies(agg, s["baseline"], relative=s["relative_anomaly"], reference=self.agg_full())
            f = an.isel(time=idx)
            units = an.attrs["units"]
            title = f"{var} anomaly {labels[idx]} (vs {s['baseline'][0]}–{s['baseline'][1]})"
            cmap, diverging = anom_cmap, True
        elif p in ("mean", "std", "min", "max"):
            f = getattr(agg, p)("time", skipna=False)
            if p == "std":
                cmap = "viridis"
            title = f"{PRODUCTS[p]} of {var} {stat_lbl.lower()} ({res_lbl}, {labels[0]} to {labels[-1]}, n={len(labels)})"
        else:
            tr = self.trend()
            if p == "trend":
                f = tr.slope
                if self.w_sigmask.value:
                    f = f.where(tr.p_value < s["alpha"])
                units = f.attrs.get("units", f"{units}/decade")
                cmap, diverging = anom_cmap, True
                title = f"{var} trend ({tr.attrs['method']}, {tr.attrs['period']}, n={tr.attrs['n']})"
            else:
                f = tr.p_value
                units, cmap = "p", "magma"
                title = f"{var} trend p-value ({tr.attrs['method']})"
        f = f.copy()
        f.name = var
        if s["mask"]:
            title += " · masked"
        title = f"{title}  [{units}]"
        f.attrs.update(units=units, title=title)
        if self.w_cmap.value != "auto":
            cmap = self.w_cmap.value
        v = f.values[np.isfinite(f.values)]
        if self.w_scale.value != "manual" and v.size:
            if p == "trend_p":
                lo, hi = 0.0, 0.2          # p-values: always the range that matters for a test
            else:
                lo, hi = core.colour_limits(v, self.w_scale.value, diverging, self.w_nstd.value or 2.0)
            self.w_vmin.value, self.w_vmax.value = lo, hi
        lo, hi = self.w_vmin.value, self.w_vmax.value
        self.clim_note.object = ""
        if v.size:
            out = 100.0 * float(np.mean((v < lo) | (v > hi)))
            how = {"percentile": "2nd–98th percentile", "minmax": "minimum – maximum", "manual": "manual limits",
                   "stddev": f"mean ± {self.w_nstd.value or 2.0:g} σ"}[self.w_scale.value]
            if self.w_scale.value != "manual":
                how = "fixed for p-values" if p == "trend_p" else how + (", symmetric around 0" if diverging else "")
            f.attrs["colour_scaling"] = f"{lo:.6g} to {hi:.6g} {units} ({how})"
            self.clim_note.object = (
                f"Colours: **{lo:.4g} to {hi:.4g} {units}** ({how}). Map values: min {v.min():.4g}, max {v.max():.4g}, "
                f"mean {v.mean():.4g}, σ {v.std():.4g}. {out:.1f} % of the cells are outside the colour limits "
                "and take the end colours.")
        f.attrs.update(cmap=cmap, clim=(self.w_vmin.value, self.w_vmax.value))
        return f

    # ------------------------------------------------------------------
    # map
    # ------------------------------------------------------------------
    def redraw(self):
        if not self.data or self.w_var.value is None:
            return
        if self._batching or self._in_redraw:
            self._pending_redraw = self._pending_redraw or self._batching > 0
            return
        self._in_redraw = True
        try:
            with pn.io.hold():
                view = self._capture_view()
                self._redraw()
                self._apply_view(view)
        finally:
            self._in_redraw = False

    def _redraw(self):
        try:
            self.map_pane.loading = True
            self.field = self.compute_field()
            self.status.object = f"🗺️ {self.field.attrs['title']}"
        except Exception as e:  # noqa: BLE001
            self.field = None
            self.status.object = f"⚠️ {e}"
            self.notify(str(e), "warning")
            self.log(traceback.format_exc())
        finally:
            self.map_pane.loading = False
        self.rev.value += 1
        self._update_series_now()

    def _lon0(self):
        if self.data is None:
            return 0.0
        s = self.data.spatial_info()
        return float((s["lon_min"] + s["lon_max"]) / 2) if s["lon_max"] > 180 else 0.0

    def _projection(self):
        return _proj(self.w_proj.value, self._lon0() if self.w_proj.value != "merc" else 0.0)

    def _display_field(self, f):
        ny, nx = f.shape
        k = int(np.ceil(np.sqrt(ny * nx / MAX_DISPLAY_CELLS))) if ny * nx > MAX_DISPLAY_CELLS else 1
        if k > 1:
            f = f.isel(latitude=slice(None, None, k), longitude=slice(None, None, k))
        if self.w_proj.value == "merc":
            f = f.where((f.latitude <= 85) & (f.latitude >= -85), drop=True)
        elif self.w_proj.value in ("sps", "nps"):     # polar maps: show only that hemisphere
            sel = f.latitude <= 0 if self.w_proj.value == "sps" else f.latitude >= 0
            if bool(sel.any()):
                f = f.where(sel, drop=True)
        return f, k

    def _map_element(self, rev=0):
        f = self.field
        crs = ccrs.PlateCarree()
        if f is None:
            if self.data is not None:
                s = self.data.spatial_info()
                ext = (np.array([s["lon_min"], s["lon_max"]]), np.array([s["lat_min"], s["lat_max"]]))
            else:
                ext = (np.array([-170.0, 170.0]), np.array([-60.0, 70.0]))
            img = gv.Image((ext[0], ext[1], np.full((2, 2), np.nan)), kdims=["longitude", "latitude"],
                           vdims=["value"], crs=crs)
            return img.opts(cmap="viridis", clim=(0, 1), colorbar=True, framewise=True, colorbar_position="right",
                            colorbar_opts={"width": 14}, clabel="", tools=["hover", "tap"], toolbar="right",
                            clipping_colors={"NaN": (0, 0, 0, 0)},
                            title="No data loaded" if self.data is None else "")
        fd, k = self._display_field(f)
        title = f.attrs["title"] + (f"  (display: every {k}th cell)" if k > 1 else "")
        img = gv.Image(fd, kdims=["longitude", "latitude"], vdims=[f.name], crs=crs)
        return img.opts(cmap=f.attrs["cmap"], clim=f.attrs["clim"], cnorm="linear", colorbar=True, framewise=True,
                        colorbar_position="right", colorbar_opts={"width": 14},
                        alpha=self.w_opacity.value, tools=["hover", "tap"], toolbar="right", title=title,
                        clabel="", clipping_colors={"NaN": (0, 0, 0, 0)})

    def _on_tap(self, *e):
        if self.tap.x is not None and self.tap.y is not None:
            self.tap_xy = self._lonlat(self.tap.x, self.tap.y)
            self.log(f"Map click: lon {self.tap_xy[0]:.2f}, lat {self.tap_xy[1]:.2f}")
            if not self._move_marker():
                self.marker_rev.value += 1
        self.update_series()

    def _move_marker(self):
        """Move the click marker in the browser without redrawing the map, so the user's
        zoom and pan are kept (a redraw resets the view to the whole data area).
        Returns False if the marker's plot was not found."""
        try:
            proj = ccrs.GOOGLE_MERCATOR if self.w_proj.value == "merc" else self._projection()
            x, y = proj.transform_point(self.tap_xy[0], self.tap_xy[1], ccrs.PlateCarree())
            found = []

            def visit(p):
                if type(p).__name__ == "GeoPointPlot" and "source" in p.handles:
                    src = p.handles["source"]
                    keys = list(src.data.keys())[:2]
                    if len(keys) == 2:
                        src.data = {keys[0]: np.array([x]), keys[1]: np.array([y])}
                        found.append(src)
            for plots in self.map_pane._plots.values():
                for plot in plots:
                    plot.traverse(visit)
            return bool(found)
        except Exception:  # noqa: BLE001
            return False

    def _dyn_layer(self, rev=0, mrev=0):
        # ONE DynamicMap draws the field, country borders, mask outline and click marker
        # (borders and mask always present, empty when off). With a second
        # DynamicMap (marker) projection changes did not reach the browser, and static border /
        # mask layers next to the DynamicMap were drawn in the mask's red style.
        empty = lambda grp: gv.Path([], crs=ccrs.PlateCarree(), group=grp)   # noqa: E731
        b = self._borders_el() or empty("Borders").opts(color="#333", line_width=0.8)
        m = self._mask_el() or empty("Mask").opts(color="#d62728", line_width=2.5)
        return self._map_element() * b * m * self._marker()

    def _marker(self, rev=0):
        return gv.Points([self.tap_xy], crs=ccrs.PlateCarree()).opts(color="black", marker="x", size=14,
                                                                      line_width=3)

    def _lonlat(self, x, y):
        if x is None or y is None:
            return self.tap_xy
        if abs(x) > 360 or abs(y) > 90:            # projected metres -> degrees
            lon, lat = ccrs.PlateCarree().transform_point(x, y, self._projection())
            return lon, lat
        return x, y

    def _borders_el(self):
        if not self.w_borders.value or not os.path.exists(COUNTRIES):
            return None
        if self._borders is None:
            try:
                import shapely
                geoms = np.array([g for _, g in masks.read_features(COUNTRIES)], dtype=object)
                self._borders = shapely.boundary(geoms)     # lines; no geopandas needed
            except Exception as e:  # noqa: BLE001
                self.log(f"Country borders not available: {e}")
                self._borders = False
        if self._borders is False:
            return None
        s = self.data.spatial_info() if self.data is not None else None
        proj = self.w_proj.value
        key = None if s is None else (s["lon_min"], s["lon_max"], s["lat_min"], s["lat_max"], proj)
        if getattr(self, "_borders_cache", (0, None))[0] == key and self._borders_cache[1] is not None:
            return self._borders_cache[1]          # map clicks redraw this layer: reuse it
        import shapely
        lines = self._borders                 # clip the LINES, so no box edges are drawn
        if s is not None and s["lon_max"] <= 180:
            lines = shapely.clip_by_rect(lines, s["lon_min"] - 5, s["lat_min"] - 5, s["lon_max"] + 5, s["lat_max"] + 5)
            lines = lines[~shapely.is_empty(lines)]
        if proj in ("sps", "nps"):           # polar maps show one hemisphere (see _display_field)
            lines = shapely.clip_by_rect(lines, -180, -90, 180, 0) if proj == "sps" else \
                shapely.clip_by_rect(lines, -180, 0, 180, 90)
            lines = lines[~shapely.is_empty(lines)]
        el = gv.Path(list(lines), crs=ccrs.PlateCarree(), group="Borders").opts(color="#333", line_width=0.8)
        self._borders_cache = (key, el)
        return el

    def _mask_el(self):
        if self.mask_geom is None:
            return None
        g = self.mask_geom.boundary
        if self.data is not None:      # draw only the part near the data, so the map keeps its extent
            from shapely.geometry import box
            s = self.data.spatial_info()
            if s["lon_max"] <= 180:
                g = g.intersection(box(s["lon_min"] - 2, s["lat_min"] - 2, s["lon_max"] + 2, s["lat_max"] + 2))
        if g.is_empty:
            return None
        return gv.Path([g], crs=ccrs.PlateCarree(), group="Mask").opts(color="#d62728", line_width=2.5)

    @staticmethod
    def _new_map_pane(obj=None):
        return pn.pane.HoloViews(obj, sizing_mode="stretch_width", min_height=360,
                                 styles={"min-height": "clamp(360px, 58vh, 900px)",
                                         "height": "clamp(360px, 58vh, 900px)"})

    def _build_map(self):
        self.map_dm = hv.DynamicMap(pn.bind(self._dyn_layer, rev=self.rev, mrev=self.marker_rev))
        poly = gv.Polygons([{"longitude": x, "latitude": y} for x, y in zip(self.drawn["xs"], self.drawn["ys"])],
                           kdims=["longitude", "latitude"], crs=ccrs.PlateCarree()).opts(
            fill_alpha=0.15, fill_color="#d62728", line_color="#d62728", line_width=2)
        self.draw_stream = hv.streams.PolyDraw(source=poly, drag=True, show_vertices=True, num_objects=10,
                                               vertex_style={"size": 6, "fill_color": "white"})
        self.poly_el = poly
        layers = []
        tiles = self.w_basemap.value
        merc = self.w_proj.value == "merc"
        if merc and tiles:
            layers.append(getattr(gv.tile_sources, tiles)())
        layers.append(self.map_dm)
        layers += [poly]
        ov = hv.Overlay(layers)
        opts = dict(responsive=True, active_tools=["wheel_zoom", "tap"], tools=["hover", "tap"], toolbar="right")
        if not merc:
            opts["projection"] = self._projection()
            opts["global_extent"] = False
        ov = ov.opts(**opts)
        # Clicks are read from the (static) polygon layer: a Tap stream on a DynamicMap that
        # returns an overlay receives no clicks.
        cbs = hv.streams.Stream._callbacks.get("bokeh", {})
        if hv.streams.Tap in cbs:            # same (GeoViews) click callback as a normal Tap
            cbs[_QuietTap] = cbs[hv.streams.Tap]
        self.tap = _QuietTap(source=poly, x=None, y=None)
        self.tap.add_subscriber(lambda **kw: self._on_tap())
        self._built = ((self.w_proj.value, self._lon0()), self._plot_crs())   # for _capture_view
        if self.map_pane.object is None:
            self.map_pane.object = ov
        else:   # a new pane: an in-place update would keep the old projection in the browser
            self.map_pane = self._new_map_pane(ov)
            self.map_box.objects = [self.map_pane]

    # ---- keep the user's zoom / pan ---------------------------------------------
    def _map_plot(self):
        try:
            for plots in self.map_pane._plots.values():
                for plot in plots:
                    if "x_range" in plot.handles:
                        return plot
        except Exception:  # noqa: BLE001
            pass
        return None

    def _plot_crs(self):
        return ccrs.GOOGLE_MERCATOR if self.w_proj.value == "merc" else self._projection()

    def _capture_view(self):
        """Current map view: projected ranges plus the lon/lat box they cover."""
        if self._fresh or self.data is None:
            return None
        plot = self._map_plot()
        if plot is None:
            return None
        xr, yr = plot.handles["x_range"], plot.handles["y_range"]
        try:
            x0, x1, y0, y1 = float(xr.start), float(xr.end), float(yr.start), float(yr.end)
        except (TypeError, ValueError):
            return None
        if not np.all(np.isfinite([x0, x1, y0, y1])):
            return None
        t = np.linspace(0, 1, 25)
        xs = np.r_[x0 + (x1 - x0) * t, np.full(25, x1), x1 - (x1 - x0) * t, np.full(25, x0)]
        ys = np.r_[np.full(25, y0), y0 + (y1 - y0) * t, np.full(25, y1), y1 - (y1 - y0) * t]
        built_key, built_crs = getattr(self, "_built", ((self.w_proj.value, self._lon0()), self._plot_crs()))
        ll = ccrs.PlateCarree().transform_points(built_crs, xs, ys)
        ok = np.isfinite(ll[:, 0]) & np.isfinite(ll[:, 1])
        box = None
        if ok.any():
            box = [ll[ok, 0].min(), ll[ok, 0].max(), ll[ok, 1].min(), ll[ok, 1].max()]
            for plat in (-90.0, 90.0):        # a pole inside the view (polar maps)
                px, py = built_crs.transform_point(0.0, plat, ccrs.PlateCarree())
                if np.isfinite(px) and x0 <= px <= x1 and y0 <= py <= y1:
                    box[0], box[1] = -180.0, 180.0
                    box[2 if plat < 0 else 3] = plat
            box = tuple(box)
        return {"proj": built_key, "xy": (x0, x1, y0, y1), "ll": box}

    def _apply_view(self, view):
        """Set the map back to a captured view (converted if the projection changed)."""
        if not view:
            return
        plot = self._map_plot()
        if plot is None:
            return
        if view["proj"] == (self.w_proj.value, self._lon0()):
            x0, x1, y0, y1 = view["xy"]
        elif view["ll"] is not None:
            lo0, lo1, la0, la1 = view["ll"]
            d = self.data.spatial_info()
            tol_x = 0.02 * (d["lon_max"] - d["lon_min"]) + 0.5
            tol_y = 0.02 * (d["lat_max"] - d["lat_min"]) + 0.5
            if (lo0 <= d["lon_min"] + tol_x and lo1 >= d["lon_max"] - tol_x and
                    la0 <= d["lat_min"] + tol_y and la1 >= d["lat_max"] - tol_y):
                return                    # the whole data area was shown: keep the new full view
            if self.w_proj.value == "merc":
                la0, la1 = max(la0, -85.0), min(la1, 85.0)
            elif self.w_proj.value == "sps":  # polar maps show one hemisphere only
                la1 = min(la1, 0.0)
            elif self.w_proj.value == "nps":
                la0 = max(la0, 0.0)
            if la1 <= la0 or lo1 <= lo0:
                return
            t = np.linspace(0, 1, 25)
            lons = np.r_[lo0 + (lo1 - lo0) * t, np.full(25, lo1), lo1 - (lo1 - lo0) * t, np.full(25, lo0)]
            lats = np.r_[np.full(25, la0), la0 + (la1 - la0) * t, np.full(25, la1), la1 - (la1 - la0) * t]
            xy = self._plot_crs().transform_points(ccrs.PlateCarree(), lons, lats)
            ok = np.isfinite(xy[:, 0]) & np.isfinite(xy[:, 1])
            if not ok.any():
                return
            x0, x1, y0, y1 = xy[ok, 0].min(), xy[ok, 0].max(), xy[ok, 1].min(), xy[ok, 1].max()
        else:
            return
        if x1 <= x0 or y1 <= y0:
            return
        xr, yr = plot.handles["x_range"], plot.handles["y_range"]
        xr.update(start=float(x0), end=float(x1))
        yr.update(start=float(y0), end=float(y1))

    # ---- restore after the page was reloaded (theme button, F5) ---------------------------
    _COPY_PANES = ("size_note", "status", "stat_note", "base_note", "mask_status", "meta_pane", "folders_pane",
                   "clim_note")

    def _restore_from(self, prev):
        """Copy data and widget settings from the previous page (called in __init__)."""
        try:
            self.inv, self.data, self.oni = prev.inv, prev.data, prev.oni
            self.cache = prev.cache
            self.mask_geom, self.mask_label = prev.mask_geom, prev.mask_label
            self.mask_features = getattr(prev, "mask_features", None)
            self.drawn, self.tap_xy = prev.drawn, prev.tap_xy
            self._last_var_step = getattr(prev, "_last_var_step", (None, None))
            self._log = list(prev._log)
            self._logfile = prev._logfile
            self.inv_table.param.update(value=prev.inv_table.value, visible=prev.inv_table.visible)
            for name in self._COPY_PANES:
                getattr(self, name).object = getattr(prev, name).object
            for name in [n for n in vars(prev) if n.startswith("w_")]:
                a, b = getattr(prev, name), getattr(self, name, None)
                if not isinstance(b, pn.widgets.Widget) or isinstance(b, pn.widgets.Button):
                    continue
                upd = {}
                for p in ("options", "start", "end", "step", "value", "disabled", "visible"):
                    if p in a.param and p in b.param and p != "name":
                        try:
                            if a.param[p].constant or a.param[p].readonly:
                                continue
                        except Exception:  # noqa: BLE001
                            pass
                        upd[p] = getattr(a, p)
                if upd:
                    try:
                        with param.parameterized.discard_events(b):
                            b.param.update(**upd)
                    except Exception as e:  # noqa: BLE001
                        self.log(f"  restore: could not set {name}: {e}")
            self.w_load.disabled = self.inv is None
            self.log("Page reloaded (theme switch or browser reload): data and settings kept.")
            return True
        except Exception:  # noqa: BLE001
            self.log("Could not restore the previous page:\n" + traceback.format_exc())
            return False

    def _restore_map(self, view=None):
        """Draw the restored data, then go back to the previous zoom (called once the page is open)."""
        self._fresh = True
        try:
            self._rebuild_map()
            self.redraw()
        finally:
            self._fresh = False
        self._apply_view(view)

    def _rebuild_map(self):
        try:
            if self.draw_stream is not None and self.draw_stream.data and self.draw_stream.data.get("xs"):
                self._drawn_geom()          # keep drawn polygons across rebuilds (lon/lat)
        except Exception:  # noqa: BLE001
            pass
        view = self._capture_view()
        with pn.io.hold():
            self._build_map()
            self._apply_view(view)
        self.log(f"Map rebuilt: projection={self.w_proj.value}, basemap={self.w_basemap.value}")

    # ------------------------------------------------------------------
    # time series
    # ------------------------------------------------------------------
    def update_series(self):
        if self._batching or self._in_redraw:
            self._pending_series = True
            return
        with pn.io.hold():
            self._update_series_now()

    def _update_series_now(self):
        if not self.data or self.w_var.value is None:
            return
        try:
            self._update_series()
        except Exception as e:  # noqa: BLE001
            self.series_pane.object = None
            self.trend_info.object = f"⚠️ {e}"
            self.log(traceback.format_exc())

    def _update_series(self):
        s = self.settings()
        full = self.agg_full()
        kind = "anomaly" if (s["product"] == "step_anom" or self.w_tsanom.value) else "value"
        if kind == "anomaly":
            full = core.anomalies(full, s["baseline"], relative=s["relative_anomaly"])
        units = full.attrs.get("units", "")
        if self.w_where.value == "Clicked cell":
            lon, lat = self.tap_xy
            ser, plat, plon = core.point_series(full, lat, lon)
            if ser is None:
                self.series_pane.object = None
                self.trend_info.object = f"No cell with data near {lat:.2f}, {lon:.2f}."
                return
            where = f"cell {plat:.2f}°, {plon:.2f}°"
        else:
            reg = self.w_region.value
            mask, bbox = None, None
            if reg == "Active mask polygon":
                if self.mask_geom is None:
                    raise ValueError("No active mask: choose or draw one in the Mask tab")
                mask = self._grid_mask(full)
            elif reg == "Custom box (below)":
                bbox = (self.w_rn.value, self.w_rw.value, self.w_rs.value, self.w_re.value)
            elif reg in core.REGION_PRESETS:
                bbox = core.REGION_PRESETS[reg]
            ser = core.region_mean(full, bbox=bbox, mask=mask)
            where = reg if reg != "Active mask polygon" else f"mask {self.mask_label}"
        ser_full = ser
        ser = self._cut(ser_full, s["period"])
        if ser.time.size == 0:
            raise ValueError("No bins inside the analysis period")
        x2 = lambda a: a.expand_dims(latitude=[0], longitude=[0])  # noqa: E731
        t = pd.DatetimeIndex(ser.time.values)
        y = ser.values.astype(float)
        df = pd.DataFrame({f"{s['variable']} {kind}": y}, index=t)
        df.index.name = "bin_start"
        df.insert(0, "bin", [self._label(i) for i in t])
        trend_txt = ""
        sub_annual = core.is_sub_annual(ser_full)
        if self.w_tstrend.value:
            yy = y
            if sub_annual and kind == "value":
                yy = core.anomalies(x2(ser), s["baseline"], reference=x2(ser_full)).squeeze(drop=True).values
            r = core.trend_1d(t, yy, s["trend_method"])
            if r:
                fitted = r["fitted"] + (np.nanmean(y) - np.nanmean(yy) if sub_annual and kind == "value" else 0)
                df["linear trend"] = fitted
                sig = "significant" if r["p"] < s["alpha"] else "not significant"
                switched = (" (Theil–Sen needs ≤ 400 bins: OLS used)"
                            if s["trend_method"] == "sen" and r["method"] == "ols" else "")
                trend_txt = (f"**Trend ({'Theil–Sen + MK' if r['method'] == 'sen' else 'OLS'}{switched}):** "
                             f"{r['slope_per_decade']:+.3g} {units}/decade, p = {r['p']:.3g} ({sig} at α={s['alpha']}), "
                             f"n = {r['n']}" + (" · deseasonalised" if sub_annual and kind == "value" else ""))
        if self.w_roll.value > 1:
            df[f"running mean ({self.w_roll.value})"] = df.iloc[:, 1].rolling(self.w_roll.value, center=True).mean()
        self.series_df = df
        self.series_units = units
        self.series_title = f"{s['variable']} {kind} – {where} – {core.FREQUENCIES[s['resolution']][0]}"
        curves = []
        for i, c in enumerate(df.columns[1:]):
            el = hv.Curve((df.index, df[c]), "time", hv.Dimension("y", label=units), label=c)
            if i == 0 and kind == "anomaly":
                el = hv.Spikes((df.index, df[c]), "time", hv.Dimension("y", label=units), label=c).opts(
                    line_width=3, color="#4477aa")
            elif i == 0:
                el = el.opts(color="#4477aa", line_width=1.5, tools=["hover"])
            else:
                el = el.opts(line_dash="dashed", line_width=2)
            curves.append(el)
        self.series_pane.object = hv.Overlay(curves).opts(title=self.series_title, responsive=True, height=320,
                                                           legend_position="top_left", show_grid=True, ylabel=units)
        self.trend_info.object = trend_txt
        an = ser if kind == "anomaly" else core.anomalies(x2(ser), s["baseline"], reference=x2(ser_full)
                                                          ).squeeze(drop=True)
        ex = core.anomalous_steps(ser, self.w_z.value, baseline=s["baseline"], reference=ser_full)
        ex.index = [self._label(i) for i in ex.index]
        self.extreme_table.value = ex.rename(columns={"value": f"anomaly vs baseline [{units}]",
                                                      "z": "z (baseline mean/std)"}).round(3)
        if self.oni is not None:
            corr = core.enso_lag_correlation(an, self.oni, s["resolution"], self.w_maxlag.value,
                                             step=self._meta()["step"], hydro_start=s["hydro_start"] or 4)
            self.enso_table.value = corr.round(3)
            if len(corr):
                self.enso_plot.object = hv.Bars(corr, "lag", "r").opts(
                    title="Correlation with ONI (ONI leading by lag steps)", responsive=True, height=250,
                    ylim=(-1, 1), color="#aa3377")

    def load_oni(self):
        try:
            self.oni = core.read_oni(self.w_oni_path.value.strip())
            self.notify(f"ONI loaded: {self.oni.index.min():%Y-%m} to {self.oni.index.max():%Y-%m}", "success")
            self.update_series()
        except Exception as e:  # noqa: BLE001
            self.notify(f"Could not read ONI: {e}", "error")

    # ------------------------------------------------------------------
    # export
    # ------------------------------------------------------------------
    def _default_base(self):
        s = self.settings()
        parts = [s["variable"], s["resolution"], s["statistic"], s["product"]]
        if s["product"] in ("step", "step_anom"):
            parts.append(self.w_step.value.replace("/", "-").replace(" ", "_").replace("–", "-").replace(":", ""))
        else:
            parts.append(f"{s['period'][0]}-{s['period'][1]}")
        if s["product"].startswith("trend"):
            parts.append(s["trend_method"])
        if s["mask"]:
            parts.append("masked")
        return "_".join(str(p) for p in parts)

    def export(self):
        if self.field is None:
            self.notify("Nothing to export yet", "warning")
            return
        out = self.w_outdir.value.strip().strip('"')
        base = self.w_base_name.value.strip() or self._default_base()
        fmts = self.w_formats.value
        files = []
        try:
            os.makedirs(out, exist_ok=True)
            j = lambda ext: os.path.join(out, base + ext)  # noqa: E731
            f = self.field
            tags = {**self.settings(), "program": f"ERA5-EVE v{VERSION}",
                    "acknowledgement": "Contains modified Copernicus Climate Change Service information"}
            if "Map: GeoTIFF (.tif)" in fmts:
                files.append(core.export_geotiff(f, j(".tif"), f.attrs["title"], tags=tags))
            if "Map: Google Earth (.kmz)" in fmts:
                files.append(core.export_kmz(f, j(".kmz"), f.attrs["title"], f.attrs["cmap"], *f.attrs["clim"],
                                             description=f.attrs["title"]))
            if "Cube: GeoTIFF, one band per bin (.tif)" in fmts:
                cube = self.agg()
                files.append(core.export_geotiff_stack(cube, j("_bins.tif"), [self._label(t) for t in cube.time.values],
                                                       tags=tags))
            if "Cube: NetCDF (.nc)" in fmts:
                files.append(core.export_netcdf(self.agg(), j("_cube.nc")))
            if self.series_df is not None and "Series: CSV (.csv)" in fmts:
                files.append(core.export_series_csv(self.series_df, j("_series.csv")))
            if self.series_df is not None and "Series: figure (.png)" in fmts:
                files.append(core.export_series_png(self.series_df.drop(columns="bin"), j("_series.png"),
                                                    self.series_title,
                                                    f"{self.series_df.columns[1]} [{self.series_units}]"))
            if "Report (.txt)" in fmts:
                files.append(core.write_report(j("_report.txt"), self.data,
                                               {**self.settings(), "map_title": f.attrs["title"],
                                                "colour_scaling": f.attrs.get("colour_scaling", ""),
                                                "series": self.series_title}, files))
            self.notify(f"Exported {len(files)} file(s) to {out}", "success")
            for p in files:
                self.log(f"  saved {p}")
            self._update_folders()
        except Exception as e:  # noqa: BLE001
            self.notify(f"Export failed: {e}", "error")
            self.log(traceback.format_exc())

    # ------------------------------------------------------------------
    # sessions (save / load all settings as JSON)
    # ------------------------------------------------------------------
    _SESSION_WIDGETS = ("w_path", "w_vars", "w_north", "w_south", "w_west", "w_east", "w_load_years", "w_stride",
                        "w_cropmask", "w_conv", "w_maxmb", "w_var", "w_freq", "w_season", "w_months", "w_hydro",
                        "w_stat", "w_cov", "w_years", "w_base", "w_usemask", "w_product", "w_relative",
                        "w_method", "w_alpha", "w_sigmask", "w_proj", "w_basemap", "w_borders", "w_cmap",
                        "w_opacity", "w_scale", "w_nstd", "w_vmin", "w_vmax", "w_where", "w_region", "w_rn", "w_rs",
                        "w_rw", "w_re", "w_tsanom", "w_tstrend", "w_roll", "w_z", "w_oni_path", "w_maxlag",
                        "w_outdir", "w_base_name", "w_formats", "w_step")

    def save_session(self):
        name = "".join(c for c in self.w_sess_name.value if c.isalnum() or c in "-_ ") or "session"
        vals = {}
        for k in self._SESSION_WIDGETS:
            v = getattr(self, k).value
            vals[k] = list(v) if isinstance(v, tuple) else v
        state = {"program": f"ERA5-EVE v{VERSION}", "saved": f"{dt.datetime.now():%Y-%m-%d %H:%M:%S}",
                 "widgets": vals, "tap": list(self.tap_xy), "drawn": self.drawn,
                 "mask": None if self.mask_geom is None else {"label": self.mask_label,
                                                              "geojson": __import__("shapely").geometry.mapping(
                                                                  self.mask_geom)}}
        path = os.path.join(DIRS["sessions"], name + ".json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=1, default=str)
        self.w_sess_file.options = self._session_files()
        self.notify(f"Session saved: {path}", "success")

    def load_session(self):
        fn = self.w_sess_file.value
        path = os.path.join(DIRS["sessions"], fn or "")
        if not fn or not os.path.isfile(path):
            self.notify("Choose a saved session first", "warning")
            return
        with open(path, encoding="utf-8") as f:
            st = json.load(f)
        w = st.get("widgets", {})
        if "w_scale" not in w and w.get("w_autoclim") is False:   # sessions saved before v5.1
            w["w_scale"] = "manual"
        self.log(f"Loading session {path} (saved {st.get('saved')})")
        self.w_path.value = w.get("w_path", "")
        self.inspect()
        if self.inv is None:
            return
        if st.get("mask"):
            from shapely.geometry import shape
            self.mask_geom = shape(st["mask"]["geojson"])
            self.mask_label = st["mask"]["label"]
            self.mask_status.object = f"**Active mask:** {self.mask_label}  \n{masks.describe(self.mask_geom)}"
        self.drawn = st.get("drawn", self.drawn)

        def setw(keys):
            for k in keys:
                if k in w:
                    wd = getattr(self, k)
                    v = w[k]
                    if isinstance(wd.value, tuple) and isinstance(v, list):
                        v = tuple(v)
                    try:
                        wd.value = v
                    except Exception as e:  # noqa: BLE001
                        self.log(f"  session: could not set {k}={v!r}: {e}")
        with self.batch():
            setw(("w_vars", "w_north", "w_south", "w_west", "w_east", "w_load_years", "w_stride", "w_cropmask",
                  "w_conv", "w_maxmb"))
        self.load()
        if self.data is None:
            return
        with self.batch():
            setw(("w_var",))
            setw(("w_freq",))
            setw([k for k in self._SESSION_WIDGETS if k not in ("w_path", "w_var", "w_freq", "w_step") and
                  not k.startswith(("w_vars", "w_north", "w_south", "w_west", "w_east", "w_load", "w_stride",
                                    "w_crop", "w_conv", "w_maxmb"))])
            self.tap_xy = tuple(st.get("tap", self.tap_xy))
            self._rebuild_map()
        if "w_step" in w and w["w_step"] in self.w_step.options:
            self.w_step.value = w["w_step"]
        self.notify(f"Session loaded: {fn}", "success")

    # ------------------------------------------------------------------
    # layout
    # ------------------------------------------------------------------
    def view(self):
        note = lambda t: pn.pane.Markdown(t, styles={"font-size": "11px", "color": "#555"}, margin=(0, 10))  # noqa: E731
        subtitle = lambda t: pn.pane.Markdown(f"**{t}**", styles={"font-size": "13px"}, margin=(0, 10))  # noqa: E731
        sidebar = [
            pn.Card(self.w_path, self.w_inspect, self.inv_table, self.w_vars,
                    pn.pane.Markdown("**Area (degrees; west > east crosses 180°)**", margin=(0, 10)),
                    pn.Row(self.w_north, self.w_south), pn.Row(self.w_west, self.w_east),
                    self.w_load_years,
                    pn.Row(pn.pane.HTML("Sampling", width=62, align="center", margin=(0, 0, 0, 10)),
                           self.w_stride, self.stride_help, sizing_mode="fixed", height=42),
                    self.w_cropmask, self.w_conv, self.w_maxmb,
                    self.size_note, self.w_load, self.status, note(DATA_NOTE),
                    title="1 · Data", collapsible=True),
            pn.Card(self.w_var, self.w_freq, self.w_season, self.w_months, self.w_hydro, note(BIN_NOTE),
                    self.w_stat, self.stat_note, self.w_cov, self.w_years, self.w_base, self.base_note,
                    note(PERIOD_NOTE), self.w_usemask,
                    title="2 · Time domain calculations", collapsible=True),
            pn.Card(self.w_product, self.w_step, self.w_relative,
                    pn.pane.Markdown("**Trend method**", margin=(0, 10)), self.w_method,
                    self.w_alpha, self.w_sigmask, title="3 · Map product", collapsible=True),
            pn.Card(subtitle("Map and basemap settings"), self.w_proj, self.w_basemap, self.w_borders,
                    pn.layout.Divider(margin=(5, 10)),
                    subtitle("Data display settings"), self.w_opacity, self.w_cmap, self.w_scale, self.w_nstd,
                    pn.Row(self.w_vmin, self.w_vmax), self.clim_note, self.w_update,
                    title="4 · Map display settings", collapsible=True, collapsed=True),
        ]
        series_settings = pn.Column(
            pn.pane.Markdown("**Which series to plot**"),
            self.w_where, self.w_region, pn.Row(self.w_rn, self.w_rs, self.w_rw, self.w_re),
            self.w_tsanom, self.w_tstrend, self.w_roll,
            pn.pane.Markdown("**Anomalous steps**"), self.w_z,
            pn.pane.Markdown("**ENSO (ONI)**"),
            self.w_oni_path, pn.Row(self.w_oni_load, self.w_maxlag),
            sizing_mode="stretch_width")
        tab_box = {"max-height": "calc(100vh - 230px)", "min-height": "300px"}
        col = lambda *o: pn.Column(*o, scroll=True, styles=tab_box, sizing_mode="stretch_width")  # noqa: E731
        mask_tab = col(self.mask_status, pn.pane.Markdown("**From a file**"), self.w_maskfile, self.w_maskpath,
                       self.w_maskread, self.w_masknames, self.w_maskuse, pn.layout.Divider(),
                       pn.pane.Markdown("**Draw on the map** (polygon tool in the map toolbar: double-click to "
                                        "start and to finish a polygon)"),
                       self.w_drawuse, self.w_drawname, pn.Row(self.w_drawsave, self.w_drawclear),
                       pn.layout.Divider(), self.w_maskclear,
                       pn.pane.Markdown(MASK_NOTE, styles={"font-size": "11px"}))
        session_tab = col(self.w_sess_name, self.w_sess_save, pn.layout.Divider(), self.w_sess_file,
                          self.w_sess_load, pn.pane.Markdown(SESSION_NOTE, styles={"font-size": "11px"}))
        bottom = pn.Tabs(
            ("Time series", pn.Column(self.trend_info, self.series_pane)),
            ("Anomalous steps", pn.Column(
                pn.pane.Markdown("Bins of the series above whose standardised anomaly |z| reaches the threshold. "
                                 "z = (value − baseline mean) / baseline standard deviation, per calendar month, "
                                 "day or season. Set the threshold in the **Series** tab on the right."),
                self.extreme_table)),
            ("ENSO (ONI)", pn.Column(
                pn.pane.Markdown("Lagged Pearson correlation between NOAA CPC ONI and the series anomalies "
                                 "(daily and hourly series are averaged to months first). Load ONI in the "
                                 "**Series** tab. Nominal p-values ignore autocorrelation."),
                pn.Row(self.enso_table, self.enso_plot))),
            dynamic=False)
        right = pn.Card(
            pn.Tabs(("Help", col(self.help_pane)),
                    ("Series", series_settings),
                    ("Mask", mask_tab),
                    ("Metadata", col(self.meta_pane)),
                    ("Export", col(pn.pane.Markdown("**Folders**"), self.folders_pane, pn.layout.Divider(),
                                   self.w_outdir, self.w_base_name,
                                   pn.pane.Markdown("*Leave the base name empty to build it from the settings.*"),
                                   self.w_formats, self.w_export,
                                   pn.pane.Markdown(EXPORT_NOTE, styles={"font-size": "11px"}))),
                    ("Session", session_tab),
                    ("Log", col(self.log_pane)),
                    sizing_mode="stretch_width"),
            title="Settings, info & export", collapsible=True, sizing_mode="stretch_width",
            styles={"flex": "1 1 330px", "max-width": "470px", "min-width": "300px"})
        map_title = pn.pane.Markdown("### Map product", margin=(0, 10, 0, 10))
        centre = pn.Column(map_title, self.map_box, bottom, sizing_mode="stretch_width",
                           styles={"flex": "3 1 560px", "min-width": "0"})
        main = pn.FlexBox(centre, right, flex_wrap="wrap", align_items="flex-start", gap="10px",
                          sizing_mode="stretch_width")
        self._update_folders()
        return pn.template.FastListTemplate(
            title=TITLE, sidebar=sidebar, main=[main], sidebar_width=330, accent="#1f5f8b",
            header_background="#1f5f8b")


def app(path=""):
    return Explorer(path).view()


PORT = 5006


def _free_port(first=PORT, tries=20):
    """First free port from `first` on. Without this, a second start on Windows stops
    with "WinError 10048" while another ERA5-EVE is still open."""
    import socket
    for port in range(first, first + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sk:
            if os.name != "nt":            # same rule as the web server (tornado)
                sk.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sk.bind(("", port))
                return port
            except OSError:
                continue
    return 0                               # let the system choose one


_default = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("ERA5_FILE", "")

if __name__ == "__main__":
    _port = _free_port()
    if _port != PORT:
        print(f"\nNOTE: port {PORT} is already in use, probably by another ERA5-EVE window that is still open.\n"
              f"      This one uses port {_port} instead. Look at the version number in the blue bar to tell\n"
              f"      them apart, and close the old window (or press Ctrl+C in it) to free its memory.\n", flush=True)
    print(f"ERA5-EVE v{VERSION}: http://localhost:{_port}/era5eve   (press Ctrl+C here to stop)", flush=True)
    pn.serve({"era5eve": lambda: app(_default)}, show=True, port=_port, title=f"ERA5-EVE v{VERSION}")
elif __name__.startswith("bokeh"):
    app(_default).servable()
