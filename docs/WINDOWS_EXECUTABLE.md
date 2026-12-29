# Distributing ERA5-EVE for Windows

ERA5-EVE is a Python program that depends on compiled libraries. This note
compares the ways to distribute it to people who do not use Python, and
explains how to prepare a portable copy. Package versions refer to December
2026. The portable copy and the installer have not been tested yet.

## Libraries that must be included

| Need | Library (C level) | Python package |
|---|---|---|
| GRIB decoding | ecCodes | `eccodes`, `cfgrib` |
| NetCDF / HDF5 | netCDF-C, HDF5 | `netCDF4`, `h5netcdf` |
| GeoTIFF, shapefiles | GDAL, PROJ, GEOS | `rasterio`, `pyogrio`, `pyproj`, `shapely` |
| Map projections | PROJ, GEOS | `cartopy` |
| Browser interface | (JavaScript bundles) | `panel`, `bokeh`, `holoviews`, `geoviews` |

Each library also needs its data files (ecCodes GRIB definitions, PROJ
database, GDAL data, Bokeh/Panel JavaScript). Without them the program starts
but fails when it opens a file or draws a map.

## Options

| Route | What the user does | Approximate size | Comments |
|---|---|---|---|
| A. Miniforge + `environment.yml` + `Start_ERA5-EVE.bat` | Installs Miniforge, runs one command, then double-clicks the .bat | 1.5 GB | Standard installation (see `INSTALL.txt`) |
| B. Portable folder made with `conda-pack` | Unzips one file and double-clicks `Start_ERA5-EVE.bat` | 0.5 GB zip, 1.5 GB unpacked | No installation or administrator rights |
| C. Installer made with conda `constructor` | Runs a `Setup.exe` | 0.5 GB | Needs a `construct.yaml` recipe |
| D. pixi or uv project | Installs pixi or uv, runs one command | 1.5 GB | For users familiar with these tools |
| E. PyInstaller `.exe` | Double-clicks the program | 0.6–1 GB | Needs custom hooks; must be rebuilt and tested after library updates |

PyInstaller is not recommended: its hook collection (`pyinstaller-hooks-contrib`
2026.11) has no hooks for holoviews, geoviews, cartopy, rasterio, pyogrio or
cfgrib. A version that runs entirely in the browser (Pyodide) is not possible at
present, because ecCodes is not available there.

## Preparing a portable copy (route B)

On a Windows computer with Miniforge, in the program folder:

```powershell
conda env create -f environment.yml
conda install -n base -c conda-forge conda-pack
conda pack -n era5eve -o era5eve_env.zip --format zip
```

1. Copy the program folder and unzip `era5eve_env.zip` into a sub-folder `env\`.
   Do not run `conda-unpack` at this stage: afterwards the environment can no
   longer be moved.
2. Compress the whole folder as `ERA5-EVE_portable.zip` and distribute it.
3. Users extract it to a short path without spaces or accents (for example
   `C:\ERA5`) and double-click `Start_ERA5-EVE.bat`. The first start runs
   `env\Scripts\conda-unpack.exe` once, which sets the paths for that location.
   If the folder is moved later, it must be extracted again.

New program versions only need the program files replaced, unless
`environment.yml` changes.

## Sources

* conda-pack documentation: https://conda.github.io/conda-pack/
* conda constructor: https://github.com/conda/constructor
* ecCodes Python bindings: https://github.com/ecmwf/eccodes-python
* PyInstaller hook collection: https://github.com/pyinstaller/pyinstaller-hooks-contrib
