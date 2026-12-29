"""
ERA5_EVE_V5_masks.py  (ERA5-EVE, version 5)
==========================================
Polygon masks: read them from a file (shapefile, GeoJSON, GeoPackage, KML,
KMZ), pick features by name (e.g. one country), turn them into a grid mask,
and save polygons drawn on the map.

A grid cell is INSIDE a polygon when its centre is inside (the usual rule
for gridded data). If a polygon is so small that no cell centre falls in
it, the cells that touch the polygon are used instead, and the caller is
told (all_touched=True).

Folders (inside the program folder):
  masks/countries/  Natural Earth 1:50m country borders (public domain)
  masks/user/       your own polygons; drawn polygons are saved here
"""
from __future__ import annotations

import json
import os
import re
import xml.etree.ElementTree as ET
import zipfile

import numpy as np

PROGRAM_DIR = os.path.dirname(os.path.abspath(__file__))
MASK_DIR = os.path.join(PROGRAM_DIR, "masks")
USER_MASK_DIR = os.path.join(MASK_DIR, "user")
MASK_EXT = (".shp", ".geojson", ".json", ".gpkg", ".kml", ".kmz")
NAME_FIELDS = ("NAME", "name", "Name", "NAME_LONG", "ADMIN", "NOMBRE", "nombre", "Region", "REGION", "id")


def list_mask_files(folder: str = MASK_DIR) -> list[str]:
    out = []
    for root, _, files in os.walk(folder):
        for f in files:
            if f.lower().endswith(MASK_EXT):
                out.append(os.path.join(root, f))
    return sorted(out)


# ----------------------------------------------------------------------
# Reading
# ----------------------------------------------------------------------
def _kml_polygons(text: str):
    """Minimal KML reader: (name, Polygon/MultiPolygon) for each Placemark."""
    from shapely.geometry import Polygon, MultiPolygon
    text = re.sub(r'\sxmlns(:\w+)?="[^"]+"', "", text, count=0)   # drop namespaces
    root = ET.fromstring(text.encode("utf-8"))

    def ring(el):
        if el is None:
            return None
        c = el.find(".//coordinates")
        if c is None or not (c.text or "").strip():
            return None
        pts = [tuple(float(x) for x in p.split(",")[:2]) for p in c.text.split() if "," in p]
        return pts if len(pts) >= 3 else None

    out = []
    for i, pm in enumerate(root.iter("Placemark")):
        name = (pm.findtext("name") or f"polygon {i + 1}").strip()
        polys = []
        for pg in pm.iter("Polygon"):
            outer = ring(pg.find("outerBoundaryIs"))
            if outer:
                holes = [r for r in (ring(h) for h in pg.findall("innerBoundaryIs")) if r]
                polys.append(Polygon(outer, holes))
        if polys:
            out.append((name, polys[0] if len(polys) == 1 else MultiPolygon(polys)))
    return out


def _geojson_polygons(path: str):
    """GeoJSON (RFC 7946: lon/lat WGS 84) read with json + shapely only."""
    from shapely.geometry import shape
    with open(path, encoding="utf-8") as f:
        gj = json.load(f)
    feats = gj.get("features") if gj.get("type") == "FeatureCollection" else (
        [gj] if gj.get("type") == "Feature" else [{"type": "Feature", "properties": {}, "geometry": gj}])
    out = []
    for i, ft in enumerate(feats):
        geom = ft.get("geometry")
        if not geom or geom.get("type") not in ("Polygon", "MultiPolygon"):
            continue
        props = ft.get("properties") or {}
        field = next((c for c in NAME_FIELDS if props.get(c) not in (None, "")), None)
        out.append((str(props[field]) if field else f"polygon {i + 1}", shape(geom)))
    if not out:
        raise ValueError(f"No polygons found in {os.path.basename(path)}")
    return out


