"""Find each road's dangerous twin: the most similar road with a serious crash on record."""
import numpy as np
from scipy.spatial import cKDTree

from .hours import road_group


def road_shape(seg):
    """What a road is like, ignoring its crashes. One step on any scale is a clear difference."""
    short = seg.miles.clip(lower=.05)
    return np.c_[np.log(seg.cars.clip(lower=20)), seg.speed / 10, np.log1p(seg.turning / short) / 2,
                 np.log1p(seg.sharp_curves / short), (seg.kind == "IS") * 5., (seg.kind == "SC") * .5]


def find_twins(seg, serious, choices=400):
    """Twin segment (or -1) and how different it is. 0 is identical."""
    x, pool = road_shape(seg), np.where(serious > 0)[0]
    dist, j = cKDTree(x[pool]).query(x, min(choices, len(pool)))
    j, road = pool[j], seg.road.to_numpy(object)
    xy, inter = seg[["x", "y"]].values, (seg.kind == "IS").values
    apart = np.hypot(*(xy[j] - xy[:, None]).transpose(2, 0, 1))
    # A different road. I-95 is the only interstate, so there use a stretch 2+ miles away.
    ok = np.where(inter[:, None], apart > 2, road[j] != road[:, None])
    first = ok.argmax(1)
    row = np.arange(len(seg))
    return np.where(ok.any(1), j[row, first], -1), np.where(ok.any(1), dist[row, first], np.inf)


def mix(seg, crashes, cols):
    c = crashes[crashes.segment >= 0]
    n = np.bincount(c.segment, minlength=len(seg))
    return n, np.column_stack([np.bincount(c.segment, c[k], len(seg)) for k in cols]) / np.maximum(n, 1)[:, None]


def random_twin(seg, serious, rng):
    """A random road of the same kind, to compare against."""
    g, pool = road_group(seg), np.where(serious > 0)[0]
    return np.array([rng.choice(pool[g[pool] == k]) for k in g])
