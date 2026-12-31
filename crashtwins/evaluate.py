"""Honest tests. Every choice was made on 2021-2023; 2024 to September 2026 is
only used to score the result. Run: python -m crashtwins test
"""
import json

import numpy as np

from .hours import HOURS_PER_BOX, box, county_clock, rain_effect, road_group, segment_clocks
from .model import RiskModel, count, features, neighbors, years_between
from .reasons import REASONS, evidence
from .twins import find_twins, mix, random_twin

TRAIN, TEST = (2017, 2023), (2024, 2026)


def share_covered(rate, miles, frac):
    """How much of each segment is inside the riskiest `frac` of road miles."""
    order = np.argsort(-(rate + 1e-12 * np.random.default_rng(0).random(len(rate))))
    before = np.r_[0, np.cumsum(miles[order])[:-1]]
    out = np.zeros(len(rate))
    out[order] = np.clip((frac * miles.sum() - before) / miles[order], 0, 1)
    return out


def caught(rate, miles, later, frac):
    return round(float(100 * (share_covered(rate, miles, frac) * later).sum() / later.sum()), 1)


def gap(a, b, miles, later, frac, draws=4000):
    """Points a beats b by, with a 95% range from resampling the crashes."""
    d = share_covered(a, miles, frac) - share_covered(b, miles, frac)
    d = d[np.repeat(np.arange(len(later)), later.astype(int))]
    pick = np.random.default_rng(1).integers(0, len(d), (draws, len(d)))
    return [round(float(100 * x), 1) for x in (d.mean(), *np.percentile(d[pick].mean(1), [2.5, 97.5]))]


def past_and_later(seg, crashes, near):
    """The pair the tested model learns from: 2017-2020 roads, 2021-2023 outcomes."""
    return (features(seg, crashes, 2017, 2020, near),
            count(crashes, len(seg), 2021, 2023, "serious"), years_between(2021, 2023))


def test_where(seg, crashes, near):
    miles, n = seg.miles.values, len(seg)
    x, y, yrs = past_and_later(seg, crashes, near)
    new = features(seg, crashes, *TRAIN, near)
    later = count(crashes, n, *TEST, "serious")
    short = np.maximum(miles, .1)
    past, serious = count(crashes, n, *TRAIN), count(crashes, n, *TRAIN, "serious")
    rates = {"Past serious crashes only": serious / short + 1e-9 * seg.cars.values,
             "Busiest roads": seg.cars.values.astype(float),
             "Counting every past crash": past / short,
             "Our model": RiskModel().fit(x, y, miles, yrs).predict(new)}
    ours = rates["Our model"]
    out = {"segments": n, "miles": round(miles.sum(), 1), "later_serious_crashes": int(later.sum()),
           "caught_percent": {k: {f"{int(f * 100)}%": caught(v, miles, later, f) for f in (.02, .05, .10)}
                              for k, v in rates.items()},
           "lead_at_10_percent": {k: gap(ours, v, miles, later, .10) for k, v in rates.items() if v is not ours}}
    every, y_every = count(crashes, n, *TEST), count(crashes, n, 2021, 2023)
    for k, v in [("Counting every past crash", past / short),
                 ("Our model", RiskModel().fit(x, y_every, miles, yrs).predict(new))]:
        out.setdefault("any_crash_caught_percent_at_10", {})[k] = caught(v, miles, every, .10)
    quiet = serious == 0
    q = {}
    for k in list(rates)[1:]:
        o = np.argsort(-np.where(quiet, rates[k], -1))
        q[k] = int(later[o[np.cumsum(miles[o]) <= 20]].sum())
    out["quiet_roads"] = dict(miles=round(miles[quiet].sum()), later=int(later[quiet].sum()), top_20_miles_caught=q,
                              by_chance=round(float(later[quiet].sum() * 20 / miles[quiet].sum()), 1))
    parts = {"traffic": ["log_cars"], "speed limits": ["speed"], "curves": ["turning", "sharp"],
             "crash history on the road": [c for c in x if c.startswith("here_")],
             "crash history nearby": [c for c in x if c.startswith("near_")]}
    out["without_one_part_at_10_percent"] = {
        k: caught(RiskModel(4).fit(x.drop(columns=c), y, miles, yrs).predict(new.drop(columns=c)), miles, later, .10)
        for k, c in parts.items()}
    return out


