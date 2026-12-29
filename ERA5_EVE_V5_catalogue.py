"""
ERA5_EVE_V5_catalogue.py  (ERA5-EVE, version 5)
==============================================
Catalogue of ERA5 / ERA5-Land variables and CDS datasets known to ERA5-EVE,
and the rules used to recognise a variable in a GRIB or NetCDF file.

How a variable is recognised (first match wins)
-----------------------------------------------
1. GRIB paramId (GRIB files, and CDS NetCDF files, which keep the
   attribute GRIB_paramId since the new CDS converter of 2024).
2. NetCDF / cfgrib variable name (cfVarName, e.g. "t2m", "tp").
3. GRIB shortName (e.g. "2t") or an older alias (e.g. "mtpr").
4. Not in the catalogue: the file's own name and units are used and the
   "kind" is guessed from the units (see kind_from_units).

Sources (checked 2026-12-11)
----------------------------
* paramId, GRIB shortName, cfVarName, name and raw units: read from the
  ecCodes 2.50.0 parameter tables (ECMWF). Run tools/verify_catalogue.py
  to repeat the check with the ecCodes installed on your computer.
* CDS names and which dataset offers each variable: the "variable" lists of
  the CDS retrieve API (cds.climate.copernicus.eu/api/retrieve/v1/processes/
  <dataset>) for the nine datasets in DATASETS.
* Accumulation conventions: ECMWF, "Conversion table for accumulated
  variables (total precipitation/fluxes)", and "ERA5 family post-processed
  daily statistics documentation" (ECMWF Confluence).

Kinds (what the variable is, and how it is converted for display)
-----------------------------------------------------------------
  temp      temperature                          K      -> degC  (-273.15)
  water     accumulated water (precip, evap...)  m      -> mm per time step (*)
  energy    accumulated energy (radiation, heat) J m-2  -> W m-2 mean over the step (*)
  wrate     mean water-flux rate                 kg m-2 s-1 -> mm/day (x 86400)
  flux      mean energy flux                     W m-2  (unchanged)
  pressure  pressure                             Pa     -> hPa
  geopot    geopotential                         m2 s-2 -> geopotential height m (/ 9.80665)
  frac      fraction 0-1                         -> %  (x 100)
  we        water equivalent store (snow, skin reservoir) m -> mm
  category  coded classes (e.g. precipitation type): averaging is not meaningful
  state     anything else (wind, humidity, soil moisture, LAI ...): unchanged
(*) depends on the product: see ERA5_EVE_V5_io.CONVENTIONS.
"""
from __future__ import annotations

from dataclasses import dataclass

VERSION = "5.1.1"

# ----------------------------------------------------------------------
# CDS datasets (ERA5 family). code -> (CDS dataset id, description,
#                                      native step, formats offered)
# Formats: CDS retrieve API, checked 2026-12-11. The post-processed daily
# statistics have no format option: they are delivered as NetCDF in a zip.
# ----------------------------------------------------------------------
DATASETS = {
    "E5H":  ("reanalysis-era5-single-levels", "ERA5 hourly, single levels (0.25°, 1940-)", "hourly", "GRIB, NetCDF"),
    "E5M":  ("reanalysis-era5-single-levels-monthly-means", "ERA5 monthly means, single levels", "monthly", "GRIB, NetCDF"),
    "E5D":  ("derived-era5-single-levels-daily-statistics", "ERA5 daily statistics, single levels", "daily", "NetCDF (zip) only"),
    "E5LH": ("reanalysis-era5-land", "ERA5-Land hourly (0.1°, land only, 1950-)", "hourly", "GRIB, NetCDF"),
    "E5LM": ("reanalysis-era5-land-monthly-means", "ERA5-Land monthly means", "monthly", "GRIB, NetCDF"),
    "E5LD": ("derived-era5-land-daily-statistics", "ERA5-Land daily statistics (no accumulated variables)", "daily", "NetCDF (zip) only"),
    "PLH":  ("reanalysis-era5-pressure-levels", "ERA5 hourly, 37 pressure levels", "hourly", "GRIB, NetCDF"),
    "PLM":  ("reanalysis-era5-pressure-levels-monthly-means", "ERA5 monthly means, pressure levels", "monthly", "GRIB, NetCDF"),
    "PLD":  ("derived-era5-pressure-levels-daily-statistics", "ERA5 daily statistics, pressure levels", "daily", "NetCDF (zip) only"),
}

