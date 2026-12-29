START HERE: INSTALL.txt (installation) and USER_GUIDE_ERA5_EVE_V5.docx (illustrated guide).
This file is the plain-text copy of README.md (shown on GitHub).

ERA5-EVE — Explorer · Visualization · Exporter for ERA5 data
============================================================

Version 5.1.1 (29 December 2026). A browser-based tool, written in Python, to
open ERA5 and ERA5-Land files downloaded from the Copernicus Climate Data Store
(CDS), explore them on a map, compute climatologies, anomalies and trends for
any region of the world, and export the results as GeoTIFF, Google Earth KMZ,
NetCDF, CSV, PNG and a text report. It was written for teaching climate science
to early-career students: no programming is needed to use it, and the
calculation engine can also be used from scripts and notebooks.

  ERA5-EVE runs on your own computer. A small local web server starts in a
  terminal window and your browser shows the app at http://localhost:5006.


WHAT IT READS
-------------------------------------------------------------------------------

| Product (CDS) | Time step | Formats |
|---|---|---|
| ERA5 hourly / monthly averaged, single levels | hour, month (incl. monthly by hour of day) | GRIB, NetCDF (new 2024+ and legacy), zip |
| ERA5 pressure levels (hourly, monthly) | hour, month | GRIB, NetCDF |
| ERA5-Land hourly / monthly averaged | hour, month | GRIB, NetCDF, zip |
| ERA5 / ERA5-Land post-processed daily statistics | day (mean, max, min, sum) | NetCDF in zip |
| Folders with many files (e.g. one per year) | any | any of the above |

On Inspect, ERA5-EVE lists the variables in the file using a built-in
catalogue of 96 ERA5/ERA5-Land variables (GRIB short name and paramId, CDS
name, NetCDF name, units, kind, accumulation rules; see
docs/VARIABLE_CATALOGUE.md), detects the native
time step, the product (ERA5 or ERA5-Land, from the GRIB class or NetCDF
metadata), preliminary ERA5T months, ensemble members and pressure levels.

Unit conversion on load: K → °C; accumulated water m → mm per native step
(hourly ERA5 accumulations are hour-ending; ERA5-Land hourly accumulations run
from 00 UTC and are de-accumulated; monthly means are mean daily amounts and are
multiplied by the days in the month); accumulated energy J m⁻² → W m⁻²;
Pa → hPa; fractions → %. Wind speed is derived from the u/v components.
Conventions follow the ECMWF documentation (see references).


WHAT IT COMPUTES
-------------------------------------------------------------------------------

* Bins: native, daily, monthly, seasonal (DJF…), calendar year, hydrological
  year (start month chosen; April by default in the Southern Hemisphere,
  October in the Northern), 5-year, decadal. Sum / mean / min / max / std, with
  a minimum-coverage rule.
* Maps: selected step, anomaly vs a baseline (absolute or %), mean, std, min,
  max, trend per decade (OLS or Theil–Sen) and its p-value (t-test or
  Mann–Kendall), with optional hiding of non-significant cells.
* Series: clicked cell, area-weighted (cos latitude) mean of the domain, a
  polygon mask, a box or a preset region; anomalies, trend, running mean;
  anomalous steps (|z| table); lagged correlation with NOAA's ONI (ENSO).
* Masks: load a shapefile, GeoJSON, GeoPackage, KML or KMZ (pick polygons
  by name, e.g. a country from the included Natural Earth file), or draw a
  polygon on the map. A mask can crop the data at load time and limit maps,
  statistics, series and exports.
* Colour scaling as in QGIS and ArcGIS: percentile cut, mean ± n standard
  deviations, minimum–maximum or manual limits.
* Map projections: Web Mercator with basemap tiles, Plate Carrée (global), and
  south/north polar stereographic (Antarctica, Arctic).
* Sessions (save/load every setting) and a log file per run.


FOLDER LAYOUT
-------------------------------------------------------------------------------


ERA5_EVE_V5/
  ERA5_EVE_V5.py            the app (start this)
  ERA5_EVE_V5_core.py       calculations and exports (no GUI)
  ERA5_EVE_V5_io.py         file inspection and reading (GRIB, NetCDF, zip, folders)
  ERA5_EVE_V5_catalogue.py  ERA5 / ERA5-Land variable catalogue
  ERA5_EVE_V5_masks.py      shapefile / KML / GeoJSON masks
  ERA5_EVE_V5_help.py       in-app help texts and reference list
  Start_ERA5-EVE.bat        Windows launcher (double-click, or drop a file on it)
  environment.yml           conda environment "era5eve" (recommended)
  requirements.txt          pip alternative
  INSTALL.txt               step-by-step installation (Windows)
  README_ERA5_EVE_V5.txt    plain-text version of this file
  USER_GUIDE_ERA5_EVE_V5.docx  illustrated user guide
  CHANGELOG.txt  CITATION.cff  LICENSE  .gitignore
  docs/        variable catalogue, notes on Windows distribution, screenshots (img/)
  references/  reference list (APA 7, DOIs)
  masks/countries/  Natural Earth country borders (public domain)
  masks/user/  your own polygons (drawn polygons are saved here)
  sessions/    saved sessions (.json)
  logs/        one log file per run
  cache/       GRIB indexes and unzipped files (safe to delete)
  tests/       automated tests (pytest) and a synthetic sample generator
  tools/       verify_catalogue.py (checks the catalogue against ecCodes)



