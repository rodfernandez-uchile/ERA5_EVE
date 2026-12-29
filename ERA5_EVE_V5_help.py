"""
ERA5_EVE_V5_help.py  (ERA5-EVE, version 5)
==========================================
Texts shown inside the GUI (Help tab, notes under the controls) and the ONE
reference list used by the Help tab, the README, the user guide and
references/REFERENCES_APA7.md. Edit texts here without touching the logic.
"""
from ERA5_EVE_V5_catalogue import VERSION

# How to cite the program (APA 7). Same details as CITATION.cff, both README files and
# Part 13 of the user guide: change all of them together.
REPOSITORY_URL = "https://github.com/rodfernandez-uchile/ERA5_EVE"
DOI_URL = "https://doi.org/10.5281/zenodo.25768036"          # all versions (always leads to the newest)
DOI_URL_5_1_1 = "https://doi.org/10.5281/zenodo.25768037"    # version 5.1.1 only
CITATION = ("Fernández, R. (2026). *ERA5-EVE: Explorer, Visualization and Exporter for ERA5 and ERA5-Land "
            f"data* (Version {VERSION}) [Computer software]. Zenodo. <{DOI_URL}>")
CREDITS = (
    "**Author:** Rodrigo Fernández, Universidad de Chile. © 2026, MIT License: free to use, change and share, "
    "keeping the copyright notice (see the file `LICENSE`)."
)
CITE_TEXT = (
    "If you use ERA5-EVE in a thesis, report or paper, please cite the program:\n\n"
    "> " + CITATION + "\n\n"
    f"This DOI covers all versions and leads to the newest one. To point to version 5.1.1 exactly, use "
    f"<{DOI_URL_5_1_1}>. Source code: <{REPOSITORY_URL}>.\n\n"
    "Cite also the **data set** you downloaded and the ERA5 (Hersbach et al., 2020) or ERA5-Land "
    "(Muñoz-Sabater et al., 2021) paper; the full entries are in the reference list below."
)
SOFTWARE_CREDITS = (
    "**Built with** open-source software: Panel, HoloViews, GeoViews and Bokeh (window, maps and plots); xarray, "
    "cfgrib, ecCodes and netCDF4 (reading data); cartopy, shapely, geopandas and rioxarray (projections, masks and GeoTIFF); "
    "NumPy, pandas, SciPy and Matplotlib. Country borders: Natural Earth (public domain)."
)

SAMPLING_TIP = (
    "Reads one of every n rows and columns of the grid, to save memory and time with large files. "
    "1 = every cell is read (full resolution, nothing is skipped). 2 = every second row and column, about 1/4 of "
    "the cells; 3 = about 1/9. The skipped cells are not averaged: they are not read, and exports do not contain them. "
    "Use 1 for final results."
)

VARIABLE_TIP = (
    "The active variable: the map, the plots and the exports show this one. The list holds the variables chosen in "
    "'Variables to load' (1 · Data) after clicking Load."
)

SCALING_TIP = (
    "How values are turned into colours. The colours always run evenly from a lower to an upper limit; this chooses the "
    "limits. Percentile cut: leaves out the lowest and highest 2 % of the cells. Mean ± n standard deviations: spreads the "
    "colours over the common values, useful when a few cells are very high or low (try n = 1 or 2). Minimum – maximum: whole range. "
    "Manual: type min and max. Cells beyond the limits take the end colours. The data do not change."
)

DATA_NOTE = (
    "ℹ️ **Inspect** opens the file(s) without reading the values: it lists the variables, their native "
    "time step, period, grid and memory size. Choose variables, area, years or a mask, then **Load**. "
    "Accepted: GRIB 1/2, NetCDF (new and legacy CDS formats), the .zip files the CDS returns, or a "
    "folder with many files (e.g. one per year). Large global files: choose a box, fewer years or "
    "a sampling of 2 or more so the data fit in memory."
)

BIN_NOTE = (
    "ℹ️ **Bin** = one block of time of the chosen resolution (one day, month, season, year…). "
    "The native values inside each bin are combined into ONE value per pixel. A bin is labelled by "
    "its **start date** (e.g. MAM 1990 = 1990-03-01, DJF 1990/91 = 1990-12-01)."
)

PERIOD_NOTE = (
    "ℹ️ **Analysis period** = the interval used by every map, series, trend, table and export "
    "(bins whose *start* year is inside it). **Baseline** = reference years used *only* for the "
    "climatology that anomalies, z-scores and deseasonalised trends are measured against; it is taken "
    "from the whole record, so it may lie outside the analysis period (WMO normals: 30 years, e.g. 1991–2020)."
)