# Statistics of the post-processed daily datasets (CDS API, checked 2026-12-11).
# ERA5 single/pressure levels: daily_mean, daily_maximum, daily_minimum, daily_sum
# (daily_sum only for accumulated variables). ERA5-Land: mean, maximum, minimum.
DAILY_STATISTICS = ("daily_mean", "daily_maximum", "daily_minimum", "daily_sum")


@dataclass(frozen=True)
class VarInfo:
    key: str          # NetCDF / cfgrib variable name (ecCodes cfVarName)
    grib: str         # GRIB shortName
    param_id: int     # GRIB paramId (ECMWF parameter database)
    cds: str          # CDS API variable name (ERA5; ERA5-Land name in cds_land if different)
    name: str         # long name
    units: str        # units in the file (raw)
    kind: str         # see module docstring
    datasets: str     # space-separated dataset codes (DATASETS)
    cds_land: str = ""      # CDS name in ERA5-Land when it differs
    nonneg: bool = False    # negative values are packing noise -> set to 0
    prev_step: bool = False  # value refers to the period ENDING at the time stamp
    aliases: tuple = ()     # older names seen in files
    note: str = ""


# Dataset groups used below
_S = "E5H E5M E5D"            # ERA5 single levels, hourly + monthly + daily stats
_SL = _S + " E5LH E5LM E5LD"   # ... and all three ERA5-Land datasets
_SLa = _S + " E5LH E5LM"      # ... and ERA5-Land hourly + monthly (accumulated: not in daily stats)
_P = "PLH PLM PLD"            # ERA5 pressure levels

