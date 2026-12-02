"""Leading party by township in six elections, 2016-2026, for the time-lapse.

``election_history.json``: per election (2016 president, 2018 mayors, 2020 president, 2022 mayors, 2024 president,
2026 mayors) the party that got the most votes in each hex. A hex's value comes from the votes of the townships in it,
spread like the lenses do (a township's votes go to its hexes in proportion to the weight each hex has), then the
party with the most votes in the hex wins. Different offices are compared on purpose: it is who led locally, not who won.

Parties: a candidate's party is the one that nominated them (see elections.py); 民眾黨 is counted from 2024 on and
every other party, 親民黨 and the independents included, shows as its own colour or as "其他".
"""

from __future__ import annotations

from collections import Counter, defaultdict

from ..core.store import load_interim, load_interim_payload, write_web
from .elections import PARTY, PARTY_ORDER, pid, sample_world
from .lenses import hex_weights, representative_cells

REQUIRES = ["world.json", "tw_boundaries", "cec_history", "cec_2022_local", "cec_2026_local"]
PRODUCES = ["election_history.json"]

CATS = [p for p in PARTY_ORDER if p != "npp"]  # kmt, dpp, tpp, ind, other
FRAMES = ["p2016", "l2018", "p2020", "l2022", "p2024", "l2026"]


def cat(party: str) -> str:
    """The party id of a Commission party name, with every party that is not listed as 其他 (the 時代力量 included)."""
    p = pid(party)
    return p if p in CATS else "other"


def _local_towns(data: dict) -> dict:
    """The 2022 / 2026 sources keep candidate parties on the county: {TOWNCODE: [(party id, votes, candidate key)]}.
    The key tells the candidates apart (a county's independents are separate candidates, not one party)."""
    party = {c: {x["no"]: cat(x["party"]) for x in v["candidates"]} for c, v in data["counties"].items()}
    return {g: [(party[t["county"]][c["no"]], c["votes"], f"{t['county']}:{c['no']}") for c in t["candidates"]] for g, t in data["towns"].items()}


def _history_towns(election: dict) -> dict:
    return {g: [(cat(c["party"]), c["votes"], f"{t['county']}:{c['no']}" if election["kind"] == "縣市長" else str(c["no"])) for c in t["candidates"]]
            for g, t in election["towns"].items()}


def build() -> None:
    world, bounds = sample_world()
    geoids = world["counties"]
    hist = load_interim("cec_history")["elections"]
    now, prev = load_interim("cec_2026_local"), load_interim("cec_2022_local")
    votes = {k: _history_towns(hist[k]) for k in ("p2016", "l2018", "p2020", "p2024")}
    votes["l2022"], votes["l2026"] = _local_towns(prev), _local_towns(now)
    meta = {k: {"name": hist[k]["name"], "kind": hist[k]["kind"], "date": hist[k]["date"]} for k in votes if k in hist}
    meta["l2022"] = {"name": "2022 縣市長", "kind": "縣市長", "date": prev["date"]}
    meta["l2026"] = {"name": "2026 縣市長", "kind": "縣市長", "date": now["date"]}

    # Weights: the 2026 electors of each township, spread to its hexes.
    electors = [now["towns"][g]["electors"] for g in geoids]
    rep = representative_cells(world, bounds, far=True)
    _people, weights, _area, _notes = hex_weights(world, electors, rep)
    owner = world["owner"]
    cells = [i for i, o in enumerate(owner) if o >= 0 and weights[i]]
    index = {g: k for k, g in enumerate(geoids)}

    frames = []
    for key in FRAMES:
        by_town = votes[key]
        # Township lead, for the count shown on the card.
        led = Counter(max(rows, key=lambda r: r[1])[0] for rows in by_town.values())  # the candidate with the most votes
        values = []
        for i in cells:
            tot: dict[str, float] = defaultdict(float)  # candidate key → votes in this hex
            party_of = {}
            for k, p in weights[i]:
                g = geoids[k]
                share = p / electors[k]  # this hex's share of the township
                for party, v, ck in by_town[g]:
                    tot[ck] += v * share
                    party_of[ck] = party
            values.append(CATS.index(party_of[max(tot, key=tot.get)]))
        frames.append({"id": key, **meta[key], "towns_led": {p: led.get(p, 0) for p in CATS if led.get(p, 0)}, "values": values})
        print(f"    {meta[key]['name']:10s} townships led: " + ", ".join(f"{p} {n}" for p, n in led.most_common()))

    cats = []
    for p in CATS:
        if p == "other":
            cats.append({"id": "other", "name": "其他政黨", "short": "其他", "color": "#b58ad6"})
        else:
            name = next(k for k, v in PARTY.items() if v[0] == p)
            cats.append({"id": p, "name": name, "short": PARTY[name][1], "color": PARTY[name][2]})
    write_web("election_history.json", {
        "note": "各六角格內得票最多的政黨；總統選舉與縣市長選舉是不同的選舉，比的是各地誰領先，不是誰當選。",
        "sources": ["cec_history", "cec_2022_local", "cec_2026_local"],
        "categories": cats, "cells": cells, "frames": frames,
    })


def check(web_dir) -> list[tuple[str, str]]:
    """election_history.json: every frame has one valid party index per listed land hex."""
    import json
    from pathlib import Path

    path = Path(web_dir) / "election_history.json"
    if not path.exists() or not (Path(web_dir) / "world.json").exists():
        return [("NOTE", "election_history.json not built")]
    d = json.loads(path.read_text())
    world = json.loads((Path(web_dir) / "world.json").read_text())
    n, k = world["grid"]["cols"] * world["grid"]["rows"], len(d["categories"])
    bad_cell = [c for c in d["cells"] if not 0 <= c < n or world["owner"][c] < 0]
    out = [("FAIL" if bad_cell else "PASS", f"election_history.json: {len(d['cells'])} land hexes, {len(d['frames'])} elections")]
    for f in d["frames"]:
        ok = len(f["values"]) == len(d["cells"]) and all(isinstance(v, int) and 0 <= v < k for v in f["values"])
        out.append(("PASS" if ok else "FAIL", f"election_history.json {f['id']}: {sum(f['towns_led'].values())} townships"))
    return out
