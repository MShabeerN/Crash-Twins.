"""Train the final model on all the data and write everything the map needs."""
import json
import re

import joblib
import numpy as np
import pandas as pd

from .hours import HOURS_PER_BOX, rain_effect, segment_clocks
from .model import RiskModel, count, features, neighbors, years_between
from .reasons import REASONS, evidence, fixes, why
from .roads import attach, build_network, load_crashes, to_lonlat
from .twins import find_twins

LEVELS = [("Highest", .05), ("High", .10), ("Elevated", .30), ("Typical", 1.)]
SCHOOLS = [("Brooke Point High", 38.40659, -77.39589), ("Colonial Forge High", 38.43488, -77.45126),
           ("Mountain View High", 38.45889, -77.49778), ("North Stafford High", 38.46662, -77.45581),
           ("Stafford Senior High", 38.35994, -77.46335)]
MAIN = {"R-VA IS00095": "I-95", "R-VA US00001": "Richmond Highway (Route 1)", "R-VA US00017": "Warrenton Road (Route 17)",
        "R-VA US00017BUS001": "Warrenton Road (Business 17)", "R-VA SR00003": "Kings Highway (Route 3)",
        "R-VA SR00003BUS001": "Kings Highway (Business 3)", "R-VA SR00218": "White Oak and Butler Road (Route 218)",
        "R-VA SR00212": "Route 212"}


def street_names(folder, seg):
    """Readable names. The state's cross-street labels say, for example, '89-610 Garrisonville Rd'."""
    t = pd.read_csv(folder / "traffic_volume.csv", low_memory=False)
    found = {}
    for label in pd.concat([t.START_LABEL, t.END_LABEL]).dropna():
        m = re.search(r"89-(\d+) ([A-Z][\w .'-]+)$", str(label).strip())
        if m:
            found.setdefault(int(m[1]), []).append(m[2].strip())
    found = {k: pd.Series(v).mode()[0] for k, v in found.items()}
    out = []
    for road, name in zip(seg.road, seg.name):
        name = re.sub(r" *\(.*?\)", "", str(name))
        ramp = re.search(r"Ramp \w+", name)
        base = MAIN.get(re.sub(r"(RMP|DCR).*", "", road))
        num = re.match(r"R-VA089SC0*(\d+)", road)
        if base is None and num:
            n = int(num[1])
            base = f"{found[n]} (Route {n})" if n in found else f"Route {n}"
        if base is None:
            base = re.sub(r"(?<=\d)[NSEWU]\b", "", name)
            base = re.sub(r"^BUS ", "Business ", base).replace("Business Business", "Business")
        base = re.sub(r"Dist/Coll at mp(\d+)", r"side lanes near mile \1", base)
        if ramp and "Ramp" not in base:
            base += f", {ramp[0].replace('Ramp', 'ramp')}"
        out.append(base)
    return out


def level_of(rate, miles):
    """Label each segment by how much of the road network is riskier than it."""
    order = np.argsort(-rate)
    ahead = np.empty(len(rate))
    ahead[order] = (np.cumsum(miles[order]) - miles[order] / 2) / miles.sum()
    cuts = [c for _, c in LEVELS]
    return np.searchsorted(cuts, ahead), [float(rate[ahead <= c].min()) for c in cuts[:-1]]


def prepare(folder):
    net = build_network(folder)
    crashes = attach(net, load_crashes(folder))
    net.seg["street"] = street_names(folder, net.seg)
    return net, crashes, neighbors(net.seg)


def train(net, crashes, near):
    """Learn from the newest pair: roads as of 2017-2023, crashes since 2024."""
    seg = net.seg
    x = features(seg, crashes, 2017, 2023, near)
    fit = lambda col: RiskModel().fit(x, count(crashes, len(seg), 2024, 2026, col), seg.miles.values, years_between(2024, 2026))
    return {"serious": fit("serious"), "any": fit("one")}


