"""Commands. Run any of them as: python -m crashtwins <command>

  map        open the map in your browser
  road NAME  print the risk, reasons, twin and fixes for a road
  train      retrain on the data in the data folder and rebuild the map (about 1 minute)
  score      rebuild the map with the saved model, without retraining
  test       rerun every accuracy test (about 1 minute)
  download   get fresh data from the state (delete a file in data/ first to replace it)
"""
import argparse
import functools
import http.server
import json
import threading
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def show_map(port):
    page = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT / "web"))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), page)
    url = f"http://localhost:{server.server_address[1]}"
    print(f"Map is at {url}  (press Ctrl+C to stop)")
    threading.Timer(.5, webbrowser.open, [url]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


def show_road(name, hour, weekend, rain):
    import pandas as pd
    t = pd.read_csv(ROOT / "outputs" / "segments.csv").fillna({"reasons": "", "fixes": ""})
    hit = t[t.street.str.contains(name, case=False, regex=False)]
    if hit.empty:
        raise SystemExit(f"No road matches '{name}'. Try part of the name, such as 'Garrisonville'.")
    r = hit.iloc[0]         # rows are in risk order, so this is its riskiest stretch
    print(f"{r.street}: {r.level} risk. Rank {r.risk_rank:,} of {len(t):,} stretches in Stafford.")
    print(f"  Where: {r.lat}, {r.lon} ({r.miles:.2f} miles, {r.cars:,} cars a day)")
    print(f"  Since 2017: {r.crashes:,} crashes, {r.serious} serious")
    print(f"  Expected: {r.serious_per_mile_year * r.miles:.2f} serious crashes a year, {r.any_per_mile_year * r.miles:.1f} of any kind")
    print(f"  Why: {r.reasons or 'nothing stands out from similar roads'}")
    print(f"  Could help: {r.fixes or 'no proven match'}")
    twin = t[t.segment == r.twin].iloc[0]
    if twin.serious > r.serious and r.twin_difference < .8:
        print(f"  Dangerous twin: {twin.street}, {twin.serious} serious crashes")
    if hour is not None:
        clock = pd.read_csv(ROOT / "outputs" / "hours.csv", index_col="segment").loc[r.segment]
        day = "weekend" if weekend else "weekday"
        # Each hour's share of the week's crashes, against an average hour of the week.
        level = clock[f"{day}_{hour:02d}"] / ((2 if weekend else 5) / 168)
        if rain:
            wet = json.loads((ROOT / "outputs" / "test_results.json").read_text())["rain"]
            level *= wet["rain_all"][0] / (1 + (wet["rain_all"][0] - 1) * wet["share_of_hours_with_rain"])
        print(f"  At {hour}:00 on a {day}{' in rain' if rain else ''}: {level:.1f} times its average hour, for crashes of any kind")


def main():
    p = argparse.ArgumentParser(prog="python -m crashtwins", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="do", required=True, metavar="command")
    s.add_parser("map").add_argument("--port", type=int, default=8000)
    r = s.add_parser("road")
    r.add_argument("name")
    r.add_argument("--hour", type=int, choices=range(24), metavar="0-23")
    r.add_argument("--weekend", action="store_true")
    r.add_argument("--rain", action="store_true")
    for c in ("train", "score", "test", "download"):
        s.add_parser(c)
    a = p.parse_args()
    if a.do == "map":
        show_map(a.port)
    elif a.do == "road":
        show_road(a.name, a.hour, a.weekend, a.rain)
    elif a.do == "download":
        from . import download
        raise SystemExit(1 if download.main() else 0)
    else:
        from . import build, evaluate
        if a.do == "test":
            net, crashes, _ = build.prepare(ROOT / "data")
            print(json.dumps(evaluate.run(net, crashes, ROOT / "data", ROOT / "outputs"), indent=1))
        else:
            build.run(ROOT, saved=a.do == "score")
            print("Done. Results are in outputs/ and the map is updated. See it with: python -m crashtwins map")


if __name__ == "__main__":
    main()
