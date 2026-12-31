"""Download every data source for the Stafford County crash project.

Run:  python -m crashtwins download
Needs Python 3.8 or newer. Nothing to install.
Everything is saved in the data folder of this project.
Files that already finished are skipped, so you can safely run it again.
"""
import csv, json, sys, time, zipfile
import urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data"
VDOT = "https://services.arcgis.com/p5v98VHDX9Atv3l7/ArcGIS/rest/services/"

# name: (layer, filter, rows found on December 26, 2026)
LAYERS = {
    "crashes": ("Full_Crash", "PHYSICAL_JURIS='89'", 20116),
    "traffic_volume": ("VDOT_Bidirectional_Traffic_Volume", "FROM_JURISDICTION LIKE '%Stafford%'", 2579),
    # Main highways are picked with a box around the county, so a few rows
    # fall just over the county line.
    "speed_limits": ("SpeedLimit_Sep26_gdb",
                     "RTE_NM LIKE 'R-VA089%' OR (RTE_NM LIKE 'R-VA %' "
                     "AND BEGIN_LAT BETWEEN 38.25 AND 38.6 "
                     "AND BEGIN_LONG BETWEEN -77.65 AND -77.25)", 6605),
    "curves": ("Horizontal_Curve_Dataset_ODU", "Road_Name LIKE '%VA089%'", 6559),
    "rural_road_risk": ("Two_Lane_Rural_Road_Prioritized_Segments", "NAME='Stafford'", 485),
}
LICENSES = "https://salicenseeexport.blob.core.windows.net/export/LicenseSearchReport.xlsx"
WEATHER = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"
YEARS = range(2017, 2027)
# Staff emails, phone numbers and owners' names are never saved.
PRIVATE = {"Creator", "Editor", "DATA_CUSTODIAN_EMAIL", "COMPANY / APPLICANT NAME",
           "COMPANY PHONE #", "ESTABLISHMENT PHONE #"}


def get(url, params=None, tries=4):
    if params:
        url += "?" + urllib.parse.urlencode(params, doseq=True)
    for n in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                return r.read()
        except Exception:
            if n == tries - 1:
                raise
            time.sleep(3 * (n + 1))


def get_json(url, params):
    d = json.loads(get(url, params))
    if "error" in d:
        raise RuntimeError(d["error"])
    return d


def write_csv(path, rows, fields):
    # Write to a temporary name first, so a half-finished file never looks done.
    tmp = path.with_suffix(".part")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    tmp.replace(path)


def layer(name, service, where, expected):
    base = f"{VDOT}{service}/FeatureServer/0"
    info = get_json(base, {"f": "json"})
    key = info["objectIdField"]
    dates = {f["name"] for f in info["fields"] if f["type"] == "esriFieldTypeDate"}
    total = get_json(base + "/query", {"where": where, "returnCountOnly": "true", "f": "json"})["count"]
    step = min(info.get("maxRecordCount", 1000), 1000)
    feats = []
    while len(feats) < total:
        page = get_json(base + "/query", {
            "where": where, "outFields": "*", "outSR": 4326, "orderByFields": key,
            "resultOffset": len(feats), "resultRecordCount": step, "f": "geojson"})["features"]
        if not page:
            break
        feats += page
        print(f"  {name}: {len(feats):,} of {total:,}")
    if len(feats) != total or len({f["properties"][key] for f in feats}) != total:
        raise RuntimeError(f"expected {total} rows, got {len(feats)}")
    for f in feats:
        f["properties"] = {k: v for k, v in f["properties"].items() if k not in PRIVATE}
        for d in dates:
            v = f["properties"].get(d)
            if isinstance(v, (int, float)):
                f["properties"][d] = datetime.fromtimestamp(v / 1000, timezone.utc).date().isoformat()
    # The map file keeps the road shapes; the table is easier to read.
    # Crash points are already in the table, so they need no map file.
    if name in ("traffic_volume", "curves"):
        (OUT / f"{name}.geojson").write_text(json.dumps(
            {"type": "FeatureCollection", "features": feats}, separators=(",", ":")), encoding="utf-8")
    write_csv(OUT / f"{name}.csv", [f["properties"] for f in feats], list(feats[0]["properties"]))
    return f"{total:,} rows (was {expected:,} on December 26, 2026)"