V = VarInfo
CATALOGUE: list[VarInfo] = [
    # --- temperature -------------------------------------------------
    V("t2m", "2t", 167, "2m_temperature", "2 m temperature", "K", "temp", _SL),
    V("d2m", "2d", 168, "2m_dewpoint_temperature", "2 m dewpoint temperature", "K", "temp", _SL),
    V("mx2t", "mx2t", 201, "maximum_2m_temperature_since_previous_post_processing",
      "Maximum 2 m temperature (previous hour)", "K", "temp", "E5H E5D", prev_step=True,
      note="Not in the monthly-means dataset."),
    V("mn2t", "mn2t", 202, "minimum_2m_temperature_since_previous_post_processing",
      "Minimum 2 m temperature (previous hour)", "K", "temp", "E5H E5D", prev_step=True,
      note="Not in the monthly-means dataset."),
    V("skt", "skt", 235, "skin_temperature", "Skin temperature", "K", "temp", _SL),
    V("sst", "sst", 34, "sea_surface_temperature", "Sea surface temperature", "K", "temp", _S),
    V("stl1", "stl1", 139, "soil_temperature_level_1", "Soil temperature, layer 1 (0-7 cm)", "K", "temp", _SL),
    V("stl2", "stl2", 170, "soil_temperature_level_2", "Soil temperature, layer 2 (7-28 cm)", "K", "temp", _SL),
    V("stl3", "stl3", 183, "soil_temperature_level_3", "Soil temperature, layer 3 (28-100 cm)", "K", "temp", _SL),
    V("stl4", "stl4", 236, "soil_temperature_level_4", "Soil temperature, layer 4 (100-289 cm)", "K", "temp", _SL),
    V("tsn", "tsn", 238, "temperature_of_snow_layer", "Temperature of snow layer", "K", "temp", _SL),
    V("lblt", "lblt", 228010, "lake_bottom_temperature", "Lake bottom temperature", "K", "temp", _SL),
    # --- accumulated water -------------------------------------------
    V("tp", "tp", 228, "total_precipitation", "Total precipitation", "m", "water", _SLa, nonneg=True,
      note="Accumulated. ERA5-Land daily statistics do not include it."),
    V("lsp", "lsp", 142, "large_scale_precipitation", "Large-scale precipitation", "m", "water", _S, nonneg=True),
    V("cp", "cp", 143, "convective_precipitation", "Convective precipitation", "m", "water", _S, nonneg=True),
    V("sf", "sf", 144, "snowfall", "Snowfall", "m of water equivalent", "water", _SLa, nonneg=True),
    V("csf", "csf", 239, "convective_snowfall", "Convective snowfall", "m of water equivalent", "water", "E5H E5M", nonneg=True),
    V("lsf", "lsf", 240, "large_scale_snowfall", "Large-scale snowfall", "m of water equivalent", "water", "E5H E5M", nonneg=True),
    V("e", "e", 182, "evaporation", "Evaporation (negative = evaporation)", "m of water equivalent", "water", _SLa,
      cds_land="total_evaporation", note="ECMWF sign convention: downward fluxes positive, so evaporation is negative."),
    V("pev", "pev", 228251, "potential_evaporation", "Potential evaporation (negative = evaporation)", "m", "water", _SLa),
    V("ro", "ro", 205, "runoff", "Runoff (surface + sub-surface)", "m", "water", _SLa, nonneg=True),
    V("sro", "sro", 8, "surface_runoff", "Surface runoff", "m", "water", _SLa, nonneg=True),
    V("ssro", "ssro", 9, "sub_surface_runoff", "Sub-surface runoff", "m", "water", _SLa, nonneg=True),
    V("smlt", "smlt", 45, "snowmelt", "Snowmelt", "m of water equivalent", "water", _SLa, nonneg=True),
    V("es", "es", 44, "snow_evaporation", "Snow evaporation (negative = sublimation)", "m of water equivalent", "water",
      "E5H E5M E5LH E5LM"),
    V("evabs", "evabs", 228101, "evaporation_from_bare_soil", "Evaporation from bare soil", "m of water equivalent",
      "water", "E5LH E5LM"),
    V("evaow", "evaow", 228102, "evaporation_from_open_water_surfaces_excluding_oceans",
      "Evaporation from open water (excl. oceans)", "m of water equivalent", "water", "E5LH E5LM"),
    V("evatc", "evatc", 228100, "evaporation_from_the_top_of_canopy", "Evaporation from the top of canopy",
      "m of water equivalent", "water", "E5LH E5LM"),
    V("evavt", "evavt", 228103, "evaporation_from_vegetation_transpiration", "Transpiration from vegetation",
      "m of water equivalent", "water", "E5LH E5LM"),
    # --- mean rates (ERA5 'mean_*' variables) --------------------------
    V("avg_tprate", "avg_tprate", 235055, "mean_total_precipitation_rate", "Mean total precipitation rate",
      "kg m**-2 s**-1", "wrate", _S, aliases=("mtpr",)),
    V("avg_ie", "avg_ie", 235043, "mean_evaporation_rate", "Mean evaporation rate (negative = evaporation)",
      "kg m**-2 s**-1", "wrate", "E5H E5M", aliases=("mer",)),
    V("avg_rorwe", "avg_rorwe", 235048, "mean_runoff_rate", "Mean runoff rate", "kg m**-2 s**-1", "wrate",
      "E5H E5M", aliases=("mror",)),
    V("avg_sdswrf", "avg_sdswrf", 235035, "mean_surface_downward_short_wave_radiation_flux",
      "Mean surface downward short-wave radiation flux", "W m**-2", "flux", "E5H E5M", aliases=("msdwswrf",)),
    V("avg_slhtf", "avg_slhtf", 235034, "mean_surface_latent_heat_flux", "Mean surface latent heat flux",
      "W m**-2", "flux", "E5H E5M", aliases=("mslhf",)),
    V("avg_ishf", "avg_ishf", 235033, "mean_surface_sensible_heat_flux", "Mean surface sensible heat flux",
      "W m**-2", "flux", "E5H E5M", aliases=("msshf",)),
    # --- accumulated energy -------------------------------------------
    V("ssrd", "ssrd", 169, "surface_solar_radiation_downwards", "Surface solar radiation downwards", "J m**-2", "energy", _SLa),
    V("strd", "strd", 175, "surface_thermal_radiation_downwards", "Surface thermal radiation downwards", "J m**-2", "energy", _SLa),
    V("ssr", "ssr", 176, "surface_net_solar_radiation", "Surface net solar radiation", "J m**-2", "energy", _SLa),
    V("str", "str", 177, "surface_net_thermal_radiation", "Surface net thermal radiation", "J m**-2", "energy", _SLa),
    V("sshf", "sshf", 146, "surface_sensible_heat_flux", "Surface sensible heat flux (downward positive)", "J m**-2", "energy", _SLa),
    V("slhf", "slhf", 147, "surface_latent_heat_flux", "Surface latent heat flux (downward positive)", "J m**-2", "energy", _SLa),
    V("tisr", "tisr", 212, "toa_incident_solar_radiation", "TOA incident solar radiation", "J m**-2", "energy", _S),
    V("tsr", "tsr", 178, "top_net_solar_radiation", "Top net solar radiation", "J m**-2", "energy", _S),
    V("ttr", "ttr", 179, "top_net_thermal_radiation", "Top net thermal radiation (OLR, negative)", "J m**-2", "energy", _S),
    # --- pressure, wind -------------------------------------------------
    V("msl", "msl", 151, "mean_sea_level_pressure", "Mean sea level pressure", "Pa", "pressure", _S),
    V("sp", "sp", 134, "surface_pressure", "Surface pressure", "Pa", "pressure", _SL),
    V("u10", "10u", 165, "10m_u_component_of_wind", "10 m U wind component (eastward)", "m s**-1", "state", _SL),
    V("v10", "10v", 166, "10m_v_component_of_wind", "10 m V wind component (northward)", "m s**-1", "state", _SL),
    V("u100", "100u", 228246, "100m_u_component_of_wind", "100 m U wind component", "m s**-1", "state", _S),
    V("v100", "100v", 228247, "100m_v_component_of_wind", "100 m V wind component", "m s**-1", "state", _S),
    V("si10", "10si", 207, "10m_wind_speed", "10 m wind speed", "m s**-1", "state", "E5M",
      note="Monthly means only (mean of the hourly speeds)."),
    V("i10fg", "i10fg", 228029, "instantaneous_10m_wind_gust", "Instantaneous 10 m wind gust", "m s**-1", "state", _S),
    V("fg10", "10fg", 49, "10m_wind_gust_since_previous_post_processing", "Maximum 10 m wind gust (previous hour)",
      "m s**-1", "state", "E5H E5D", prev_step=True),
    # --- clouds, moisture, convection -----------------------------------
    V("tcc", "tcc", 164, "total_cloud_cover", "Total cloud cover", "(0 - 1)", "frac", _S),
    V("lcc", "lcc", 186, "low_cloud_cover", "Low cloud cover", "(0 - 1)", "frac", _S),
    V("mcc", "mcc", 187, "medium_cloud_cover", "Medium cloud cover", "(0 - 1)", "frac", _S),
    V("hcc", "hcc", 188, "high_cloud_cover", "High cloud cover", "(0 - 1)", "frac", _S),
    V("tcwv", "tcwv", 137, "total_column_water_vapour", "Total column water vapour", "kg m**-2", "state", _S),
    V("tcw", "tcw", 136, "total_column_water", "Total column water", "kg m**-2", "state", _S),
    V("tclw", "tclw", 78, "total_column_cloud_liquid_water", "Total column cloud liquid water", "kg m**-2", "state", _S),
    V("tciw", "tciw", 79, "total_column_cloud_ice_water", "Total column cloud ice water", "kg m**-2", "state", _S),
    V("cape", "cape", 59, "convective_available_potential_energy", "CAPE", "J kg**-1", "state", _S),
    V("cin", "cin", 228001, "convective_inhibition", "Convective inhibition", "J kg**-1", "state", _S),
    V("blh", "blh", 159, "boundary_layer_height", "Boundary layer height", "m", "state", _S),
    V("ptype", "ptype", 260015, "precipitation_type", "Precipitation type (code)", "(Code table 4.201)", "category",
      _S, note="Classes, not amounts: means and trends are not meaningful."),
    # --- land surface, snow, sea ice ----------------------------------
    V("swvl1", "swvl1", 39, "volumetric_soil_water_layer_1", "Soil moisture, layer 1 (0-7 cm)", "m**3 m**-3", "state", _SL),
    V("swvl2", "swvl2", 40, "volumetric_soil_water_layer_2", "Soil moisture, layer 2 (7-28 cm)", "m**3 m**-3", "state", _SL),
    V("swvl3", "swvl3", 41, "volumetric_soil_water_layer_3", "Soil moisture, layer 3 (28-100 cm)", "m**3 m**-3", "state", _SL),
    V("swvl4", "swvl4", 42, "volumetric_soil_water_layer_4", "Soil moisture, layer 4 (100-289 cm)", "m**3 m**-3", "state", _SL),
    V("lai_hv", "lai_hv", 67, "leaf_area_index_high_vegetation", "Leaf area index, high vegetation", "m**2 m**-2", "state", _SL),
    V("lai_lv", "lai_lv", 66, "leaf_area_index_low_vegetation", "Leaf area index, low vegetation", "m**2 m**-2", "state", _SL),
    V("sd", "sd", 141, "snow_depth", "Snow depth (water equivalent)", "m of water equivalent", "we", _SL,
      cds_land="snow_depth_water_equivalent",
      note="ERA5 'snow_depth' is water equivalent; in ERA5-Land the CDS name is 'snow_depth_water_equivalent'."),
    V("sde", "sde", 3066, "snow_depth", "Snow depth (physical, ERA5-Land)", "m", "state", "E5LH E5LM E5LD",
      note="ERA5-Land only; the CDS calls it 'snow_depth'."),
    V("snowc", "snowc", 260038, "snow_cover", "Snow cover (ERA5-Land)", "%", "state", "E5LH E5LM E5LD"),
    V("rsn", "rsn", 33, "snow_density", "Snow density", "kg m**-3", "state", _SL),
    V("asn", "asn", 32, "snow_albedo", "Snow albedo", "(0 - 1)", "frac", _SL),
    V("fal", "fal", 243, "forecast_albedo", "Forecast albedo", "(0 - 1)", "frac", _SL),
    V("src", "src", 198, "skin_reservoir_content", "Skin reservoir content", "m of water equivalent", "we", _SL),
    V("siconc", "ci", 31, "sea_ice_cover", "Sea ice cover", "(0 - 1)", "frac", _S),
    V("lsm", "lsm", 172, "land_sea_mask", "Land-sea mask", "(0 - 1)", "frac", "E5H E5M E5D E5LH", note="Time-invariant."),
    # --- pressure levels (also geopotential at the surface) ------------
    V("z", "z", 129, "geopotential", "Geopotential", "m**2 s**-2", "geopot", _S + " E5LH E5LM " + _P,
      note="Single levels and ERA5-Land: surface geopotential (orography, time-invariant)."),
    V("t", "t", 130, "temperature", "Air temperature", "K", "temp", _P),
    V("u", "u", 131, "u_component_of_wind", "U wind component (eastward)", "m s**-1", "state", _P),
    V("v", "v", 132, "v_component_of_wind", "V wind component (northward)", "m s**-1", "state", _P),
    V("w", "w", 135, "vertical_velocity", "Vertical velocity (omega)", "Pa s**-1", "state", _P),
    V("q", "q", 133, "specific_humidity", "Specific humidity", "kg kg**-1", "state", _P),
    V("r", "r", 157, "relative_humidity", "Relative humidity", "%", "state", _P),
    V("vo", "vo", 138, "vorticity", "Relative vorticity", "s**-1", "state", _P),
    V("d", "d", 155, "divergence", "Divergence", "s**-1", "state", _P),
    V("pv", "pv", 60, "potential_vorticity", "Potential vorticity", "K m**2 kg**-1 s**-1", "state", _P),
    V("cc", "cc", 248, "fraction_of_cloud_cover", "Fraction of cloud cover", "(0 - 1)", "frac", _P),
    V("o3", "o3", 203, "ozone_mass_mixing_ratio", "Ozone mass mixing ratio", "kg kg**-1", "state", _P),
    V("clwc", "clwc", 246, "specific_cloud_liquid_water_content", "Specific cloud liquid water content", "kg kg**-1", "state", _P),
    V("ciwc", "ciwc", 247, "specific_cloud_ice_water_content", "Specific cloud ice water content", "kg kg**-1", "state", _P),
    V("crwc", "crwc", 75, "specific_rain_water_content", "Specific rain water content", "kg kg**-1", "state", _P),
    V("cswc", "cswc", 76, "specific_snow_water_content", "Specific snow water content", "kg kg**-1", "state", _P),
]
del V

