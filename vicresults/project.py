"""Projected final primary votes for each lower house district.

For each vote type, the votes still to come are the 2022 count of that type, scaled by the change in
enrolment, less what has been counted so far (never below zero). Ordinary votes still to come are the
2022 votes at election day booths that have not reported yet.

The remaining votes of a type are split between candidates:
  - by the district's own counted share for that type, once at least OWN_MIN of that type is counted;
  - otherwise by the district's counted ordinary share times a party factor for that type. The factor is
    the party's share of that type over its ordinary share, from 2026 votes counted statewide in seats the
    party contests, or from 2022 when too little of the type is counted yet (absent votes, for example).
    A party with no factor gets 1.
"""
from __future__ import annotations

from collections import defaultdict

OWN_MIN = 1000      # counted votes of a type before a district's own split is trusted
STATE_MIN = 20000   # counted votes of a type statewide before 2026 factors are used
SCALE_RANGE = (0.6, 1.6)
LATE_TYPES = ("early", "postal", "absent", "provisional", "markedAsVoted")
ED_TYPES = ("absent", "provisional", "markedAsVoted")


def _agg(k: str) -> str:
    return "ind" if k.startswith("ind:") else k


def _factors(districts, cur: bool):
    """{type: {party: factor}} from counted (cur) or 2022 (not cur) votes."""
    fk, vk = ("f", "v") if cur else ("bf", "bv")
    tot = defaultdict(lambda: defaultdict(lambda: [0, 0, 0, 0]))  # t -> k -> [v_t, f_t, v_ord, f_ord]
    for d in districts:
        ty = {t["t"]: t for t in d.get("types") or []}
        o = ty.get("ordinary")
        if not o or not o.get(fk):
            continue
        keys = [_agg(c["k"]) for c in d["cands"]]
        for t, x in ty.items():
            if t == "ordinary" or not x.get(fk):
                continue
            seen = defaultdict(lambda: [0, 0])
            for k, vt, vo in zip(keys, x.get(vk) or [], o.get(vk) or []):
                seen[k][0] += vt
                seen[k][1] += vo
            for k, (vt, vo) in seen.items():
                if not cur and not (vt or vo):
                    continue  # the party did not run here in 2022
                a = tot[t][k]
                a[0] += vt; a[1] += x[fk]; a[2] += vo; a[3] += o[fk]
    out = {}
    for t, ks in tot.items():
        out[t] = {}
        for k, (vt, ft, vo, fo) in ks.items():
            if ft >= STATE_MIN and vo and fo and ft:
                out[t][k] = (vt / ft) / (vo / fo)
    return out


POSTAL_COUNTED = 0.925  # share of returned postal envelopes that reach the count (7 Dec 2026: districts plateau at 0.92-0.93)
POSTAL_FORMAL = 0.98