def read_features(path: str):
    """List of (name, geometry) in lon/lat (EPSG:4326), polygons only."""
    path = path.strip().strip('"')
    low = path.lower()
    if low.endswith((".kml", ".kmz")):
        if low.endswith(".kmz"):
            with zipfile.ZipFile(path) as z:
                kml = next(n for n in z.namelist() if n.lower().endswith(".kml"))
                text = z.read(kml).decode("utf-8", errors="replace")
        else:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
        feats = _kml_polygons(text)
        if not feats:
            raise ValueError(f"No polygons found in {os.path.basename(path)}")
        return feats
    if low.endswith((".geojson", ".json")):
        return _geojson_polygons(path)       # plain JSON: needs only shapely (no GDAL/pyogrio)
    try:
        import geopandas as gpd
        gdf = gpd.read_file(path)
    except ImportError as e:
        raise ImportError(f"Reading {os.path.splitext(path)[1]} files needs geopandas with pyogrio. Install them "
                          "with:  conda install -n era5eve -c conda-forge geopandas pyogrio   (GeoJSON, KML and "
                          f"KMZ masks work without them). Details: {e}") from e
    if gdf.crs is not None:
        gdf = gdf.to_crs("EPSG:4326")
    gdf = gdf[gdf.geometry.notna() & gdf.geom_type.isin(["Polygon", "MultiPolygon"])]
    if gdf.empty:
        raise ValueError(f"No polygons found in {os.path.basename(path)}")
    field = next((c for c in NAME_FIELDS if c in gdf.columns), None)
    names = [str(n) for n in gdf[field]] if field else [f"polygon {i + 1}" for i in range(len(gdf))]
    return list(zip(names, gdf.geometry.tolist()))


def union(features, names=None):
    """Union of the features whose names are in `names` (None/empty = all)."""
    from shapely.ops import unary_union
    geoms = [g for n, g in features if not names or n in names]
    if not geoms:
        raise ValueError("None of the chosen polygons were found")
    g = unary_union(geoms)
    return g if g.is_valid else g.buffer(0)


def read_mask(path: str, names=None):
    return union(read_features(path), names)


# ----------------------------------------------------------------------
# Grid mask
# ----------------------------------------------------------------------
def grid_mask(lat, lon, geom, all_touched: bool | None = None) -> np.ndarray:
    """Boolean (n_lat, n_lon) array: True where the cell is inside `geom`.

    Longitudes of the grid may be -180..180 or 0..360; the polygon is in
    -180..180 (as all shapefiles / KML)."""
    import shapely
    lat = np.asarray(lat, float)
    lon = np.asarray(lon, float)
    lonw = ((lon + 180.0) % 360.0) - 180.0
    LON, LAT = np.meshgrid(lonw, lat)
    shapely.prepare(geom)
    inside = shapely.contains_xy(geom, LON, LAT)
    if all_touched or (all_touched is None and not inside.any()):
        dy = abs(lat[1] - lat[0]) / 2 if lat.size > 1 else 0.05
        dx = abs(lon[1] - lon[0]) / 2 if lon.size > 1 else 0.05
        boxes = shapely.box(LON - dx, LAT - dy, LON + dx, LAT + dy)
        inside = shapely.intersects(geom, boxes)
    return inside


def describe(geom) -> str:
    w, s, e, n = geom.bounds
    return f"{geom.geom_type}, lon {w:.2f} to {e:.2f}, lat {s:.2f} to {n:.2f}"


# ----------------------------------------------------------------------
# Saving (drawn polygons)
# ----------------------------------------------------------------------
def polygons_from_xy(xs_list, ys_list):
    """shapely MultiPolygon from lists of vertex x / y lists (lon/lat)."""
    from shapely.geometry import Polygon, MultiPolygon
    polys = [Polygon(list(zip(xs, ys))) for xs, ys in zip(xs_list, ys_list) if len(xs) >= 3]
    polys = [p if p.is_valid else p.buffer(0) for p in polys]
    if not polys:
        raise ValueError("Draw at least one polygon with 3 or more corners first")
    return polys[0] if len(polys) == 1 else MultiPolygon(polys)


def save_geojson(geom, path: str, name: str = "drawn polygon") -> str:
    from shapely.geometry import mapping
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    fc = {"type": "FeatureCollection",
          "features": [{"type": "Feature", "properties": {"name": name}, "geometry": mapping(geom)}]}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(fc, f)
    return path
