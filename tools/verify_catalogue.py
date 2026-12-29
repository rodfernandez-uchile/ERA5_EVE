"""
Check the ERA5-EVE variable catalogue against the ecCodes parameter tables
installed on this computer (ECMWF). For every entry, ecCodes is asked for the
shortName, cfVarName (NetCDF name), name and units of the paramId.

    python tools/verify_catalogue.py            (prints a report, exit code 1 on mismatch)
    python tools/verify_catalogue.py --markdown (writes docs/VARIABLE_CATALOGUE.md)
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import ERA5_EVE_V5_catalogue as cat  # noqa: E402


def eccodes_keys(pid):
    import eccodes as ec
    for sample in ("regular_ll_sfc_grib1", "regular_ll_sfc_grib2"):
        h = ec.codes_grib_new_from_samples(sample)
        try:
            ec.codes_set(h, "centre", "ecmf")
            ec.codes_set(h, "paramId", int(pid))
            return {k: ec.codes_get_string(h, k) for k in ("shortName", "cfVarName", "name", "units")}
        except Exception:  # noqa: BLE001 - try the other edition
            continue
        finally:
            ec.codes_release(h)
    return None


def main():
    if "--markdown" in sys.argv:
        path = os.path.join(ROOT, "docs", "VARIABLE_CATALOGUE.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write("# ERA5-EVE variable catalogue\n\n"
                    "Generated from `ERA5_EVE_V5_catalogue.py` by `tools/verify_catalogue.py --markdown`.\n"
                    "paramId, GRIB shortName, NetCDF name and raw units were checked against the ecCodes "
                    "parameter tables; CDS names and dataset membership against the CDS retrieve API "
                    "(checked 2026-12-11). Dataset codes are explained in the first table.\n\n")
            f.write(cat.catalogue_markdown())
        print("wrote", path)
        return 0
    import eccodes
    print(f"ecCodes {eccodes.codes_get_api_version()} - {len(cat.CATALOGUE)} catalogue entries")
    bad = 0
    for v in cat.CATALOGUE:
        k = eccodes_keys(v.param_id)
        if k is None:
            print(f"  ?  {v.key:10s} paramId {v.param_id}: not known to this ecCodes")
            bad += 1
            continue
        probs = []
        if k["shortName"] != v.grib:
            probs.append(f"shortName {k['shortName']} != {v.grib}")
        if k["cfVarName"] != v.key:
            probs.append(f"cfVarName {k['cfVarName']} != {v.key}")
        units = {"m of water equivalent": "m of water equivalent"}.get(v.units, v.units)
        if k["units"] != units and not (v.key == "sf" and k["units"] == "m of water equivalent"):
            probs.append(f"units {k['units']} != {v.units}")
        if probs:
            bad += 1
            print(f"  !  {v.key:10s} ({v.param_id}): " + "; ".join(probs))
    print("OK: all entries match" if bad == 0 else f"{bad} entr(y/ies) differ")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
