"""Why a segment is risky, and what has been proven to help.

A reason is given only when that kind of crash is clearly more common here than
on roads of the same kind. Small numbers are pulled toward the average first,
so two odd crashes can't create a reason.
"""
import numpy as np
import pandas as pd

from .hours import road_group

LIFT = 1.3          # at least 30% more common than on similar roads
OWN_MIN, OWN_PULL = 8, 15       # crashes needed on the segment itself
NEAR_MIN, NEAR_PULL = 15, 30    # crashes needed within 0.75 miles

REASONS = {
    "curve": "crashes on a curve", "ran_off": "cars running off the road",
    "head_on": "cars crossing the center line", "dark_unlit": "crashes in the dark with no street lights",
    "wet": "crashes on a wet road", "intersection": "crashes at an intersection",
    "angle": "cars turning or crossing into each other", "rear_end": "rear-end crashes",
    "night": "crashes at night", "impaired": "alcohol or drugs", "speeding": "speeding",
    "young": "young drivers", "deer": "deer",
}
# Only reasons that kept happening on the same roads in 2024-2026 are shown.
# Alcohol or drugs and crossing the center line did not, so they are left out.
# Alcohol does follow the clock, so the map shows it by hour instead.
SHOW = {"own": {"curve", "ran_off", "dark_unlit", "wet", "intersection", "angle", "rear_end", "speeding", "young", "deer"},
        "near": {"ran_off", "dark_unlit", "intersection", "young", "deer"}}
FHWA = "https://highways.dot.gov/safety/proven-safety-countermeasures/"
CURVE = ("High-grip road surface on the curve", "up to 48% fewer injury crashes on curves", FHWA + "pavement-friction-management")
ARROWS = ("Arrow signs along the curve", "25% fewer night crashes, 16% fewer fatal and injury crashes", FHWA + "enhanced-delineation-horizontal-curves")
EDGE = ("Edge rumble strips", "13 to 51% fewer run-off-road fatal and injury crashes, on two-lane rural roads", FHWA + "longitudinal-rumble-strips-and-stripes-two-lane-roads")
LIGHT = ("Street lighting", "28% fewer night injury crashes on highways; 33 to 38% fewer night crashes at intersections", FHWA + "lighting")
TURN = ("Left-turn or right-turn lanes", "28 to 48% fewer crashes with left-turn lanes, 14 to 26% with right-turn lanes", FHWA + "dedicated-left-and-right-turn-lanes-intersections")
GRIP = ("High-grip road surface", "up to 20% fewer crashes at intersections and 48% fewer injury crashes on curves", FHWA + "pavement-friction-management")


def evidence(seg, crashes, near):
    """For every reason: how common it is here compared with similar roads."""
    c = crashes[crashes.segment >= 0]
    n, group = len(seg), road_group(seg)
    total = np.bincount(c.segment, minlength=n).astype(float)
    out = {"crashes_here": total, "crashes_near": near @ total}
    for r in REASONS:
        usual = pd.Series(group).map(c.groupby(group[c.segment])[r].mean()).values
        k = np.bincount(c.segment, c[r], n)
        own = (k + OWN_PULL * usual) / (total + OWN_PULL) / usual
        # Nearby roads can be of other kinds, so each is compared with its own kind.
        wide = (near @ k + NEAR_PULL * usual) / (near @ (total * usual) + NEAR_PULL * usual)
        out[r] = dict(count=k, usual=usual, own=np.where(total >= OWN_MIN, own, 0),
                      near=np.where((total < OWN_MIN) & (near @ total >= NEAR_MIN), wide, 0), near_count=near @ k)
    return out


def why(ev, i, limit=3):
    """Up to three reasons for segment i, strongest first. The area counts only if the road has little record."""
    for level, count, total in [("own", "count", "crashes_here"), ("near", "near_count", "crashes_near")]:
        found = [(ev[r][level][i], r) for r in SHOW[level] if ev[r][level][i] > LIFT]
        if found:
            return [dict(reason=r, text=REASONS[r], times=round(float(x), 1), count=int(ev[r][count][i]),
                         of=int(ev[total][i]), where="here" if level == "own" else "nearby")
                    for x, r in sorted(found, reverse=True)[:limit]]
    return []


def fixes(row, reasons, limit=3):
    """Proven fixes that match the reasons, skipping any the state has built or funded."""
    names, out = [r["reason"] for r in reasons], []
    fast_road = row.kind == "IS"
    if "curve" in names:
        out += [CURVE] + ([] if row.has_curve_signs else [ARROWS])
    # Rumble strip results come from two-lane rural roads, so suggest them only
    # where the state's list confirms the road is one.
    if "ran_off" in names and row.on_state_list and not row.has_edge_strips:
        out.append(EDGE)
    if "dark_unlit" in names:
        out.append(LIGHT)
    if not fast_road and {"angle", "intersection"} & set(names):
        out.append(TURN)
    if "wet" in names and CURVE not in out:
        out.append(GRIP)
    return [dict(fix=a, effect=b, source=c) for a, b, c in out[:limit]]
