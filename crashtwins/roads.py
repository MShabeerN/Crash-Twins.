"""Turn raw downloads into road segments and attach every crash to one.

A segment is a piece of one road, at most half a mile long.
"""
import json
import re

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

LAT0, LON0 = 38.4, -77.4
MI_LAT = 68.97                                  # miles per degree north
MI_LON = np.cos(np.radians(38.42)) * 69.17      # miles per degree east here
SAME_ROAD_MI, ANY_ROAD_MI = .15, .06            # how far a crash may sit from its road


def base_route(name):
    """'R-VA   IS00095SB' -> 'R-VA IS00095': both directions are one road."""
    name = re.sub(r"\s+", " ", str(name)).strip()
    return re.sub(r"(?<=\d)(NB|SB|EB|WB)(?=$| |BUS|ALT|RMP|DCR)", "", name)


def to_miles(lonlat):
    a = np.asarray(lonlat, float)
    return np.c_[(a[:, 0] - LON0) * MI_LON, (a[:, 1] - LAT0) * MI_LAT]


def to_lonlat(x, y):
    return x / MI_LON + LON0, y / MI_LAT + LAT0


def load_crashes(folder):
    c = pd.read_csv(folder / "crashes.csv", low_memory=False)
    yes = lambda col: (c[col].astype(str) == "1").astype(int)
    out = pd.DataFrame({
        "id": c.DOCUMENT_NBR, "date": pd.to_datetime(c.CRASH_DT),
        "lon": c.LON, "lat": c.LAT, "road": c.RTE_NM.map(base_route),
        "serious": c.CRASH_SEVERITY.isin(["K", "A"]).astype(int),   # killed or badly hurt
        "injury": c.CRASH_SEVERITY.isin(["K", "A", "B"]).astype(int),
        "impaired": yes("ALCOHOL_NOTALCOHOL") | yes("DRUG_NODRUG"),
        "speeding": yes("SPEED_NOTSPEED"), "distracted": yes("DISTRACTED_NOTDISTRACTED"),
        "young": yes("YOUNG_NOTYOUNG"), "night": yes("NIGHT"),
        "ran_off": c.RD_TYPE.isin([1, 2, 3]).astype(int),
        "intersection": (c.INTERSECTION_ANALYSIS != 0).astype(int),
        "curve": c.ROADWAY_ALIGNMENT.isin([2, 4, 6, 8]).astype(int),
        "wet": c.ROADWAY_SURFACE_COND.isin([2, 9]).astype(int),
        "dark_unlit": (c.LIGHT_CONDITION == 5).astype(int),
        "head_on": c.COLLISION_TYPE.isin([3, 5]).astype(int),
        "rear_end": (c.COLLISION_TYPE == 1).astype(int),
        "angle": (c.COLLISION_TYPE == 2).astype(int),
        "deer": (c.COLLISION_TYPE == 10).astype(int),
        "walk_bike": c.COLLISION_TYPE.isin([12, 13]).astype(int),
    })
    t = pd.to_numeric(c.CRASH_MILITARY_TM, errors="coerce")
    out["hour"] = (t // 100).where(t.between(0, 2359))
    out["year"], out["dow"] = out.date.dt.year, out.date.dt.dayofweek
    # Friday and Saturday nights belong to the weekend: a crash at 1 AM on
    # Saturday is part of Friday night.
    out["weekend"] = (out.dow >= 5).astype(int)
    out["one"] = 1
    return out


def _lines(feature):
    g = feature["geometry"]
    if not g:
        return []
    return [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"]


class Network:
    """Road segments plus a fast way to find which one a point is on."""

    def __init__(self, segments, points, owner):
        self.seg, self.points, self.owner = segments, points, owner
        road = segments.road.to_numpy(object)[owner]
        self.trees = {}
        for r in pd.unique(road):
            ix = np.where(road == r)[0]
            self.trees[r] = (cKDTree(points[ix]), owner[ix])
        self.everything = cKDTree(points)

    def match(self, lonlat, roads, fallback=False):
        """Segment number for each point, or -1. Tries the named road first."""
        q = to_miles(lonlat)
        out = np.full(len(q), -1)
        for r, ix in pd.Series(np.arange(len(q))).groupby(np.asarray(roads)).agg(list).items():
            if r in self.trees:
                tree, own = self.trees[r]
                d, k = tree.query(q[ix])
                ok = d < SAME_ROAD_MI
                out[np.array(ix)[ok]] = own[k[ok]]
        if fallback:
            left = np.where(out < 0)[0]
            d, k = self.everything.query(q[left])
            ok = d < ANY_ROAD_MI
            out[left[ok]] = self.owner[k[ok]]
        return out


def build_network(folder, piece=.5):
    rows = []
    for f in json.loads((folder / "traffic_volume.geojson").read_text())["features"]:
        p, parts = f["properties"], _lines(f)
        if parts:
            rows.append(dict(raw=p["ROUTE_NAME"], road=base_route(p["ROUTE_NAME"]),
                             name=p["ROUTE_COMMON_NAME"], cars=p["ADT"] or 0,
                             kind=p["RTE_TYPE_CD"], at=p["ROUTE_FROM_MEASURE"],
                             xy=np.vstack([to_miles(np.array(q, float)[:, :2]) for q in parts])))
    t = pd.DataFrame(rows)
    t = t[~t.raw.str.contains("RV")]            # I-95 express lanes count as I-95
    t["miles"] = t.xy.map(lambda a: np.hypot(*np.diff(a, axis=0).T).sum())
    # Each direction is drawn separately. Keep the longer one so miles aren't doubled ...
    keep = (t.groupby(["road", "raw"]).miles.sum().reset_index()
            .sort_values("miles").groupby("road").tail(1).raw)
    main = t[t.raw.isin(keep)].sort_values(["road", "at"])
    # ... but add pieces that only the other direction has.
    extra = []
    for r, h in t[~t.raw.isin(keep)].groupby("road"):
        tree = cKDTree(np.vstack(main[main.road == r].xy.tolist()))
        extra += [i for i, q in h.iterrows() if np.median(tree.query(q.xy)[0]) > .1]
    main = pd.concat([main, t.loc[extra]])

    seg, pts, own, shapes = [], [], [], []
    for r in main.itertuples():
        d = np.r_[0, np.cumsum(np.hypot(*np.diff(r.xy, axis=0).T))]
        n = max(1, int(np.ceil(d[-1] / piece)))
        for j in range(n):
            lo, hi = d[-1] * j / n, d[-1] * (j + 1) / n
            s = np.linspace(lo, hi, max(2, int((hi - lo) / .01) + 1))
            p = np.c_[np.interp(s, d, r.xy[:, 0]), np.interp(s, d, r.xy[:, 1])]
            seg.append(dict(road=r.road, name=r.name, kind=r.kind, cars=r.cars, miles=hi - lo,
                            x=p[len(p) // 2, 0], y=p[len(p) // 2, 1]))
            pts.append(p)
            own += [len(seg) - 1] * len(p)
            shapes.append(p[::max(1, len(p) // 25)] if len(p) > 25 else p)
    seg = pd.DataFrame(seg)
    seg["lon"], seg["lat"] = to_lonlat(seg.x, seg.y)
    net = Network(seg, np.vstack(pts), np.array(own))
    net.shapes = shapes
    _add_speed(net, folder)
    _add_curves(net, folder)
    _add_state_list(net, folder)
    return net


def _add_speed(net, folder):
    v = pd.read_csv(folder / "speed_limits.csv", low_memory=False)
    v = v[v.SPEED_LIMIT.between(15, 70)]
    mid = np.c_[(v.BEGIN_LONG + v.END_LONG) / 2, (v.BEGIN_LAT + v.END_LAT) / 2]
    sid = net.match(mid, v.RTE_NM.map(base_route))
    s = net.seg
    s["speed_known"] = v[sid >= 0].groupby(sid[sid >= 0]).SPEED_LIMIT.median()
    s["speed"] = s.speed_known.fillna(s.groupby("kind").speed_known.transform("median")).fillna(25)


def _add_curves(net, folder):
    rows = []
    for f in json.loads((folder / "curves.geojson").read_text())["features"]:
        for q in _lines(f)[:1]:
            p = f["properties"]
            rows.append((p["Road_Name"], p["Radius"], p["Angle"], *q[len(q) // 2][:2]))
    c = pd.DataFrame(rows, columns=["road", "radius", "angle", "lon", "lat"])
    sid = net.match(c[["lon", "lat"]].values, c.road.map(base_route))
    c, sid = c[sid >= 0], sid[sid >= 0]
    s = net.seg
    s["turning"] = c.groupby(sid).angle.sum()
    s["sharp_curves"] = (c.radius < 200).groupby(sid).sum()     # radius in meters
    s[["turning", "sharp_curves"]] = s[["turning", "sharp_curves"]].fillna(0)


def _add_state_list(net, folder):
    """Fixes the state has already built or paid for on rural two-lane roads."""
    r = pd.read_csv(folder / "rural_road_risk.csv")
    mid = np.c_[(r.Begin_MP_Longitude + r.End_MP_Longitude) / 2,
                (r.Begin_MP_Latitude + r.End_MP_Latitude) / 2]
    sid = net.match(mid, r.Route_Name.map(base_route))
    r, sid = r[sid >= 0], sid[sid >= 0]
    s = net.seg
    s["on_state_list"] = s.index.isin(sid)
    for col, new in [("ELRS", "has_edge_strips"), ("CLRS", "has_center_strips"),
                     ("Curve_Deliniation", "has_curve_signs")]:
        done = r[col].isin(["Installed", "Planned and Funded"])
        s[new] = done.groupby(sid).any().reindex(s.index).fillna(False).astype(bool)


def attach(net, crashes):
    c = crashes.copy()
    c["segment"] = net.match(c[["lon", "lat"]].values, c.road, fallback=True)
    return c