def xlsx_rows(path):
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            shared = ["".join(t.text or "" for t in si.iter(ns + "t"))
                      for si in ET.fromstring(z.read("xl/sharedStrings.xml"))]
        sheet = sorted(n for n in z.namelist() if n.startswith("xl/worksheets/sheet"))[0]
        with z.open(sheet) as f:
            for _, row in ET.iterparse(f):
                if row.tag != ns + "row":
                    continue
                out = {}
                for i, c in enumerate(row.findall(ns + "c")):
                    col = "".join(ch for ch in c.get("r", "") if ch.isalpha())
                    n = i
                    if col:
                        n = 0
                        for ch in col:
                            n = n * 26 + ord(ch) - 64
                        n -= 1
                    v = c.find(ns + "v")
                    if c.get("t") == "s" and v is not None:
                        out[n] = shared[int(v.text)]
                    elif c.get("t") == "inlineStr":
                        out[n] = "".join(t.text or "" for t in c.iter(ns + "t"))
                    else:
                        out[n] = v.text if v is not None else ""
                yield [out.get(i) or "" for i in range(max(out, default=-1) + 1)]
                row.clear()


def licenses():
    raw = OUT / "alcohol_licenses_virginia.xlsx"
    raw.write_bytes(get(LICENSES))
    rows = list(xlsx_rows(raw))
    # The title rows, if any, come before the row that names the columns.
    top = next(i for i, r in enumerate(rows) if any("county" in c.lower() for c in r))
    keep = [r for r in rows[top + 1:]
            if any(c.strip().upper().startswith("STAFFORD COUNTY") for c in r)
            # Personal import permits belong to private homes, not businesses.
            and not any("PERSONAL ALCOHOL" in c.upper() for c in r)]
    if not keep:
        raise RuntimeError("no Stafford rows found; open the xlsx and check the county column")
    keep_cols = [i for i, c in enumerate(rows[top]) if c.strip() and c.strip() not in PRIVATE]
    head = [rows[top][i].strip() for i in keep_cols]
    keep = [[r[i] if i < len(r) else "" for i in keep_cols] for r in keep]
    raw.unlink()    # the statewide file holds owners' names, so don't keep it
    with open(OUT / "alcohol_licenses.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(head)
        w.writerows(keep)
    return f"{len(keep):,} Stafford businesses"


def weather():
    lines, head = [], ""
    for y in YEARS:
        text = get(WEATHER, {
            "station": "RMN", "data": ["tmpf", "p01i", "vsby", "wxcodes"],
            "year1": y, "month1": 1, "day1": 1, "year2": y + 1, "month2": 1, "day2": 1,
            "tz": "America/New_York", "format": "onlycomma", "latlon": "no",
            "missing": "empty", "trace": "0.0001", "report_type": 3}).decode()
        got = text.strip().splitlines()
        if not got or not got[0].startswith("station,"):
            raise RuntimeError("unexpected weather reply: " + text[:200])
        head = got[0]
        lines += got[1:]
        print(f"  weather {y}: {len(got) - 1:,} hours")
        time.sleep(2)  # be gentle with a free university server
    (OUT / "weather_hourly.csv").write_text("\n".join([head] + lines) + "\n", encoding="utf-8")
    return f"{len(lines):,} hourly readings from Stafford Regional Airport"


def main():
    OUT.mkdir(exist_ok=True)
    jobs = {n: (lambda n=n, a=a: layer(n, *a)) for n, a in LAYERS.items()}
    jobs["alcohol_licenses"] = licenses
    jobs["weather_hourly"] = weather
    failed = 0
    for name, job in jobs.items():
        if (OUT / f"{name}.csv").exists():
            print(f"SKIP {name}: already downloaded")
            continue
        print(f"Getting {name} ...")
        try:
            print(f"DONE {name}: {job()}")
        except Exception as e:
            failed += 1
            print(f"FAILED {name}: {e}")
            if "CERTIFICATE" in str(e).upper():
                print("  On a Mac, run 'Install Certificates.command' in your Python folder, then try again.")
    print("\nAll files are in", OUT.resolve() if not failed else f"{OUT.resolve()} ({failed} failed; run again)")
    return failed


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