MASK_NOTE = (
    "**About masks.** A cell belongs to the mask when its **centre** is inside the polygon (if no centre "
    "falls inside a very small polygon, the cells touching it are used). The active mask can (a) crop "
    "the data when loading (Data card), (b) blank cells outside it in maps, statistics and exports "
    "(Time domain calculations card), and (c) define the region of the regional-mean series (Series tab).  \n"
    "**Files:** shapefile (.shp with its .dbf/.shx/.prj), GeoJSON, GeoPackage, KML or KMZ (e.g. drawn in "
    "Google Earth), in longitude/latitude or any CRS with a .prj. Put your own polygons in "
    "`masks/user`; `masks/countries` holds Natural Earth 1:50m country borders (public domain)."
)

SESSION_NOTE = (
    "A **session** stores the data path, load options, every setting, the clicked point, the active mask "
    "and drawn polygons in a small JSON file in the `sessions` folder. **Load session** re-opens the data "
    "and restores everything. Every run also writes a log file to the `logs` folder."
)

EXPORT_NOTE = (
    "**What each format contains**  \n"
    "• **GeoTIFF**: the field now shown on the map (raw values, float32, EPSG:4326, no-data = NaN; "
    "settings stored as tags). Opens in QGIS/ArcGIS.  \n"
    "• **KMZ**: the same field as a coloured picture for Google Earth, with the same colour map and "
    "limits, plus a legend.  \n"
    "• **GeoTIFF cube**: all bins of the analysis period, one band per bin (band names = bin labels).  \n"
    "• **NetCDF cube**: the same bins as NetCDF (values, not anomalies).  \n"
    "• **CSV**: the time series in the bottom panel (bin label, bin start, value or anomaly, trend line "
    "and running mean if shown).  \n"
    "• **PNG**: a figure of that time series.  \n"
    "• **Report**: input metadata, conversions, all settings and method notes.  \n"
    "Maps and files made with ERA5 data must carry the Copernicus acknowledgement (in every export)."
)

