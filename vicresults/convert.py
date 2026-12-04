"""Lower house to upper house conversion at the same booths.

The upper house is counted by region, so there is no district split. To compare a party's
lower and upper house vote, take each lower house election-day booth (VotingCentre) and the
upper house count for the same polling place id. A venue that serves several districts is
counted once in the upper house, so its upper house votes are shared between those districts
in proportion to their lower house formal votes. Shares, and so conversion rates, are
unaffected by that split. The 2022 figures use the same method in the 2022 feed, for the
2026 booths that match a 2022 booth by name within the district.
"""
from __future__ import annotations

from collections import defaultdict

from .dashboard import Labels, _lh, _pp, _uh, _votes, norm


def _party(k: str) -> bool:
    return ":" not in k


def _sides(data: dict, L: Labels) -> dict:
    """{district: {booth name: (lf, {k: v}, cf, {k: v})}} for VotingCentre booths with both houses."""
    gnames: dict[int, str] = {}
    up: dict = {}
    for c in _uh(data):
        for g in (c.get("firstPreferences") or {}).get("group") or []:
            gi = g["groupIdentifier"]
            if gi.get("groupName"):
                gnames[gi["id"]] = gi["groupName"]
    for c in _uh(data):
        for p in _pp(c):
            pfp = p.get("firstPreferences") or {}
            f = _votes(pfp.get("formal"))
            if not f:
                continue
            v: dict = defaultdict(int)
            for g in pfp.get("group") or []:
                k = L.group(g["groupIdentifier"], gnames)
                if _party(k):
                    v[k] += _votes(g.get("groupVotes"))
            up[p["pollingPlaceIdentifier"]["id"]] = (f, dict(v))
    rows = []
    lf_by_id: dict = defaultdict(int)
    for c in _lh(data):
        dn = norm((c.get("pollingDistrictIdentifier") or {}).get("name") or c["contestIdentifier"]["contestName"])
        for p in _pp(c):
            pi = p["pollingPlaceIdentifier"]
            if pi.get("classification") not in ("VotingCentre", None) or pi.get("id") not in up:
                continue
            pfp = p.get("firstPreferences") or {}
            f = _votes(pfp.get("formal"))
            if not f:
                continue
            v: dict = defaultdict(int)
            for x in pfp.get("candidate") or []:
                k = L.cand(x["candidateIdentifier"])
                if _party(k):
                    v[k] += _votes(x)
            rows.append((dn, pi.get("name") or "", pi["id"], f, dict(v)))
            lf_by_id[pi["id"]] += f
    out: dict = defaultdict(dict)
    for dn, name, pid, f, v in rows:
        cf, cv = up[pid]
        share = f / lf_by_id[pid]
        keys = set(v)
        out[dn][norm(name)] = (name, f, v, cf * share, {k: cv.get(k, 0) * share for k in keys})
    return out


def conversion(cur: dict, base: dict | None, L: Labels | None = None) -> dict:
    L = L or Labels()
    now = _sides(cur, L)
    old = _sides(base or {}, L)
    r = lambda x: round(x, 1)
    booths, districts = [], {}
    for dn, bs in now.items():
        ob = old.get(dn, {})
        t = {"n": 0, "lf": 0, "cf": 0.0, "l": defaultdict(int), "c": defaultdict(float),
             "bn": 0, "blf": 0, "bcf": 0.0, "bl": defaultdict(int), "bc": defaultdict(float)}
        for nk, (name, lf, lv, cf, cv) in bs.items():
            row = {"n": name, "d": dn, "lf": lf, "cf": r(cf), "l": lv, "c": {k: r(v) for k, v in cv.items()}}
            t["n"] += 1; t["lf"] += lf; t["cf"] += cf
            for k, v in lv.items():
                t["l"][k] += v
            for k, v in cv.items():
                t["c"][k] += v
            o = ob.get(nk)
            if o:
                _, blf, blv, bcf, bcv = o
                row["b"] = {"lf": blf, "cf": r(bcf), "l": {k: blv.get(k, 0) for k in lv}, "c": {k: r(bcv.get(k, 0)) for k in lv}}
                t["bn"] += 1; t["blf"] += blf; t["bcf"] += bcf
                for k in lv:
                    t["bl"][k] += blv.get(k, 0)
                    t["bc"][k] += bcv.get(k, 0)
            booths.append(row)
        districts[dn] = {"n": t["n"], "lf": t["lf"], "cf": r(t["cf"]), "l": dict(t["l"]), "c": {k: r(v) for k, v in t["c"].items()},
                         "bn": t["bn"], "blf": t["blf"], "bcf": r(t["bcf"]), "bl": dict(t["bl"]), "bc": {k: r(v) for k, v in t["bc"].items()}}
    return {"districts": districts, "booths": booths}
