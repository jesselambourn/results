from vicresults.convert import conversion


def _cand(party, votes):
    return {"candidateIdentifier": {"id": hash(party) % 1000, "party": party, "name": party}, "votes": votes}


def _feed(lh_booths, uh_booths):
    lh = []
    for dist, booths in lh_booths.items():
        lh.append({"contestIdentifier": {"contestName": dist + " District"},
                   "pollingDistrictIdentifier": {"name": dist + " District"},
                   "pollingPlaces": {"pollingPlace": [
                       {"pollingPlaceIdentifier": {"id": pid, "name": name, "classification": "VotingCentre"},
                        "firstPreferences": {"formal": {"votes": f}, "candidate": [_cand("socialists", vs), _cand("labor", f - vs)]}}
                       for pid, name, f, vs in booths]}})
    uh = [{"contestIdentifier": {"contestName": "North Region"}, "firstPreferences": {"group": []},
           "pollingPlaces": {"pollingPlace": [
               {"pollingPlaceIdentifier": {"id": pid, "name": "x"},
                "firstPreferences": {"formal": {"votes": f}, "group": [
                    {"groupIdentifier": {"id": 1, "party": "socialists"}, "groupVotes": {"votes": vs}},
                    {"groupIdentifier": {"id": 2, "party": "labor"}, "groupVotes": {"votes": f - vs}}]}}
               for pid, f, vs in uh_booths]}}]
    return {"lowerHouse": {"mediaFeed": {"election": {"house": {"contests": {"contest": lh}}}}},
            "upperHouse": {"mediaFeed": {"election": {"senate": {"contests": {"contest": uh}}}}}}


def test_joint_booth_upper_votes_are_shared_by_lower_votes():
    cur = _feed({"A": [(1, "Hall", 300, 30), (2, "School", 100, 20)], "B": [(1, "Hall", 100, 10)]},
                [(1, 400, 32), (2, 100, 10)])
    c = conversion(cur, None)
    a, b = c["districts"]["a"], c["districts"]["b"]
    assert a["n"] == 2 and a["lf"] == 400 and a["cf"] == 400   # 300 of the hall's 400 plus the school's 100
    assert a["c"]["socialists"] == 34.0                          # 32 * 3/4 + 10
    assert b["cf"] == 100 and b["c"]["socialists"] == 8.0
    assert len(c["booths"]) == 3
