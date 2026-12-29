# ERA5-EVE variable catalogue

Generated from `ERA5_EVE_V5_catalogue.py` by `tools/verify_catalogue.py --markdown`.
paramId, GRIB shortName, NetCDF name and raw units were checked against the ecCodes parameter tables; CDS names and dataset membership against the CDS retrieve API (checked 2026-12-11). Dataset codes are explained in the first table.

| Code | CDS dataset | Description | Native step | Formats |
|---|---|---|---|---|
| E5H | reanalysis-era5-single-levels | ERA5 hourly, single levels (0.25°, 1940-) | hourly | GRIB, NetCDF |
| E5M | reanalysis-era5-single-levels-monthly-means | ERA5 monthly means, single levels | monthly | GRIB, NetCDF |
| E5D | derived-era5-single-levels-daily-statistics | ERA5 daily statistics, single levels | daily | NetCDF (zip) only |
| E5LH | reanalysis-era5-land | ERA5-Land hourly (0.1°, land only, 1950-) | hourly | GRIB, NetCDF |
| E5LM | reanalysis-era5-land-monthly-means | ERA5-Land monthly means | monthly | GRIB, NetCDF |
| E5LD | derived-era5-land-daily-statistics | ERA5-Land daily statistics (no accumulated variables) | daily | NetCDF (zip) only |
| PLH | reanalysis-era5-pressure-levels | ERA5 hourly, 37 pressure levels | hourly | GRIB, NetCDF |
| PLM | reanalysis-era5-pressure-levels-monthly-means | ERA5 monthly means, pressure levels | monthly | GRIB, NetCDF |
| PLD | derived-era5-pressure-levels-daily-statistics | ERA5 daily statistics, pressure levels | daily | NetCDF (zip) only |