def test_when(seg, crashes, near):
    """Do the clocks predict the hour of later crashes?"""
    c = crashes[crashes.segment >= 0]
    out = {}
    for name, fit, new in [("choosing_2021_2023", (2017, 2020), (2021, 2023)), ("test_2024_2026", TRAIN, TEST)]:
        old = c[c.year.between(*fit)]
        for kind, severity in [("any", False), ("serious", True)]:
            later = c[c.year.between(*new) & (c.serious.eq(1) | (kind == "any"))]
            at = box(later)
            flat = np.r_[np.full(24, 5 / 7), np.full(24, 2 / 7)][at] / 24
            d = np.log(segment_clocks(seg, old, near, severity=severity)[later.segment, at])
            r = out.setdefault(name, {})[kind + "_crashes"] = {"crashes": len(later)}
            for k, v in [("no_clock", flat), ("one_county_clock", county_clock(old)[at])]:
                g = d - np.log(v)
                e = 1.96 * g.std() / len(g) ** .5
                r["times_better_than_" + k] = [round(float(np.exp(x)), 3) for x in (g.mean(), g.mean() - e, g.mean() + e)]
    # Which hours are busiest for crashes? Compare the predicted top hours with what came next.
    old, later = c[c.year.between(*TRAIN)], c[c.year.between(*TEST)]
    per_hour = segment_clocks(seg, old, near, severity=False) / HOURS_PER_BOX
    level = per_hour * HOURS_PER_BOX.sum()          # 1 = this road's average hour
    seen, hours = level[later.segment, box(later)], HOURS_PER_BOX / HOURS_PER_BOX.sum()
    weight = np.bincount(later.segment, minlength=len(seg))[:, None] * hours
    for label, low, high in [("called_quiet", 0, .6), ("called_average", .6, 1.4), ("called_busy", 1.4, 99)]:
        out[label] = round(float(((seen >= low) & (seen < high)).sum() / weight[(level >= low) & (level < high)].sum()), 2)
    return out


def test_reasons(seg, crashes, near):
    """When a segment is given a reason, does that kind of crash keep happening there?"""
    c = crashes[crashes.segment >= 0]
    ev, later = evidence(seg, c[c.year.between(*TRAIN)], near), c[c.year.between(*TEST)]
    n, group, rng = len(seg), road_group(seg), np.random.default_rng(0)
    total = np.bincount(later.segment, minlength=n)
    out = {}
    for r in REASONS:
        usual = later.groupby(group[later.segment])[r].mean()
        expect = np.array([usual[g] for g in group]) * total
        k = np.bincount(later.segment, later[r], n)
        out[r] = {}
        for level in ("own", "near"):
            ix = np.where(ev[r][level] > 1.3)[0]
            if expect[ix].sum() == 0:
                continue
            b = rng.integers(0, len(ix), (2000, len(ix)))
            q = k[ix][b].sum(1) / np.maximum(expect[ix][b].sum(1), 1e-9)
            lo, hi = np.percentile(q, [2.5, 97.5])
            out[r][level] = dict(segments=len(ix), later_crashes=int(k[ix].sum()),
                                 times_usual=round(float(k[ix].sum() / expect[ix].sum()), 2),
                                 range=[round(float(lo), 2), round(float(hi), 2)], held_up=bool(lo > 1))
    return out


def test_twins(seg, crashes, near):
    """Does a road's twin resemble it in ways the matching never saw: its kinds of crashes?"""
    c = crashes[crashes.segment >= 0]
    cols = ["curve", "ran_off", "intersection", "rear_end", "angle", "night", "dark_unlit", "wet"]
    old, new = c[c.year.between(*TRAIN)], c[c.year.between(*TEST)]
    serious = count(crashes, len(seg), *TRAIN, "serious")
    twin, _ = find_twins(seg, serious)
    n_old, m_old = mix(seg, old, cols)
    n_new, m_new = mix(seg, new, cols)
    rng = np.random.default_rng(0)
    use = (n_new >= 5) & (twin >= 0) & (n_old[twin] >= 5)
    off = lambda t: np.abs(m_new[use] - m_old[t[use]]).mean(1)
    ours = off(twin)
    by_chance = np.mean([off(random_twin(seg, serious, rng)) for _ in range(30)], axis=0)
    d = by_chance - ours
    b = d[rng.integers(0, len(d), (4000, len(d)))].mean(1)
    return dict(roads_compared=int(use.sum()), average_difference_from_twin=round(float(100 * ours.mean()), 1),
                average_difference_from_random_similar_road=round(float(100 * by_chance.mean()), 1),
                closer_by=[round(float(100 * x), 1) for x in (d.mean(), *np.percentile(b, [2.5, 97.5]))])


def run(net, crashes, folder, out):
    seg, near = net.seg, neighbors(net.seg)
    where = test_where(seg, crashes, near)
    r = dict(where=where, when=test_when(seg, crashes, near), reasons=test_reasons(seg, crashes, near),
             twins=test_twins(seg, crashes, near), rain=rain_effect(folder, crashes))
    out.mkdir(exist_ok=True)
    (out / "test_results.json").write_text(json.dumps(r, indent=1))
    return r