# Derived variables ERA5-EVE can compute after loading (name -> (inputs, description))
DERIVED = {
    "ws10": (("u10", "v10"), "10 m wind speed = sqrt(u10² + v10²) [m s-1]"),
    "ws100": (("u100", "v100"), "100 m wind speed = sqrt(u100² + v100²) [m s-1]"),
}

# Display units after conversion, per kind (water: per native step, set by io)
DISPLAY_UNITS = {"temp": "°C", "energy": "W m-2", "wrate": "mm/day", "flux": "W m-2", "pressure": "hPa",
                 "geopot": "m (geopotential height)", "frac": "%", "we": "mm w.e."}

# Kinds for which a SUM over a bin is meaningful (amounts, not rates or states)
SUMMABLE = {"water"}

# Default colour maps per kind (matplotlib names) and for anomalies
CMAPS = {
    "temp": ("RdYlBu_r", "RdBu_r"), "water": ("YlGnBu", "BrBG"), "wrate": ("YlGnBu", "BrBG"),
    "energy": ("inferno", "RdBu_r"), "flux": ("inferno", "RdBu_r"), "pressure": ("viridis", "RdBu_r"),
    "geopot": ("viridis", "RdBu_r"), "frac": ("Blues", "RdBu_r"), "we": ("Blues", "BrBG"),
    "category": ("tab10", "tab10"), "state": ("viridis", "RdBu_r"),
}

