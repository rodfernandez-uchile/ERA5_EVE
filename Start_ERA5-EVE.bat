@echo off
rem ERA5-EVE v5 launcher for Windows. Double-click it, or drag a GRIB/NetCDF/zip
rem file (or a folder) onto it. It finds the "era5eve" Python without needing
rem "conda activate". Edit ERA5EVE_PY below if your Python is elsewhere.
setlocal
cd /d "%~dp0"
set "ERA5EVE_PY="
for %%P in (
  "%~dp0env\python.exe"
  "%USERPROFILE%\miniforge3\envs\era5eve\python.exe"
  "%LOCALAPPDATA%\miniforge3\envs\era5eve\python.exe"
  "%USERPROFILE%\anaconda3\envs\era5eve\python.exe"
  "%USERPROFILE%\miniconda3\envs\era5eve\python.exe"
  "C:\ProgramData\miniforge3\envs\era5eve\python.exe"
) do if not defined ERA5EVE_PY if exist %%P set "ERA5EVE_PY=%%~P"
if not defined ERA5EVE_PY (
  echo Could not find the era5eve Python. Install it first: see INSTALL.txt
  pause
  exit /b 1
)
rem Portable copy (conda-pack): fix the paths once, on the first start.
if exist "%~dp0env\Scripts\conda-unpack.exe" if not exist "%~dp0env\.unpacked" (
  echo First start: preparing the portable environment, please wait...
  "%~dp0env\Scripts\conda-unpack.exe" && echo done> "%~dp0env\.unpacked"
)
echo Using %ERA5EVE_PY%
echo ERA5-EVE opens in your browser (the address is printed below). Keep this window open; close it to stop.
"%ERA5EVE_PY%" "%~dp0ERA5_EVE_V5.py" %1
pause
