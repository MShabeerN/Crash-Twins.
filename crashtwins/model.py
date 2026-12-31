"""The risk score: how many serious crashes to expect on each segment.

Two models are averaged. One is a count formula you can read (negative
binomial). The other is boosted trees, which can pick up combinations.
Both see the road itself and its crash history, never anything from the
years being predicted.
"""
import numpy as np
import pandas as pd
import scipy.sparse as sp
from scipy.optimize import minimize
from scipy.spatial import cKDTree
from scipy.special import gammaln
from sklearn.ensemble import HistGradientBoostingRegressor

HISTORY = ["one", "serious", "injury", "impaired", "night", "ran_off", "intersection"]
LAST_DAY = pd.Timestamp("2026-09-30")


def years_between(start, end):
    """Years of data, allowing for 2026 stopping on September 30."""
    stop = min(pd.Timestamp(end, 12, 31), LAST_DAY)
    return ((stop - pd.Timestamp(start, 1, 1)).days + 1) / 365.25


def count(crashes, n, start, end, col="one"):
    q = crashes[crashes.year.between(start, end) & (crashes.segment >= 0)]
    return np.bincount(q.segment, weights=q[col], minlength=n)


def neighbors(seg, miles=.75):
    """Table that adds up each segment and everything within 0.75 miles."""
    i, j = cKDTree(seg[["x", "y"]].values).query_pairs(miles, output_type="ndarray").T
    n = np.arange(len(seg))
    return sp.csr_matrix((np.ones(2 * len(i) + len(seg)), (np.r_[i, j, n], np.r_[j, i, n])))


def features(seg, crashes, start, end, near=None):
    near = neighbors(seg) if near is None else near
    short, years = seg.miles.clip(lower=.05), years_between(start, end)
    f = pd.DataFrame({"log_cars": np.log(seg.cars.clip(lower=20)), "speed": seg.speed,
                      "turning": seg.turning / short, "sharp": seg.sharp_curves / short,
                      "interstate": (seg.kind == "IS") * 1., "secondary": (seg.kind == "SC") * 1.})
    for col in HISTORY:
        rate = count(crashes, len(seg), start, end, col) / years
        f["here_" + col] = np.log1p(rate / seg.miles.clip(lower=.1))
        f["near_" + col] = np.log1p(near @ rate / (near @ seg.miles.values))
    return f


class CountFormula:
    """Negative binomial regression with a ridge penalty."""

    def __init__(self, penalty=20.):
        self.penalty = penalty

    def fit(self, x, y, log_exposure):
        self.names = list(x)
        self.mean, self.sd = x.mean(), x.std() + 1e-9
        a = np.c_[np.ones(len(x)), (x - self.mean) / self.sd]

        def loss(p):
            b, r = p[:-1], np.exp(-p[-1])
            mu = np.exp(np.clip(a @ b + log_exposure, -15, 6))
            ll = (gammaln(y + r) - gammaln(r) + r * np.log(r / (r + mu)) + y * np.log(mu / (r + mu)))
            return -ll.sum() + self.penalty / 2 * (b[1:] ** 2).sum()

        start = np.r_[np.log(y.sum() / np.exp(log_exposure).sum()), np.zeros(a.shape[1] - 1), 0.]
        self.coef = minimize(loss, start, method="L-BFGS-B", options=dict(maxiter=300)).x[:-1]
        return self

    def predict(self, x, log_exposure):
        a = np.c_[np.ones(len(x)), (x - self.mean) / self.sd]
        return np.exp(np.clip(a @ self.coef + log_exposure, -15, 6))


class RiskModel:
    def __init__(self, seeds=8):
        self.seeds = seeds

    def fit(self, x, serious, miles, years):
        miles = np.asarray(miles)
        self.formula = CountFormula().fit(x, serious, np.log(miles * years))
        self.trees = [HistGradientBoostingRegressor(
            loss="poisson", max_depth=3, learning_rate=.04, max_iter=90, min_samples_leaf=40,
            l2_regularization=5, max_features=.5, random_state=s,
        ).fit(x, serious / (miles * years), sample_weight=miles) for s in range(self.seeds)]
        return self

    def predict(self, x):
        """Serious crashes per mile per year."""
        a = self.formula.predict(x, np.zeros(len(x)))
        b = np.mean([t.predict(x) for t in self.trees], axis=0)
        return (a + b) / 2
