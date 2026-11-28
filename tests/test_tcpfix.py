from vicresults import tcpfix


def _contest(name, booths):
    """booths: list of (fp dict, 2CP votes for A) for an A v B contest (labor v liberal)."""
    pps = []
    for i, (fp, va) in enumerate(booths):
        cands = [{"candidateIdentifier": {"id": j, "party": k}, "votes": v} for j, (k, v) in enumerate(fp.items())]
        f = sum(fp.values())
        pps.append({"pollingPlaceIdentifier": {"id": i, "name": f"B{i}"}, "firstPreferences": {"candidate": cands},
                    "twoCandidatePreferred": {"candidate": [
                        {"candidateIdentifier": {"id": 0, "party": "labor"}, "votes": va},
                        {"candidateIdentifier": {"id": 1, "party": "liberal"}, "votes": f - va}]}})
    return {"contestIdentifier": {"contestName": name},
            "twoCandidatePreferred": {"candidate": [{"candidateIdentifier": {"id": 0, "party": "labor"}},
                                                     {"candidateIdentifier": {"id": 1, "party": "liberal"}}]},
            "pollingPlaces": {"pollingPlace": pps}}


def test_fit_recovers_flows_and_estimates():
    true = {"greens": 0.8, "oneNation": 0.2}
    booths = []
    for i in range(40):
        fp = {"labor": 300 + 7 * i, "liberal": 350 - 3 * i, "greens": 80 + (i * 13) % 60, "oneNation": 60 + (i * 7) % 50}
        va = fp["labor"] + round(fp["greens"] * true["greens"] + fp["oneNation"] * true["oneNation"])
        booths.append((fp, va))
    ck = lambda x: x["candidateIdentifier"]["party"]
    fit = tcpfix.fit_flows([_contest("A", booths)], ("labor", "liberal"), ck, set(), lambda c: c["contestIdentifier"]["contestName"])
    assert fit["fitted"] and fit["booths"] == 40
    assert abs(fit["flows"]["greens"] - 0.8) < 0.02 and abs(fit["flows"]["oneNation"] - 0.2) < 0.02
    a, b = tcpfix.estimate({"labor": 100, "liberal": 100, "greens": 50, "oneNation": 50}, ("labor", "liberal"), fit["flows"])
    assert round(a) == 150 and round(b) == 150


def test_flows_are_bounded_and_short_names():
    assert tcpfix.party_key("ALP") == "labor" and tcpfix.party_key("GRN") == "greens" and tcpfix.party_key("ON") == "oneNation"
    coef = tcpfix._bounded_lstsq([[1, 0], [0, 1], [1, 1]], [2, -1, 1])
    assert all(0 <= c <= 1 for c in coef)
