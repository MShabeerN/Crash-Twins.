"""Quick checks that the data, model and map are sound. Run: python -m pytest"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from crashtwins import build, roads
from crashtwins.evaluate import caught
from crashtwins.hours import segment_clocks
from crashtwins.model import CountFormula, features, years_between
from crashtwins.reasons import REASONS, SHOW, evidence, fixes, why
from crashtwins.twins import find_twins

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def world():
    return build.prepare(ROOT / "data")


def test_both_directions_are_one_road():
    assert roads.base_route("R-VA   IS00095SB") == roads.base_route("R-VA   IS00095NB") == "R-VA IS00095"


def test_data_is_complete(world):
    _, c, _ = world
    assert len(c) >= 20116 and c.id.is_unique
    assert c.hour.notna().all()
    assert (c.segment >= 0).mean() > .99


def test_crashes_sit_on_their_segment(world):
    net, c, _ = world
    c = c[c.segment >= 0]
    p = roads.to_miles(c[["lon", "lat"]].values)
    gap = np.hypot(*(p - net.seg[["x", "y"]].values[c.segment]).T)
    # A segment is at most half a mile, so nothing should be far from its middle.
    assert gap.max() < .25 + roads.SAME_ROAD_MI + .01


def test_features_never_see_the_future(world):
    net, c, near = world
    changed = c.copy()
    changed.loc[changed.year >= 2021, "segment"] = 0
    a, b = (features(net.seg, x, 2017, 2020, near) for x in (c, changed))
    pd.testing.assert_frame_equal(a, b)


def test_count_formula_finds_a_known_effect():
    rng = np.random.default_rng(0)
    x = pd.DataFrame({"a": rng.normal(size=6000), "noise": rng.normal(size=6000)})
    y = rng.poisson(np.exp(-1 + .7 * x.a))
    m = CountFormula(penalty=1).fit(x, y, np.zeros(6000))
    assert m.coef[1] == pytest.approx(.7, abs=.06) and abs(m.coef[2]) < .05


def test_caught_is_all_or_nothing_at_the_edges():
    miles, later = np.ones(10), np.r_[np.ones(1), np.zeros(9)]
    assert caught(np.arange(10)[::-1], miles, later, .1) == 100
    assert caught(np.arange(10), miles, later, .1) == 0


def test_partial_last_year():
    assert years_between(2024, 2026) == pytest.approx(2.75, abs=.01)


def test_clocks_add_up(world):
    net, c, near = world
    p = segment_clocks(net.seg, c, near)
    assert np.allclose(p.sum(1), 1) and (p > 0).all()


def test_reasons_and_fixes(world):
    net, c, near = world
    ev = evidence(net.seg, c, near)
    for i in range(0, len(net.seg), 40):
        w = why(ev, i)
        assert len(w) <= 3 and all(r["times"] >= 1.3 for r in w)
        assert not {"impaired", "head_on"} & {r["reason"] for r in w}     # these failed testing
        for f in fixes(net.seg.loc[i], w):
            assert f["source"].startswith("https://")
    assert SHOW["own"] <= set(REASONS) and SHOW["near"] <= set(REASONS)


def test_no_fix_the_state_already_built(world):
    net, _, _ = world
    done = net.seg[net.seg.has_edge_strips].iloc[0]
    assert "Edge rumble strips" not in [f["fix"] for f in fixes(done, [{"reason": "ran_off"}])]


def test_twins_are_other_dangerous_roads(world):
    net, c, _ = world
    serious = np.bincount(c.segment[c.segment >= 0], c.serious[c.segment >= 0], len(net.seg))
    t, _ = find_twins(net.seg, serious)
    s, local = net.seg, (net.seg.kind != "IS").values
    assert (t >= 0).all() and (serious[t] > 0).all()
    assert (s.road.to_numpy(object)[t] != s.road.to_numpy(object))[local].all()


def test_map_matches_the_model():
    text = (ROOT / "web" / "data.js").read_text()
    d = json.loads(text[len("window.CRASH_TWINS="):].rstrip().rstrip(";"))
    t = pd.read_csv(ROOT / "outputs" / "segments.csv").set_index("segment").sort_index()
    assert len(d["rows"]) == len(d["shapes"]) == len(d["clocks"]) == len(t)
    assert [r["q"] for r in d["rows"]] == t.risk_rank.tolist()
    assert sum(r["k"] for r in d["rows"]) == t.serious.sum()
    p = np.array([x for s in d["shapes"] for x in s])
    assert p[:, 0].min() > -77.75 and p[:, 0].max() < -77.2 and p[:, 1].min() > 38.2 and p[:, 1].max() < 38.65


def test_no_personal_details_in_the_data():
    for f in (ROOT / "data").glob("*.csv"):
        head = f.open(encoding="utf-8").readline().upper()
        assert not any(w in head for w in ("PHONE", "EMAIL", "APPLICANT", "EDITOR", "CREATOR"))