def project(districts: list[dict], pev: dict | None = None) -> None:
    """pev: {district name: {"app", "canc", "pret", "early"}} from the VEC postal and early voting summary
    (applications, cancellations, postal votes returned, early votes taken, by district of enrolment).
    With it, expected postal and early totals come from 2026 figures instead of 2022, and early votes
    beyond the district's own count (cast outside the district) are split half like its own early votes
    and half like absent votes.

    Adds d["proj"] = {"total", "rem": {type: votes}, "v": [...], "p": [...]} to each district."""
    counted = defaultdict(int)
    for d in districts:
        for t in d.get("types") or []:
            counted[t["t"]] += t["f"]
    f26, f22 = _factors(districts, True), _factors(districts, False)

    def factor(t, k):
        if counted[t] >= STATE_MIN and k in f26.get(t, {}):
            return f26[t][k]
        if k in f22.get(t, {}):
            return f22[t][k]
        return 1.0

    pev = {_agg(k).lower(): v for k, v in (pev or {}).items()}
    for d in districts:
        if not d.get("formal"):
            continue
        pv = pev.get(d["name"].lower())
        fr = d["formal"] / d["total"] if d.get("total") else 0.95
        n = len(d["cands"])
        keys = [_agg(c["k"]) for c in d["cands"]]
        ty = {t["t"]: t for t in d.get("types") or []}
        scale = 1.0
        if d.get("enrol") and d.get("bEnrol"):
            scale = min(max(d["enrol"] / d["bEnrol"], SCALE_RANGE[0]), SCALE_RANGE[1])
        o = ty.get("ordinary") or {}
        ord_share = [v / o["f"] for v in o["v"]] if o.get("f") else [c["v"] / d["formal"] for c in d["cands"]]

        def prior(t):
            """Share of a type not yet counted here: ordinary share x party factor, where the factor is this
            district's own 2022 ratio for the type (rescaled by the statewide change since 2022) when the
            party ran here in 2022, else the statewide factor. Blended with the district's own counted
            share of the type, weighted by how much is counted (OWN_MIN counted = equal weight)."""
            x = ty.get(t) or {}
            bo = o.get("bv") or []
            fac = []
            for i, k in enumerate(keys):
                f = factor(t, k)
                bt = (x.get("bv") or [0] * n)[i] if x.get("bv") else 0
                if x.get("bf") and o.get("bf") and i < len(bo) and bo[i] >= 100 and bt >= 30:
                    loc = (bt / x["bf"]) / (bo[i] / o["bf"])
                    chg = f / f22[t][k] if (counted[t] >= STATE_MIN and k in f26.get(t, {}) and k in f22.get(t, {})) else 1.0
                    f = loc * chg
                fac.append(f)
            sh = [s * f for s, f in zip(ord_share, fac)]
            tot = sum(sh) or 1.0
            sh = [v / tot for v in sh]
            if x.get("f"):
                w = x["f"] / (x["f"] + OWN_MIN)
                sh = [w * v / x["f"] + (1 - w) * p for v, p in zip(x["v"], sh)]
            return sh

        add = [0.0] * n
        rem = {}
        # election day booths not in yet
        wait = sum(b.get("bf") or 0 for b in d.get("booths") or [] if b.get("w") and not b.get("c"))
        if wait:
            r = wait * scale
            rem["ordinary"] = round(r)
            for i in range(n):
                add[i] += r * ord_share[i]
        # absent, provisional and marked-as-voted votes are cast on election day: scale them by the change
        # in election day votes (counted plus booths still out), not by enrolment, since the growth in
        # enrolment has gone to early voting
        ed_scale = scale
        if o.get("bf") and o.get("f"):
            ed_scale = min(max((o["f"] + (rem.get("ordinary") or 0)) / o["bf"], SCALE_RANGE[0]), SCALE_RANGE[1])
        for t in LATE_TYPES:
            x = ty.get(t) or {"f": 0, "v": [0] * n, "bf": 0}
            exp = (x.get("bf") or 0) * (ed_scale if t in ED_TYPES else scale)
            if pv and t == "early":
                exp = (pv.get("early") or 0) * fr
            elif pv and t == "postal":
                # the deadline has passed: districts where postals are finished have counted about 92.5% of
                # the envelopes returned (the rest rejected at the declaration check), about 98% of them formal
                exp = (pv.get("pret") or 0) * POSTAL_COUNTED * POSTAL_FORMAL
            r = max(0.0, exp - x["f"])
            if r < 1:
                continue
            if pv and t == "early":
                # early votes beyond the district's own count were mostly cast outside it: split half like
                # the district's own early votes and half like absent votes (in 2022 Thomastown, out of
                # district early votes ran VS-GRN -3.0, between home early +3.2 and absent -6.5)
                ab = prior("absent")
                own = [v / x["f"] for v in x["v"]] if x["f"] >= OWN_MIN else prior(t)
                sh = [(o + a) / 2 for o, a in zip(own, ab)]
                ood = x.get("ood") or {}
                if ood.get("f"):
                    # blend in the out-of-district early votes already counted here
                    w = ood["f"] / (ood["f"] + OWN_MIN)
                    sh = [w * v / ood["f"] + (1 - w) * p for v, p in zip(ood["v"], sh)]
            elif x["f"] >= OWN_MIN:
                sh = [v / x["f"] for v in x["v"]]
            else:
                sh = prior(t)
            rem[t] = round(r)
            for i in range(n):
                add[i] += r * sh[i]
        v = [c["v"] + a for c, a in zip(d["cands"], add)]
        total = sum(v)
        d["proj"] = {"total": round(total), "rem": rem, "v": [round(x) for x in v],
                     "p": [round(100 * x / total, 2) if total else None for x in v], "pev": bool(pv)}