HELP_TEXT = r"""
### How to use ERA5-EVE

**ERA5-EVE** (Explorer · Visualization · Exporter) reads ERA5 and ERA5-Land files from the Copernicus
Climate Data Store for any region of the world, computes climatologies, anomalies and trends, and
exports maps (GeoTIFF, Google Earth KMZ), data cubes and time series. Author: Rodrigo Fernández, Universidad de
Chile (credits, licence and how to cite: further down, before the references).

**Typical workflow:** 1) Inspect the file → choose variables / area / years → Load →
2) choose the active variable, bin size and periods → 3) choose what the map shows → 4) adjust the map and its
colours → click the map to see the series of a cell, or use a region / mask → export.

---
#### 1 · Data (left)
* **Data**: full path of a GRIB (.grib, .grib2), NetCDF (.nc) or .zip file from the CDS, or of a folder
  holding many of them (e.g. one file per year). Quotes are removed automatically.
* **Inspect**: lists every variable found, recognised with the built-in catalogue (GRIB paramId or
  NetCDF name), with its native time step (hourly, daily, monthly…), period, grid and memory size.
  Warnings (e.g. a guessed accumulation convention) appear in the Metadata tab.
* **Variables to load**: the variables to read into memory. You then pick **one** of them as the active
  variable in *2 · Time domain calculations → Variable*; the map and the plots show that one.
* **Area, years, mask**: only this part is read into memory.
* **Sampling**: reads one of every n rows and columns. **1 = every cell (full resolution)**; 2 = every second
  row and column (about 1/4 of the cells and memory). Skipped cells are not averaged, and exports do not
  contain them. Use 2 or more for quick looks at large files and 1 for final results.
* **Accumulation convention**: precipitation, evaporation, runoff and radiation are stored as
  accumulations whose meaning depends on the product (see Help → Units). The detected convention is
  shown in Metadata; change it here only if you know the file is different.
* **Load**: reads and converts the data. Temperature K → °C; water amounts m → mm per native step
  (monthly means: × 1000 × days in month = mm per month); accumulated energy J m⁻² → W m⁻²;
  pressure Pa → hPa; fractions 0–1 → %. Wind speed is derived when both wind components are loaded.

#### 2 · Time domain calculations (left)
* **Variable**: the **active variable** (name, short code, units after conversion), shown by the map, the
  plots and the exports. The list holds the variables that were loaded.
* **Temporal resolution (bin size)**: *Native* (each file step), *Daily*, *Monthly*, *Seasonal*
  (DJF, MAM, JJA, SON), *Calendar year*, *Hydrological year* (start month selectable: April by default
  in the Southern Hemisphere, October in the Northern), *5-year* and *Decadal* blocks. Only bins
  longer than the native step are offered. Each bin carries the date of its **first day**.
* **Aggregation within each bin**: *sum* (only for amounts such as precipitation: mm per bin), *mean*,
  *min*, *max*, *std*. With monthly input, "max of t2m" is the warmest **monthly mean**, not the
  absolute maximum temperature; use daily or hourly data (or the daily maximum statistic) for that.
* **Minimum bin coverage**: fraction of the bin's native steps that must be present (1.0 = complete
  bins only).
* **Analysis period / Baseline**: see the note under the sliders. The baseline is clamped to the data;
  a warning appears if it is shorter than 30 years.
* **Apply the active mask**: blanks cells outside the mask in maps, statistics and exports.

#### 3 · Map product (left)
Chooses what the map under the title **Map product** (centre) shows.
* **Selected time step** / **Anomaly of selected step** (vs the baseline mean of the same month, day
  or season; in % for amounts if ticked).
* **Mean / Std. deviation / Minimum / Maximum over period**: across all bins of the analysis period.
* **Trend slope (per decade)**: straight line fitted to the bin values of each pixel, × 10 years.
  **The points are the bins.** Sub-annual series are deseasonalised first.
* **Trend p-value**: *OLS* t-test or *Theil–Sen + Mann–Kendall* (robust; up to 400 bins).
  **Hide non-significant cells** blanks pixels with p ≥ α. p-values assume independent bins.

#### 4 · Map display settings (left)
**Map and basemap settings**
* **Map projection**: *Web Mercator* (with basemap tiles; not beyond ±85° latitude), *Plate Carrée*
  (global maps), *South / North Polar Stereographic* (Antarctica, Arctic). Basemap tiles need internet;
  country borders are drawn from a local file and always work.

**Data display settings**
* **Map opacity** and **Colour map** (*auto* picks one suited to the variable and product).
* **Colour scaling**: colours run evenly between a lower and an upper limit; this chooses the limits.
  Cells beyond a limit take the end colour. Only the colours change, never the data. As in QGIS and ArcGIS:
    * *Percentile cut (2–98 %)* (default): leaves out the lowest and highest 2 % of the cells.
    * *Mean ± n standard deviations*: spreads the colours over the common values. Use it when a **few cells
      with very high or low values** leave the rest of the map in one colour (typical of precipitation).
      n = 2 is a good start; n = 1 shows more detail in the common values, but more cells take the end
      colours. Limits never go beyond the values in the map (no colours for negative rain).
    * *Minimum – maximum*: the whole range; one extreme cell can hide all other differences.
    * *Manual limits*: type *min* and *max*. Best for **comparing maps**, which need the same limits.
* Anomalies and trends always use limits symmetric around zero (neutral colour = no change); p-values
  use 0–0.2 except with manual limits.
* The line under *min* and *max* gives the limits in use, the mean and standard deviation (σ) of the map,
  and the percentage of cells outside the limits. Every loaded cell of the map counts equally (also those outside
  the current zoom).
* The Google Earth file (KMZ) uses the same colours; the GeoTIFF keeps the values.
* Very large fields are displayed with fewer cells; exports keep every loaded cell.

---
#### Map product (centre)
Hover shows the value of a pixel. **Click** a pixel: its series appears below (the nearest cell with
data within 3 cells is used; ✕ marks the click). **Polygon draw tool** (toolbar to the right of the map): double-click to start
a polygon, click to add corners, double-click to finish; drag to move; select + Backspace to delete.
Then use the **Mask** tab to apply or save it.

#### Bottom tabs
* **Time series**: the clicked cell, or the area-weighted (cos latitude) mean of the whole domain, the
  active mask, a custom box or a preset (Series tab). Optional trend line, anomalies, running mean.
* **Anomalous steps**: bins with |z| ≥ threshold, z = (value − baseline mean) / baseline standard
  deviation of the same month / day / season.
* **ENSO (ONI)**: correlation of the series anomalies with NOAA's Oceanic Niño Index, ONI leading by
  0…max lag (months for daily/hourly/monthly series). p-values are nominal.

#### Right panel tabs
**Help** (this page) · **Series** · **Mask** (load a shapefile/KML/GeoJSON, pick polygons by name, or
draw; save drawn polygons to `masks/user`) · **Metadata** (what was read and how it was converted) ·
**Export** · **Session** (save / load all settings) · **Log** (also saved in `logs/`).

#### Units and time stamps
Values are stamped with the **start** of the period they describe. ERA5 hourly accumulations cover the
hour *ending* at the file time stamp and ERA5-Land hourly accumulations run from 00 UTC; ERA5-EVE
converts both to amounts per interval and re-stamps them, so daily sums are correct. ERA5-Land daily
statistics contain no accumulated variables (download hourly data at 00 UTC for daily totals).
ERA5 evaporation is negative when water evaporates (ECMWF sign convention).

#### Screen size
The map uses the free width and 58 % of the window height; on narrow windows the right panel moves
**below** the map. The ☰ button hides the left sidebar. Browser zoom (Ctrl + / Ctrl −) also works.
"""