# ----------------------------------------------------------------------
# Look-up
# ----------------------------------------------------------------------
_BY_ID = {v.param_id: v for v in CATALOGUE}
_BY_NAME: dict[str, VarInfo] = {}
for _v in CATALOGUE:
    for _n in (_v.key, _v.grib, *_v.aliases):
        _BY_NAME.setdefault(_n, _v)


def lookup(name: str | None = None, param_id: int | None = None) -> VarInfo | None:
    """Catalogue entry by GRIB paramId (preferred) or by variable name."""
    if param_id is not None:
        try:
            v = _BY_ID.get(int(param_id))
        except (TypeError, ValueError):
            v = None
        if v is not None:
            return v
    if name:
        return _BY_NAME.get(str(name))
    return None


def kind_from_units(units: str, step_type: str = "") -> str:
    """Guess the kind of a variable that is not in the catalogue."""
    u = (units or "").replace(" ", "").lower()
    accum = step_type in ("accum", "avgas", "avgad", "avgua")
    if u == "k":
        return "temp"
    if u in ("jm**-2", "jm-2"):
        return "energy"
    if u in ("wm**-2", "wm-2"):
        return "flux"
    if u in ("kgm**-2s**-1", "kgm-2s-1"):
        return "wrate"
    if u == "pa":
        return "pressure"
    if u in ("m**2s**-2", "m2s-2"):
        return "geopot"
    if u in ("(0-1)", "proportion"):
        return "frac"
    if accum and u in ("m", "mofwaterequivalent"):
        return "water"
    return "state"


def datasets_text(v: VarInfo) -> str:
    return ", ".join(DATASETS[c][0] for c in v.datasets.split())


def catalogue_markdown() -> str:
    """The catalogue as a Markdown table (docs/VARIABLE_CATALOGUE.md is made from it)."""
    rows = ["| NetCDF name | GRIB shortName | paramId | CDS name | Description | Raw units | Kind | Datasets |",
            "|---|---|---|---|---|---|---|---|"]
    for v in CATALOGUE:
        cds = v.cds + (f" (ERA5-Land: {v.cds_land})" if v.cds_land else "")
        rows.append(f"| {v.key} | {v.grib} | {v.param_id} | {cds} | {v.name} | {v.units} | {v.kind} | {v.datasets} |")
    ds = ["| Code | CDS dataset | Description | Native step | Formats |", "|---|---|---|---|---|"]
    for c, (i, d, s, f) in DATASETS.items():
        ds.append(f"| {c} | {i} | {d} | {s} | {f} |")
    return "\n".join(ds) + "\n\n" + "\n".join(rows) + "\n"