| NetCDF name | GRIB shortName | paramId | CDS name | Description | Raw units | Kind | Datasets |
|---|---|---|---|---|---|---|---|
| t2m | 2t | 167 | 2m_temperature | 2 m temperature | K | temp | E5H E5M E5D E5LH E5LM E5LD |
| d2m | 2d | 168 | 2m_dewpoint_temperature | 2 m dewpoint temperature | K | temp | E5H E5M E5D E5LH E5LM E5LD |
| mx2t | mx2t | 201 | maximum_2m_temperature_since_previous_post_processing | Maximum 2 m temperature (previous hour) | K | temp | E5H E5D |
| mn2t | mn2t | 202 | minimum_2m_temperature_since_previous_post_processing | Minimum 2 m temperature (previous hour) | K | temp | E5H E5D |
| skt | skt | 235 | skin_temperature | Skin temperature | K | temp | E5H E5M E5D E5LH E5LM E5LD |
| sst | sst | 34 | sea_surface_temperature | Sea surface temperature | K | temp | E5H E5M E5D |
| stl1 | stl1 | 139 | soil_temperature_level_1 | Soil temperature, layer 1 (0-7 cm) | K | temp | E5H E5M E5D E5LH E5LM E5LD |
| stl2 | stl2 | 170 | soil_temperature_level_2 | Soil temperature, layer 2 (7-28 cm) | K | temp | E5H E5M E5D E5LH E5LM E5LD |
| stl3 | stl3 | 183 | soil_temperature_level_3 | Soil temperature, layer 3 (28-100 cm) | K | temp | E5H E5M E5D E5LH E5LM E5LD |
| stl4 | stl4 | 236 | soil_temperature_level_4 | Soil temperature, layer 4 (100-289 cm) | K | temp | E5H E5M E5D E5LH E5LM E5LD |
| tsn | tsn | 238 | temperature_of_snow_layer | Temperature of snow layer | K | temp | E5H E5M E5D E5LH E5LM E5LD |
| lblt | lblt | 228010 | lake_bottom_temperature | Lake bottom temperature | K | temp | E5H E5M E5D E5LH E5LM E5LD |
| tp | tp | 228 | total_precipitation | Total precipitation | m | water | E5H E5M E5D E5LH E5LM |
| lsp | lsp | 142 | large_scale_precipitation | Large-scale precipitation | m | water | E5H E5M E5D |
| cp | cp | 143 | convective_precipitation | Convective precipitation | m | water | E5H E5M E5D |
| sf | sf | 144 | snowfall | Snowfall | m of water equivalent | water | E5H E5M E5D E5LH E5LM |
| csf | csf | 239 | convective_snowfall | Convective snowfall | m of water equivalent | water | E5H E5M |
| lsf | lsf | 240 | large_scale_snowfall | Large-scale snowfall | m of water equivalent | water | E5H E5M |
| e | e | 182 | evaporation (ERA5-Land: total_evaporation) | Evaporation (negative = evaporation) | m of water equivalent | water | E5H E5M E5D E5LH E5LM |
| pev | pev | 228251 | potential_evaporation | Potential evaporation (negative = evaporation) | m | water | E5H E5M E5D E5LH E5LM |
| ro | ro | 205 | runoff | Runoff (surface + sub-surface) | m | water | E5H E5M E5D E5LH E5LM |
| sro | sro | 8 | surface_runoff | Surface runoff | m | water | E5H E5M E5D E5LH E5LM |
| ssro | ssro | 9 | sub_surface_runoff | Sub-surface runoff | m | water | E5H E5M E5D E5LH E5LM |
| smlt | smlt | 45 | snowmelt | Snowmelt | m of water equivalent | water | E5H E5M E5D E5LH E5LM |
| es | es | 44 | snow_evaporation | Snow evaporation (negative = sublimation) | m of water equivalent | water | E5H E5M E5LH E5LM |
| evabs | evabs | 228101 | evaporation_from_bare_soil | Evaporation from bare soil | m of water equivalent | water | E5LH E5LM |
| evaow | evaow | 228102 | evaporation_from_open_water_surfaces_excluding_oceans | Evaporation from open water (excl. oceans) | m of water equivalent | water | E5LH E5LM |
| evatc | evatc | 228100 | evaporation_from_the_top_of_canopy | Evaporation from the top of canopy | m of water equivalent | water | E5LH E5LM |
| evavt | evavt | 228103 | evaporation_from_vegetation_transpiration | Transpiration from vegetation | m of water equivalent | water | E5LH E5LM |
| avg_tprate | avg_tprate | 235055 | mean_total_precipitation_rate | Mean total precipitation rate | kg m**-2 s**-1 | wrate | E5H E5M E5D |
| avg_ie | avg_ie | 235043 | mean_evaporation_rate | Mean evaporation rate (negative = evaporation) | kg m**-2 s**-1 | wrate | E5H E5M |
| avg_rorwe | avg_rorwe | 235048 | mean_runoff_rate | Mean runoff rate | kg m**-2 s**-1 | wrate | E5H E5M |
| avg_sdswrf | avg_sdswrf | 235035 | mean_surface_downward_short_wave_radiation_flux | Mean surface downward short-wave radiation flux | W m**-2 | flux | E5H E5M |
| avg_slhtf | avg_slhtf | 235034 | mean_surface_latent_heat_flux | Mean surface latent heat flux | W m**-2 | flux | E5H E5M |
| avg_ishf | avg_ishf | 235033 | mean_surface_sensible_heat_flux | Mean surface sensible heat flux | W m**-2 | flux | E5H E5M |
| ssrd | ssrd | 169 | surface_solar_radiation_downwards | Surface solar radiation downwards | J m**-2 | energy | E5H E5M E5D E5LH E5LM |
| strd | strd | 175 | surface_thermal_radiation_downwards | Surface thermal radiation downwards | J m**-2 | energy | E5H E5M E5D E5LH E5LM |
| ssr | ssr | 176 | surface_net_solar_radiation | Surface net solar radiation | J m**-2 | energy | E5H E5M E5D E5LH E5LM |
| str | str | 177 | surface_net_thermal_radiation | Surface net thermal radiation | J m**-2 | energy | E5H E5M E5D E5LH E5LM |
| sshf | sshf | 146 | surface_sensible_heat_flux | Surface sensible heat flux (downward positive) | J m**-2 | energy | E5H E5M E5D E5LH E5LM |
| slhf | slhf | 147 | surface_latent_heat_flux | Surface latent heat flux (downward positive) | J m**-2 | energy | E5H E5M E5D E5LH E5LM |
| tisr | tisr | 212 | toa_incident_solar_radiation | TOA incident solar radiation | J m**-2 | energy | E5H E5M E5D |
| tsr | tsr | 178 | top_net_solar_radiation | Top net solar radiation | J m**-2 | energy | E5H E5M E5D |
| ttr | ttr | 179 | top_net_thermal_radiation | Top net thermal radiation (OLR, negative) | J m**-2 | energy | E5H E5M E5D |
| msl | msl | 151 | mean_sea_level_pressure | Mean sea level pressure | Pa | pressure | E5H E5M E5D |
| sp | sp | 134 | surface_pressure | Surface pressure | Pa | pressure | E5H E5M E5D E5LH E5LM E5LD |
| u10 | 10u | 165 | 10m_u_component_of_wind | 10 m U wind component (eastward) | m s**-1 | state | E5H E5M E5D E5LH E5LM E5LD |
| v10 | 10v | 166 | 10m_v_component_of_wind | 10 m V wind component (northward) | m s**-1 | state | E5H E5M E5D E5LH E5LM E5LD |
| u100 | 100u | 228246 | 100m_u_component_of_wind | 100 m U wind component | m s**-1 | state | E5H E5M E5D |
| v100 | 100v | 228247 | 100m_v_component_of_wind | 100 m V wind component | m s**-1 | state | E5H E5M E5D |
| si10 | 10si | 207 | 10m_wind_speed | 10 m wind speed | m s**-1 | state | E5M |
| i10fg | i10fg | 228029 | instantaneous_10m_wind_gust | Instantaneous 10 m wind gust | m s**-1 | state | E5H E5M E5D |
| fg10 | 10fg | 49 | 10m_wind_gust_since_previous_post_processing | Maximum 10 m wind gust (previous hour) | m s**-1 | state | E5H E5D |
| tcc | tcc | 164 | total_cloud_cover | Total cloud cover | (0 - 1) | frac | E5H E5M E5D |
| lcc | lcc | 186 | low_cloud_cover | Low cloud cover | (0 - 1) | frac | E5H E5M E5D |
| mcc | mcc | 187 | medium_cloud_cover | Medium cloud cover | (0 - 1) | frac | E5H E5M E5D |
| hcc | hcc | 188 | high_cloud_cover | High cloud cover | (0 - 1) | frac | E5H E5M E5D |
| tcwv | tcwv | 137 | total_column_water_vapour | Total column water vapour | kg m**-2 | state | E5H E5M E5D |
| tcw | tcw | 136 | total_column_water | Total column water | kg m**-2 | state | E5H E5M E5D |
| tclw | tclw | 78 | total_column_cloud_liquid_water | Total column cloud liquid water | kg m**-2 | state | E5H E5M E5D |
| tciw | tciw | 79 | total_column_cloud_ice_water | Total column cloud ice water | kg m**-2 | state | E5H E5M E5D |
| cape | cape | 59 | convective_available_potential_energy | CAPE | J kg**-1 | state | E5H E5M E5D |
| cin | cin | 228001 | convective_inhibition | Convective inhibition | J kg**-1 | state | E5H E5M E5D |
| blh | blh | 159 | boundary_layer_height | Boundary layer height | m | state | E5H E5M E5D |
| ptype | ptype | 260015 | precipitation_type | Precipitation type (code) | (Code table 4.201) | category | E5H E5M E5D |
| swvl1 | swvl1 | 39 | volumetric_soil_water_layer_1 | Soil moisture, layer 1 (0-7 cm) | m**3 m**-3 | state | E5H E5M E5D E5LH E5LM E5LD |
| swvl2 | swvl2 | 40 | volumetric_soil_water_layer_2 | Soil moisture, layer 2 (7-28 cm) | m**3 m**-3 | state | E5H E5M E5D E5LH E5LM E5LD |
| swvl3 | swvl3 | 41 | volumetric_soil_water_layer_3 | Soil moisture, layer 3 (28-100 cm) | m**3 m**-3 | state | E5H E5M E5D E5LH E5LM E5LD |
| swvl4 | swvl4 | 42 | volumetric_soil_water_layer_4 | Soil moisture, layer 4 (100-289 cm) | m**3 m**-3 | state | E5H E5M E5D E5LH E5LM E5LD |
| lai_hv | lai_hv | 67 | leaf_area_index_high_vegetation | Leaf area index, high vegetation | m**2 m**-2 | state | E5H E5M E5D E5LH E5LM E5LD |
| lai_lv | lai_lv | 66 | leaf_area_index_low_vegetation | Leaf area index, low vegetation | m**2 m**-2 | state | E5H E5M E5D E5LH E5LM E5LD |
| sd | sd | 141 | snow_depth (ERA5-Land: snow_depth_water_equivalent) | Snow depth (water equivalent) | m of water equivalent | we | E5H E5M E5D E5LH E5LM E5LD |
| sde | sde | 3066 | snow_depth | Snow depth (physical, ERA5-Land) | m | state | E5LH E5LM E5LD |
| snowc | snowc | 260038 | snow_cover | Snow cover (ERA5-Land) | % | state | E5LH E5LM E5LD |
| rsn | rsn | 33 | snow_density | Snow density | kg m**-3 | state | E5H E5M E5D E5LH E5LM E5LD |
| asn | asn | 32 | snow_albedo | Snow albedo | (0 - 1) | frac | E5H E5M E5D E5LH E5LM E5LD |
| fal | fal | 243 | forecast_albedo | Forecast albedo | (0 - 1) | frac | E5H E5M E5D E5LH E5LM E5LD |
| src | src | 198 | skin_reservoir_content | Skin reservoir content | m of water equivalent | we | E5H E5M E5D E5LH E5LM E5LD |
| siconc | ci | 31 | sea_ice_cover | Sea ice cover | (0 - 1) | frac | E5H E5M E5D |
| lsm | lsm | 172 | land_sea_mask | Land-sea mask | (0 - 1) | frac | E5H E5M E5D E5LH |
| z | z | 129 | geopotential | Geopotential | m**2 s**-2 | geopot | E5H E5M E5D E5LH E5LM PLH PLM PLD |
| t | t | 130 | temperature | Air temperature | K | temp | PLH PLM PLD |
| u | u | 131 | u_component_of_wind | U wind component (eastward) | m s**-1 | state | PLH PLM PLD |
| v | v | 132 | v_component_of_wind | V wind component (northward) | m s**-1 | state | PLH PLM PLD |
| w | w | 135 | vertical_velocity | Vertical velocity (omega) | Pa s**-1 | state | PLH PLM PLD |
| q | q | 133 | specific_humidity | Specific humidity | kg kg**-1 | state | PLH PLM PLD |
| r | r | 157 | relative_humidity | Relative humidity | % | state | PLH PLM PLD |
| vo | vo | 138 | vorticity | Relative vorticity | s**-1 | state | PLH PLM PLD |
| d | d | 155 | divergence | Divergence | s**-1 | state | PLH PLM PLD |
| pv | pv | 60 | potential_vorticity | Potential vorticity | K m**2 kg**-1 s**-1 | state | PLH PLM PLD |
| cc | cc | 248 | fraction_of_cloud_cover | Fraction of cloud cover | (0 - 1) | frac | PLH PLM PLD |
| o3 | o3 | 203 | ozone_mass_mixing_ratio | Ozone mass mixing ratio | kg kg**-1 | state | PLH PLM PLD |
| clwc | clwc | 246 | specific_cloud_liquid_water_content | Specific cloud liquid water content | kg kg**-1 | state | PLH PLM PLD |
| ciwc | ciwc | 247 | specific_cloud_ice_water_content | Specific cloud ice water content | kg kg**-1 | state | PLH PLM PLD |
| crwc | crwc | 75 | specific_rain_water_content | Specific rain water content | kg kg**-1 | state | PLH PLM PLD |
| cswc | cswc | 76 | specific_snow_water_content | Specific snow water content | kg kg**-1 | state | PLH PLM PLD |