def score(net, crashes, near, models, folder):
    seg, n = net.seg, len(net.seg)
    now = features(seg, crashes, 2017, 2026, near)
    seg["serious_per_mile_year"] = models["serious"].predict(now)
    seg["any_per_mile_year"] = models["any"].predict(now)
    level, _ = level_of(seg.serious_per_mile_year.values, seg.miles.values)
    seg["level"] = [LEVELS[i][0] for i in level]
    seg["risk_rank"] = seg.serious_per_mile_year.rank(ascending=False, method="first").astype(int)
    seg["crashes"] = count(crashes, n, 2017, 2026).astype(int)
    seg["serious"] = count(crashes, n, 2017, 2026, "serious").astype(int)
    ev = evidence(seg, crashes, near)
    reasons = [why(ev, i) for i in range(n)]
    fix = [fixes(r, w) for r, w in zip(seg.itertuples(), reasons)]
    kinds = ["rear_end", "angle", "ran_off", "curve", "intersection", "dark_unlit", "wet", "speeding", "young", "impaired", "deer"]
    seg["common"] = [[[REASONS[k], int(ev[k]["count"][i])] for k in
                      sorted(kinds, key=lambda k: -ev[k]["count"][i])[:3] if ev[k]["count"][i]] for i in range(n)]
    twin, apart = find_twins(seg, seg.serious.values)
    seg["twin"], seg["twin_difference"] = twin, np.round(apart, 2)
    seg["reasons"] = ["; ".join(f"{r['text']} ({r['times']}x usual, {r['where']})" for r in w) for w in reasons]
    seg["fixes"] = ["; ".join(f["fix"] for f in w) for w in fix]
    clocks = segment_clocks(seg, crashes, near, severity=False)
    return reasons, fix, clocks


def by_hour(crashes):
    """County-wide, for each three-hour block: how many crashes involve alcohol or drugs, or are serious."""
    out = []
    for day in (0, 1):
        c = crashes[crashes.weekend == day]
        for h in range(24):
            near = c[((c.hour - h + 1) % 24) <= 2]
            out.append([round(float(near.impaired.mean()), 3), round(float(near.serious.mean()), 3), len(near)])
    return out


def write(net, crashes, reasons, fix, clocks, folder, out, web):
    seg = net.seg
    out.mkdir(exist_ok=True)
    cols = ["risk_rank", "level", "street", "road", "lat", "lon", "miles", "cars", "speed", "sharp_curves", "crashes",
            "serious", "serious_per_mile_year", "any_per_mile_year", "reasons", "fixes", "twin", "twin_difference"]
    t = seg[cols].copy()
    t.insert(0, "segment", seg.index)
    t.round({"lat": 5, "lon": 5, "miles": 3, "serious_per_mile_year": 4, "any_per_mile_year": 3}).sort_values(
        "risk_rank").to_csv(out / "segments.csv", index=False)
    pd.DataFrame(clocks.round(5), columns=[f"{d}_{h:02d}" for d in ("weekday", "weekend") for h in range(24)]
                 ).to_csv(out / "hours.csv", index_label="segment")

    rows, shapes = [], []
    for i, r in enumerate(seg.itertuples()):
        lon, lat = to_lonlat(*net.shapes[i].T)
        shapes.append([[round(float(a), 5), round(float(b), 5)] for a, b in zip(lon, lat)])
        rows.append(dict(n=r.street, m=round(r.miles, 2), c=int(r.cars), v=int(r.speed), vk=int(r.speed_known == r.speed_known),
                         t=int(r.crashes), k=int(r.serious), l=[x for x, _ in LEVELS].index(r.level), q=int(r.risk_rank),
                         s=round(r.serious_per_mile_year, 4), a=round(r.any_per_mile_year, 3), w=reasons[i], y=r.common,
                         f=fix[i], z=int(r.twin), zd=round(float(r.twin_difference), 2)))
    # Color cut-offs for the by-hour view: the same shares of miles, over the whole week.
    per_hour = seg.any_per_mile_year.values[:, None] * clocks / HOURS_PER_BOX
    miles = np.repeat(seg.miles.values, 48) * np.tile(HOURS_PER_BOX, len(seg))
    v = per_hour.ravel()
    o = np.argsort(-v)
    at = np.cumsum(miles[o]) / miles.sum()
    cuts = [float(v[o[np.searchsorted(at, c)]]) for _, c in LEVELS[:-1]]
    hurt = crashes[(crashes.serious == 1)]
    data = dict(rows=rows, shapes=shapes, clocks=(clocks * 10000).round().astype(int).tolist(), hourCuts=cuts,
                boxHours=HOURS_PER_BOX.round(3).tolist(), byHour=by_hour(crashes), rain=rain_effect(folder, crashes),
                schools=SCHOOLS, impaired=round(float(crashes.impaired.mean()), 3), serious=[[round(a, 5), round(b, 5), int(y)] for a, b, y in zip(hurt.lon, hurt.lat, hurt.year)],
                last=str(crashes.date.max().date()))
    (web / "data.js").write_text("window.CRASH_TWINS=" + json.dumps(data, separators=(",", ":")) + ";\n")


def run(root, saved=False):
    folder, path = root / "data", root / "models" / "risk_model.joblib"
    net, crashes, near = prepare(folder)
    if saved:
        models = joblib.load(path)
    else:
        models = train(net, crashes, near)
        path.parent.mkdir(exist_ok=True)
        joblib.dump(models, path, compress=3)
    write(net, crashes, *score(net, crashes, near, models, folder), folder, root / "outputs", root / "web")
    return net, crashes