# ---------------------------------------------------------------------------
# References (APA 7). One list for the Help tab, README, guide and
# references/REFERENCES_APA7.md. *...* marks italics.
# Checked December 2026 (Crossref / DataCite metadata, publisher, CDS, Esri and QGIS pages).
# ---------------------------------------------------------------------------
REFERENCES = [
    "Copernicus Climate Change Service. (2018). *ERA5 hourly data on single levels from 1940 to present* "
    "[Data set]. Copernicus Climate Change Service (C3S) Climate Data Store (CDS). "
    "https://doi.org/10.24381/cds.adbb2d47",
    "Copernicus Climate Change Service. (2019a). *ERA5 monthly averaged data on single levels from 1940 to "
    "present* [Data set]. Copernicus Climate Change Service (C3S) Climate Data Store (CDS). "
    "https://doi.org/10.24381/cds.f17050d7",
    "Copernicus Climate Change Service. (2019b). *ERA5-Land hourly data from 1950 to present* [Data set]. "
    "Copernicus Climate Change Service (C3S) Climate Data Store (CDS). https://doi.org/10.24381/cds.e2161bac",
    "Copernicus Climate Change Service. (2019c). *ERA5-Land monthly averaged data from 1950 to present* "
    "[Data set]. Copernicus Climate Change Service (C3S) Climate Data Store (CDS). "
    "https://doi.org/10.24381/cds.68d2bb30",
    "Copernicus Climate Change Service. (2024a). *ERA5 post-processed daily statistics on single levels from "
    "1940 to present* [Data set]. ECMWF. https://doi.org/10.24381/cds.4991cf48",
    "Copernicus Climate Change Service. (2024b). *ERA5-Land post-processed daily statistics from 1950 to "
    "present* [Data set]. ECMWF. https://doi.org/10.24381/cds.e9c9c792",
    "ECMWF. (n.d.-a). *Conversion table for accumulated variables (total precipitation/fluxes)*. "
    "ECMWF Confluence. https://confluence.ecmwf.int/spaces/CKB/pages/197702790",
    "ECMWF. (n.d.-b). *How to install and use CDS API on Windows*. ECMWF Confluence. "
    "https://confluence.ecmwf.int/x/UD5DBw",
    "ECMWF. (n.d.-c). *GRIB to netCDF conversion on new CDS and ADS systems*. ECMWF Confluence. "
    "https://confluence.ecmwf.int/spaces/CKB/pages/450760890",
    "ECMWF. (n.d.-d). *ERA5 family post-processed daily statistics documentation*. ECMWF Confluence. "
    "https://confluence.ecmwf.int/display/CKB/ERA5+family+post-processed+daily+statistics+documentation",
    "Esri. (n.d.). *Stretch function*. ArcMap documentation. "
    "https://desktop.arcgis.com/en/arcmap/latest/manage-data/raster-and-images/stretch-function.htm",
    "Hamed, K. H., & Rao, A. R. (1998). A modified Mann-Kendall trend test for autocorrelated data. "
    "*Journal of Hydrology, 204*(1–4), 182–196. https://doi.org/10.1016/S0022-1694(97)00125-X",
    "Hersbach, H., Bell, B., Berrisford, P., Hirahara, S., Horányi, A., Muñoz-Sabater, J., Nicolas, J., "
    "Peubey, C., Radu, R., Schepers, D., Simmons, A., Soci, C., Abdalla, S., Abellan, X., Balsamo, G., "
    "Bechtold, P., Biavati, G., Bidlot, J., Bonavita, M., … Thépaut, J.-N. (2020). The ERA5 global "
    "reanalysis. *Quarterly Journal of the Royal Meteorological Society, 146*(730), 1999–2049. "
    "https://doi.org/10.1002/qj.3803",
    "Huang, B., Thorne, P. W., Banzon, V. F., Boyer, T., Chepurin, G., Lawrimore, J. H., Menne, M. J., "
    "Smith, T. M., Vose, R. S., & Zhang, H.-M. (2017). Extended Reconstructed Sea Surface Temperature, "
    "Version 5 (ERSSTv5): Upgrades, validations, and intercomparisons. *Journal of Climate, 30*(20), "
    "8179–8205. https://doi.org/10.1175/JCLI-D-16-0836.1",
    "Kendall, M. G. (1975). *Rank correlation methods* (4th ed.). Charles Griffin.",
    "Mann, H. B. (1945). Nonparametric tests against trend. *Econometrica, 13*(3), 245–259. "
    "https://doi.org/10.2307/1907187",
    "Muñoz-Sabater, J., Dutra, E., Agustí-Panareda, A., Albergel, C., Arduini, G., Balsamo, G., "
    "Boussetta, S., Choulga, M., Harrigan, S., Hersbach, H., Martens, B., Miralles, D. G., Piles, M., "
    "Rodríguez-Fernández, N. J., Zsoter, E., Buontempo, C., & Thépaut, J.-N. (2021). ERA5-Land: A "
    "state-of-the-art global reanalysis dataset for land applications. *Earth System Science Data, "
    "13*(9), 4349–4383. https://doi.org/10.5194/essd-13-4349-2021",
    "Natural Earth. (n.d.). *Admin 0 – Countries, 1:50m* (Version 5.x) [Data set]. Public domain. "
    "https://www.naturalearthdata.com/",
    "QGIS Project. (n.d.). *Raster properties dialog*. QGIS 3.44 user guide. "
    "https://docs.qgis.org/3.44/en/docs/user_manual/working_with_raster/raster_properties.html",
    "Sen, P. K. (1968). Estimates of the regression coefficient based on Kendall's tau. *Journal of "
    "the American Statistical Association, 63*(324), 1379–1389. https://doi.org/10.2307/2285891",
    "Theil, H. (1950). A rank-invariant method of linear and polynomial regression analysis, I. "
    "*Proceedings of the Koninklijke Nederlandse Akademie van Wetenschappen, 53*, 386–392.",
    "Wilks, D. S. (2019). *Statistical methods in the atmospheric sciences* (4th ed.). Elsevier.",
    "World Meteorological Organization. (2017). *WMO guidelines on the calculation of climate normals* "
    "(WMO-No. 1203). https://www.ncei.noaa.gov/pub/data/normals/WMO/"
    "Guidelines%20for%20the%20Calculation%20of%20Climate%20Normals.WMO%20No1203_en.pdf",
    "Yue, S., Pilon, P., Phinney, B., & Cavadias, G. (2002). The influence of autocorrelation on the "
    "ability to detect trend in hydrological series. *Hydrological Processes, 16*(9), 1807–1829. "
    "https://doi.org/10.1002/hyp.1095",
]

