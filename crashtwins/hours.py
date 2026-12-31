"""When serious crashes happen on each segment.

A week is 48 boxes: 24 hours on weekdays and 24 on weekends. Few segments have
enough crashes to draw their own clock, so each one starts from the pattern of
similar roads and is adjusted by crashes within 0.75 miles.
"""
import numpy as np
import pandas as pd

HOURS_PER_BOX = np.r_[np.full(24, 365.25 * 5 / 7), np.full(24, 365.25 * 2 / 7)]    # per year
GROUPS = ["interstate", "busy", "small"]


def road_group(seg):
    return np.where(seg.kind == "IS", "interstate", np.where(seg.cars >= 10000, "busy", "small"))


def box(crashes):
    return (crashes.weekend * 24 + crashes.hour).astype(int).values


def smooth(v):
    """Blend each hour with the hour on either side."""
    v = np.asarray(v, float).reshape(-1, 2, 24)
    return (.25 * np.roll(v, 1, 2) + .5 * v + .25 * np.roll(v, -1, 2)).reshape(-1, 48)


def county_clock(crashes):
    v = smooth(np.bincount(box(crashes), minlength=48) + .5)[0]
    return v / v.sum()


def segment_clocks(seg, crashes, near, pull=1000, severity=True):
    """Share of each segment's serious crashes expected in each of the 48 boxes."""
    c = crashes[crashes.segment >= 0]
    county, group = county_clock(c), road_group(seg)
    start = {}
    for g in GROUPS:
        d = c[group[c.segment] == g]
        v = smooth(np.bincount(box(d), minlength=48))[0] + 200 * county
        start[g] = v / v.sum()
    base = np.array([start[g] for g in group])
    own = np.zeros((len(seg), 48))
    np.add.at(own, (c.segment.values, box(c)), 1)
    p = near @ smooth(own) + pull * base
    if severity:
        # Crashes at some hours turn out worse, late nights above all.
        hurt = smooth(np.bincount(box(c), c.serious, 48))[0]
        every = smooth(np.bincount(box(c), minlength=48))[0]
        overall = hurt.sum() / every.sum()
        p = p * (hurt + 100 * overall) / (every + 100)
    return p / p.sum(1, keepdims=True)


def hourly_rain(folder):
    """Rain in each hour at Stafford airport, in millimeters. The 2017 gauge was broken."""
    w = pd.read_csv(folder / "weather_hourly.csv", low_memory=False)
    # The 2:55 reading covers rain that fell from about 2:00 to 2:55.
    w["hour"] = (pd.to_datetime(w.valid) + pd.Timedelta(minutes=5)).dt.floor("h") - pd.Timedelta(hours=1)
    mm = pd.to_numeric(w.p01i, errors="coerce").groupby(w.hour).max() * 25.4
    return mm.loc["2018":"2026-09-30 23:00"].dropna()


def rain_effect(folder, crashes, draws=500):
    """How many times more crashes per hour in rain than in dry hours.

    Compares rainy and dry hours in the same month of the same year, at the same
    hour of day, on the same kind of day, so rush hour and season cancel out.
    """
    rain = hourly_rain(folder)
    when = crashes.date.dt.normalize() + pd.to_timedelta(crashes.hour, unit="h")
    h = pd.DataFrame({"mm": rain})
    h["all"] = when.value_counts().reindex(h.index).fillna(0)
    h["serious"] = when[crashes.serious == 1].value_counts().reindex(h.index).fillna(0)
    weekend = h.index.dayofweek >= 5
    out = {}
    for label, wet in [("rain", h.mm > .1), ("heavy_rain", h.mm > 2.5)]:
        use = (h.mm <= .1) | wet
        d, w = h[use], wet[use].values
        for col in ["all", "serious"]:
            # Serious crashes are rare, so compare them within a year, not a month.
            span = d.index.year * 100 + (d.index.month if col == "all" else 0)
            key = pd.factorize(span * 100 + d.index.hour * 2 + weekend[use])[0]
            day = pd.factorize(d.index.normalize())[0]
            y = d[col].values

            def ratio(weight):
                s = lambda v: np.bincount(key, v * weight)
                a, n1, b, n0 = s(y * w), s(w * 1.), s(y * ~w), s(~w * 1.)
                t = np.maximum(n1 + n0, 1e-9)
                return (a * n0 / t).sum() / (b * n1 / t).sum()

            rng = np.random.default_rng(0)
            boot = [ratio(rng.multinomial(day.max() + 1, np.full(day.max() + 1, 1 / (day.max() + 1)))[day])
                    for _ in range(draws)]
            out[f"{label}_{col}"] = [round(float(x), 2) for x in
                                     (ratio(np.ones(len(d))), *np.percentile(boot, [2.5, 97.5]))]
    out["share_of_hours_with_rain"] = round(float((h.mm > .1).mean()), 3)
    return out
