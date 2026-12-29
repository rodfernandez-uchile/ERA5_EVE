Mask files for ERA5-EVE
=======================
countries/  ne_50m_admin_0_countries.geojson - country borders, Natural Earth
            1:50m Admin 0 (version 5.2, public domain, https://www.naturalearthdata.com/),
            reduced to the name fields (NAME, NAME_LONG, ADMIN, ISO_A3, CONTINENT,
            REGION_UN, SUBREGION). Used for the "Country borders" overlay and as
            masks (pick one or more countries by name in the Mask tab).
            You can add other common files here (e.g. regions, basins).
user/       Your own polygons. Polygons drawn on the map are saved here.

Supported formats: GeoJSON, shapefile (.shp + .shx + .dbf + .prj), KML, KMZ,
GeoPackage. Coordinates must be (or are converted to) longitude/latitude.
A grid cell is inside the mask when its centre is inside a polygon; for very
small polygons that contain no cell centre, the cells the polygon touches are used.
Natural Earth borders are a generalised, de-facto representation and are not
an official statement on any boundary.
