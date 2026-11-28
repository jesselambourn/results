"""Estimated two-candidate preferred counts for seats where the VEC is counting the wrong pair.

The feed only carries the VEC's own 2CP count. Where that pair is plainly wrong (for example the
VEC counts ALP v One Nation but the Liberals are second on first preferences), we estimate the
right pair from first preferences:

    estimate for A = A's first preferences + sum over every other party p of (p's votes x flow p -> A)

The flows are fitted from this year's own count: every election-day booth, in seats where the VEC
is counting the same pair, that has both first preferences and a 2CP count for the same ballots.
Flows are bounded to 0..1. Parties with few votes are pooled as "other".
"""
from __future__ import annotations

from typing import Any, Callable

# short names people use, mapped to feed party keys
SHORT = {"alp": "labor", "labor": "labor", "lib": "liberal", "liberal": "liberal", "grn": "greens",
         "greens": "greens", "on": "oneNation", "phon": "oneNation", "onenation": "oneNation",
         "nat": "nationals", "nats": "nationals", "nationals": "nationals", "vs": "socialists",
         "socialists": "socialists", "ind": "ind"}
MAJOR = ["labor", "liberal", "greens", "oneNation", "nationals", "socialists"]
MIN_BOOTHS = 20
# fallback when too few booths count the pair: share of each party's votes that goes to the left
# candidate of a left v right contest
LEFTISH = {"labor": 0.85, "greens": 0.8, "socialists": 0.85}


def party_key(s: str) -> str:
    t = "".join(ch for ch in str(s).lower() if ch.isalnum())
    return SHORT.get(t, s)


def group(k: str, pair: tuple[str, str]) -> str:
    if k in pair:
        return k
    if k.startswith("ind:"):
        k = "ind"
    return k if k in MAJOR else "other"


def _bounded_lstsq(X: list[list[float]], y: list[float]) -> list[float]:
    """Least squares with every coefficient held in 0..1 (small problems, so plain Python)."""
    n = len(X[0]) if X else 0
    fixed: dict[int, float] = {}
    for _ in range(n + 1):
        free = [j for j in range(n) if j not in fixed]
        if not free:
            break
        # normal equations on the free coefficients
        A = [[0.0] * len(free) for _ in free]
        b = [0.0] * len(free)
        for row, t in zip(X, y):
            r = t - sum(row[j] * v for j, v in fixed.items())
            for i, ji in enumerate(free):
                b[i] += row[ji] * r
                for k, jk in enumerate(free):
                    A[i][k] += row[ji] * row[jk]
        sol = _solve(A, b)
        worst, wj, wv = 0.0, None, None
        for i, j in enumerate(free):
            v = sol[i]
            over = -v if v < 0 else (v - 1 if v > 1 else 0)
            if over > worst:
                worst, wj, wv = over, j, (0.0 if v < 0 else 1.0)
        if wj is None:
            out = dict(fixed)
            out.update({j: sol[i] for i, j in enumerate(free)})
            return [out[j] for j in range(n)]
        fixed[wj] = wv
    return [fixed.get(j, 0.0) for j in range(n)]


def _solve(A, b):
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        if abs(M[p][c]) < 1e-9:
            for r in range(n):  # no information on this column: leave it at zero
                M[r][c] = 0.0
            M[c][c], M[c][n] = 1.0, 0.0
            continue
        M[c], M[p] = M[p], M[c]
        for r in range(n):
            if r != c and M[r][c]:
                f = M[r][c] / M[c][c]
                for k in range(c, n + 1):
                    M[r][k] -= f * M[c][k]
    return [M[i][n] / M[i][i] for i in range(n)]


def fit_flows(contests: list[dict], pair: tuple[str, str], ck: Callable[[dict], str],
              skip: set[str], name_of: Callable[[dict], str]) -> dict[str, Any]:
    """Fit flows (share of each party's votes that goes to pair[0]) from booths that count this pair."""
    a, b = pair
    rows: list[tuple[dict[str, int], int, int]] = []
    seats = []
    for c in contests:
        if name_of(c) in skip:
            continue
        t = (c.get("twoCandidatePreferred") or {}).get("candidate") or []
        if sorted(ck(x) for x in t) != sorted(pair):
            continue
        ida = {x["candidateIdentifier"]["id"] for x in t if ck(x) == a}
        used = 0
        for p in (c.get("pollingPlaces") or {}).get("pollingPlace") or []:
            pt = (p.get("twoCandidatePreferred") or {}).get("candidate") or []
            tt = sum((x.get("votes") or 0) for x in pt)
            fp: dict[str, int] = {}
            for x in (p.get("firstPreferences") or {}).get("candidate") or []:
                g = group(ck(x), pair)
                fp[g] = fp.get(g, 0) + (x.get("votes") or 0)
            f = sum(fp.values())
            if f < 50 or not tt or abs(tt - f) > 0.02 * f:
                continue  # skip tiny booths and booths whose 2CP doesn't cover the same ballots
            va = sum((x.get("votes") or 0) for x in pt if x["candidateIdentifier"]["id"] in ida)
            rows.append((fp, va, f))
            used += 1
        if used:
            seats.append(name_of(c))
    groups = sorted({g for fp, _, _ in rows for g in fp if g not in pair and fp[g]})
    if len(rows) < MIN_BOOTHS or not groups:
        return {"pair": list(pair), "flows": _fallback(pair), "booths": len(rows), "seats": seats, "fitted": False}
    X = [[fp.get(g, 0) for g in groups] for fp, _, _ in rows]
    y = [va - fp.get(a, 0) for fp, va, _ in rows]
    coef = _bounded_lstsq(X, y)
    flows = {g: round(v, 3) for g, v in zip(groups, coef)}
    errs = [((va - fp.get(a, 0) - sum(fp.get(g, 0) * flows[g] for g in groups)) / f) ** 2 for fp, va, f in rows]
    rmse = 100 * (sum(errs) / len(errs)) ** 0.5
    return {"pair": list(pair), "flows": flows, "booths": len(rows), "seats": seats, "fitted": True,
            "rmse": round(rmse, 2)}


def _fallback(pair):
    a, b = pair
    left_a = a in LEFTISH and b not in LEFTISH
    out = {}
    for g in MAJOR + ["ind", "other"]:
        if g in pair:
            continue
        to_left = LEFTISH.get(g, 0.25 if g in ("oneNation", "liberal", "nationals") else 0.5)
        out[g] = to_left if left_a else 1 - to_left
    return out


def estimate(votes: dict[str, int], pair: tuple[str, str], flows: dict[str, float]) -> tuple[float, float]:
    """votes: party key -> first preference votes. Returns estimated votes for (A, B)."""
    a, b = pair
    ea = eb = 0.0
    for k, v in votes.items():
        g = group(k, pair)
        if g == a:
            ea += v
        elif g == b:
            eb += v
        else:
            f = flows.get(g, flows.get("other", 0.5))
            ea += v * f
            eb += v * (1 - f)
    return ea, eb