INSTALL AND RUN
-------------------------------------------------------------------------------

Short version (details in INSTALL.txt):

1. Install Miniforge (https://conda-forge.org/download/) (Windows x86_64).
2. In *Miniforge Prompt*, in this folder: conda env create -f environment.yml
3. Double-click Start_ERA5-EVE.bat (Windows), or run
   python ERA5_EVE_V5.py path\to\data.grib with the era5eve Python
   (or python -m panel serve ERA5_EVE_V5.py --show --args path\to\data.grib).

Command-line inspection without the GUI: python ERA5_EVE_V5_core.py <file or folder>;
--catalogue prints the variable catalogue.

Tests: python tests/make_samples.py then python -m pytest tests
(set ERA5_EVE_DATA=<your GRIB file  to include a real-data test).

How to prepare a ready-to-run copy that needs no installation is described in
docs/WINDOWS_EXECUTABLE.md.


TESTED WITH
-------------------------------------------------------------------------------

Python 3.13 on Linux (December 2026): xarray 2026.12.0, cfgrib 0.9.15.1,
ecCodes 2.50.0, netCDF4 1.7.5.1, h5netcdf 1.8.3, rioxarray 0.25.2, rasterio
1.5.2, geopandas 1.2.1, shapely 2.2.0, pyogrio 0.13.0, numpy 2.5.5, pandas
3.1.2, scipy 1.18.1, matplotlib 3.11.2, panel 1.11.2, holoviews 1.23.2,
geoviews 1.16.0, bokeh 3.10.2, cartopy 0.26.0. Data: ERA5-Land monthly means
1950–2026 (GRIB, Chile) and synthetic samples of every format above. Also run on
Windows with the era5eve conda environment.


KNOWN LIMITS
-------------------------------------------------------------------------------

* Trend p-values assume independent bins (no autocorrelation correction yet;
  Hamed & Rao, 1998, is planned). Theil–Sen is limited to 400 bins.
* With monthly input, "max" is the warmest monthly mean, not a daily extreme.
* The data must fit in memory (a limit and a size estimate are shown before
  loading; use area, years, sampling or a mask to reduce it).
* Basemap tiles need internet; country borders do not.


DATA LICENCE AND CITATION
-------------------------------------------------------------------------------

ERA5 data are distributed under the Copernicus licence. Products made with
ERA5-EVE should carry the acknowledgement: *"Contains modified Copernicus
Climate Change Service information [year]. Neither the European Commission nor
ECMWF is responsible for any use that may be made of the Copernicus information
or data it contains."* Cite the data set you downloaded and the papers
(shortened here; complete APA 7 entries with all authors in the reference list):

* Hersbach, H., Bell, B., Berrisford, P., et al. (2020). The ERA5 global
  reanalysis. *Quarterly Journal of the Royal Meteorological Society, 146*(730),
  1999–2049. https://doi.org/10.1002/qj.3803
* Muñoz-Sabater, J., Dutra, E., Agustí-Panareda, A., et al. (2021). ERA5-Land:
  A state-of-the-art global reanalysis dataset for land applications. *Earth
  System Science Data, 13*(9), 4349–4383. https://doi.org/10.5194/essd-13-4349-2021

Full list: references/REFERENCES_APA7.md.
To cite ERA5-EVE itself (details in CITATION.cff):

  Fernández, R. (2026). ERA5-EVE: Explorer, Visualization and Exporter for ERA5 and ERA5-Land data (Version 5.1.1) [Computer software]. Zenodo.
  https://doi.org/10.5281/zenodo.25768036

This DOI covers all versions and leads to the newest one. To point to version
5.1.1 exactly, use https://doi.org/10.5281/zenodo.25768037. Source code:
https://github.com/rodfernandez-uchile/ERA5_EVE


LICENCE OF THE CODE
-------------------------------------------------------------------------------

MIT License (see LICENSE), copyright (c) 2026 Rodrigo Fernández. The libraries
ERA5-EVE uses have their own permissive licences (BSD-3-Clause, Apache-2.0, MIT).
Country borders: Natural Earth, public domain.