REFERENCES_USE = (
    "Where each source is used: ERA5 and ERA5-Land (data, products and their limits: Hersbach et al., 2020; "
    "Muñoz-Sabater et al., 2021; the six Copernicus Climate Change Service data sets, cite the one you "
    "downloaded); accumulation units and conventions (ECMWF, n.d.-a, n.d.-d); NetCDF format of the CDS "
    "(ECMWF, n.d.-c); CDS API on Windows (ECMWF, n.d.-b); trend test and slope (Mann, 1945; Kendall, 1975; "
    "Theil, 1950; Sen, 1968); autocorrelation, planned correction (Hamed & Rao, 1998; Yue et al., 2002); "
    "ONI is computed by NOAA CPC from ERSSTv5 (Huang et al., 2017); baselines and normals (WMO, 2017); "
    "colour scaling (Esri, n.d.; QGIS Project, n.d.); statistics in general, OLS t-test, standardised anomalies (Wilks, 2019); country borders (Natural Earth)."
)

ACKNOWLEDGEMENT = ("Contains modified Copernicus Climate Change Service information [year]. Neither the European "
                   "Commission nor ECMWF is responsible for any use that may be made of the Copernicus information "
                   "or data it contains.")


def references_markdown():
    """References as a Markdown bullet list (Help tab, docs)."""
    import re
    out = []
    for r in REFERENCES:
        r = re.sub(r"(https?://\S+)", r"<\1>", r)
        out.append("* " + r)
    return "\n".join(out)


HELP_TEXT += (
    "\n---\n#### Credits and how to cite\n" + CREDITS + "\n\n" + CITE_TEXT + "\n\n" + SOFTWARE_CREDITS + "\n"
    "\n---\n#### References (APA 7)\n" + REFERENCES_USE + "\n\n" + references_markdown() + "\n"
    "\n**Data licence:** ERA5 data are provided under the Licence to use Copernicus Products; publications "
    "and maps must acknowledge the source, e.g.: *" + ACKNOWLEDGEMENT + "*\n"
)
