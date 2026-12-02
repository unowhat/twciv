"""The 2026 local elections on the map: who won each county, how each township voted, what changed since 2022,
and the nuclear power referendum held the same day.

Two files:

* ``elections.json``: the results as tables (nation, the 22 counties, the 368 townships, the referendum), read by
  the elections extension (city banners, panels, the election advisor).
* ``election_lenses.json``: the same numbers per hex, in the lenses.json shape; the app appends them to the lens
  list as the group 選舉.

Townships are put on hexes the way lenses.py does it (seven sample points per hex, a township's weight spread over
the hexes its points fall in), with each township's number of electors as its weight, so a hex shared by two
townships shows their elector-weighted mean, and a categorical lens shows the option with the most votes in it.

Parties: the Commission's party name of each candidate. A candidate's party is the one that nominated them (推薦之政黨);
"無黨籍及未經政黨推薦" covers independents whoever backs them. Colours are presentation only.
"""

from __future__ import annotations

import json
import math
from collections import Counter

from ..core.geo import MapProjection, Shape, ShapeIndex
from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web
from .lenses import hex_weights, representative_cells, spread

REQUIRES = ["world.json", "tw_boundaries", "cec_2026_local", "cec_2022_local", "cec_2026_referendum"]
PRODUCES = ["elections.json", "election_lenses.json"]

SRC, SRC_PREV, SRC_REF = "cec_2026_local", "cec_2022_local", "cec_2026_referendum"
IND = "無黨籍及未經政黨推薦"
# Commission party name → (id, short name, colour). Any other party is shown as "other".
PARTY = {
    "中國國民黨": ("kmt", "國民黨", "#2f6fd0"),
    "民主進步黨": ("dpp", "民進黨", "#1f9d49"),
    "台灣民眾黨": ("tpp", "民眾黨", "#28c7c7"),
    "時代力量": ("npp", "時代力量", "#f2c100"),
    IND: ("ind", "無黨籍", "#9a9aa8"),
}
OTHER = ("other", "其他政黨", "#b58ad6")
PARTY_ORDER = ["kmt", "dpp", "tpp", "npp", "ind", "other"]

# Counts that a court has been asked to recount (聲請驗票) and that had not been recounted when this was written. The
# status comes from news reports, not from a downloaded file, so it is dated; remove an entry once its recount is done.
RECOUNTS_AS_OF = "2026-12-02"
RECOUNTS = {
    "10009": {"date": "2026-12-07", "margin_votes": 173, "note": "雲林縣長選舉聲請重新驗票，預定 12/7 驗票，結果未定"},
    "10015": {"date": "2026-12-04", "margin_votes": 357, "note": "花蓮縣長選舉聲請重新驗票，預定 12/4 驗票，結果未定"},
}

COUNT_NOTE = "中選會開票當晚的計票結果，正式結果以中選會公告為準。"
PARTY_NOTE = "政黨為候選人登記的推薦政黨；「無黨籍」含未經政黨推薦而獲政黨支持的候選人。"


def pid(party: str) -> str:
    return PARTY.get(party, OTHER)[0]


def party_table(used: set[str]) -> list[dict]:
    """[{id, name, short, color}] for the party ids in `used`, in display order."""
    full = {v[0]: k for k, v in PARTY.items()}
    out = []
    for p in PARTY_ORDER:
        if p not in used:
            continue
        _, short, color = OTHER if p == "other" else PARTY[full[p]]
        out.append({"id": p, "name": "其他政黨" if p == "other" else full[p], "short": short, "color": color})
    return out


def ranked(cands: list[dict]) -> list[dict]:
    return sorted(cands, key=lambda c: (-c["votes"], c["no"]))


def share(a, b, digits=4):
    return round(a / b, digits) if a is not None and b else None


def sample_world() -> tuple[dict, dict]:
    """The published world.json as the `_world` shape lenses.py expects, with the seven township samples of every
    Taiwanese hex recomputed from the boundary file (the same points world.py uses)."""
    web = json.loads((WEB_DATA / "world.json").read_text())
    bounds = load_interim("tw_boundaries")
    proj, grid = MapProjection(**web["projection"]), HexGrid(**web["grid"])
    geoids = [c["geoid"] for c in web["counties"]]
    rings = {t["geoid"]: t["rings"] for t in bounds["counties"]}
    idx = ShapeIndex([Shape([[proj(lon, lat) for lon, lat in r] for r in rings[g]]) for g in geoids], cell_km=60)
    r = grid.radius
    offsets = [(0.0, 0.0)] + [(0.6 * r * math.cos(math.radians(60 * k - 30)), 0.6 * r * math.sin(math.radians(60 * k - 30)))
                              for k in range(6)]
    samples: list[list[int]] = [[] for _ in range(grid.size)]
    for i, o in enumerate(web["owner"]):
        if o >= 0:
            cx, cy = grid.center(*grid.col_row(i))
            samples[i] = [idx.locate(cx + dx, cy + dy) for dx, dy in offsets]
            if max(samples[i]) < 0 and web["county"][i] >= 0:
                samples[i][0] = web["county"][i]  # a hex whose points all miss the outlines keeps its published township
    world = {"projection": web["projection"], "grid": web["grid"], "owner": web["owner"],
             "states": [s["fips"] for s in web["states"]], "counties": geoids, "county_samples": samples}
    return world, bounds


# ---------------------------------------------------------------- tables


def county_record(code: str, c: dict, prev: dict, ref: dict, towns: list[dict]) -> dict:
    order = ranked(c["candidates"])
    win = [x for x in c["candidates"] if x["elected"]]
    if len(win) != 1 or win[0] is not order[0]:
        raise ValueError(f"{c['name']}: expected one elected candidate with the most votes")
    w, second = order[0], order[1] if len(order) > 1 else None
    pw = next(x for x in prev["candidates"] if x["elected"])
    porder = ranked(prev["candidates"])
    seats = sorted(c["council_party_seats"], key=lambda s: (-s["seats"], PARTY_ORDER.index(pid(s["party"]))))
    return {
        "id": code, "name": c["name"], "office": c["office"],
        "candidates": [{"no": x["no"], "name": x["name"], "party": pid(x["party"]), "party_name": x["party"],
                        "votes": x["votes"], "pct": x["pct"], "elected": x["elected"]} for x in order],
        "winner": {"name": w["name"], "party": pid(w["party"]), "party_name": w["party"], "votes": w["votes"], "pct": w["pct"]},
        "runner_up": None if second is None else {"name": second["name"], "party": pid(second["party"]),
                                                  "party_name": second["party"], "votes": second["votes"], "pct": second["pct"]},
        "margin": None if second is None else round(w["pct"] - second["pct"], 2),
        "margin_votes": None if second is None else w["votes"] - second["votes"],
        "electors": c["electors"], "ballots": c["ballots"], "invalid": c["invalid"], "turnout": c["turnout"],
        "prev": {
            "date": prev["date"], "winner": {"name": pw["name"], "party": pid(pw["party"]), "party_name": pw["party"], "pct": pw["pct"]},
            "margin": round(porder[0]["pct"] - porder[1]["pct"], 2) if len(porder) > 1 else None,
            "turnout": prev["turnout"],
        },
        "recount": RECOUNTS.get(code),  # a recount has been asked for: the winner is not final
        "flipped": pid(pw["party"]) != pid(w["party"]),  # the winner's party differs from the 2022 winner's
        "same_person": pw["name"] == w["name"],
        "turnout_change": round(c["turnout"] - prev["turnout"], 2),
        "council": {"total": sum(s["seats"] for s in seats),
                    "seats": [{"party": pid(s["party"]), "party_name": s["party"], "seats": s["seats"]} for s in seats],
                    "votes": [{"party": pid(v["party"]), "party_name": v["party"], "votes": v["votes"], "pct": v["pct"]}
                              for v in c["council_party_votes"][:6]]},
        "referendum": {"agree": ref["agree"], "disagree": ref["disagree"], "agree_share": share(ref["agree"], ref["valid"]),
                       "turnout": ref["turnout"]},
        "towns_led": dict(Counter(t["lead"] for t in towns).most_common()),
        "towns": len(towns),
    }


def town_record(g: str, t: dict, county: dict, pt: dict | None, pcounty: dict | None, ref: dict | None) -> dict:
    """One township: the leading candidate, the two big parties' shares, and the same for 2022."""
    party = {c["no"]: c["party"] for c in county["candidates"]}
    name = {c["no"]: c["name"] for c in county["candidates"]}
    order = ranked(t["candidates"])
    lead, second = order[0], order[1] if len(order) > 1 else None

    def of(cands, parties, wanted):
        # A party's share: its candidate's (no party nominates two candidates for one seat).
        hits = [c for c in cands if parties[c["no"]] == wanted]
        return hits[0]["pct"] if len(hits) == 1 else None

    rec = {
        "id": g, "name": t["name"], "city": t["county"],
        "lead": pid(party[lead["no"]]), "lead_name": name[lead["no"]], "lead_pct": lead["pct"],
        "margin": None if second is None else round(lead["pct"] - second["pct"], 2),
        "dpp": of(t["candidates"], party, "民主進步黨"), "kmt": of(t["candidates"], party, "中國國民黨"),
        "electors": t["electors"], "turnout": t["turnout"],
        "prev_lead": None, "prev_dpp": None, "prev_kmt": None, "prev_turnout": None,
        "ref_agree": None if ref is None else share(ref["agree"], ref["valid"]),
    }
    if pt is not None and pcounty is not None:
        pparty = {c["no"]: c["party"] for c in pcounty["candidates"]}
        rec.update(prev_lead=pid(pparty[ranked(pt["candidates"])[0]["no"]]),
                   prev_dpp=of(pt["candidates"], pparty, "民主進步黨"), prev_kmt=of(pt["candidates"], pparty, "中國國民黨"),
                   prev_turnout=pt["turnout"])
    return rec


def flip_category(t: dict) -> str | None:
    a, b = t["prev_lead"], t["lead"]
    if a is None:
        return None
    if a == b:
        return {"kmt": "hold_kmt", "dpp": "hold_dpp"}.get(b, "hold_other")
    return {"dpp": "to_dpp", "kmt": "to_kmt"}.get(b, "to_other")


FLIPS = [
    {"id": "to_dpp", "name": "轉為民進黨領先", "color": "#0c7a30"},
    {"id": "hold_dpp", "name": "民進黨維持領先", "color": "#9fd4a8"},
    {"id": "to_kmt", "name": "轉為國民黨領先", "color": "#1747a6"},
    {"id": "hold_kmt", "name": "國民黨維持領先", "color": "#a9c3ee"},
    {"id": "to_other", "name": "轉為其他政黨或無黨籍領先", "color": "#8a4fc0"},
    {"id": "hold_other", "name": "其他政黨或無黨籍維持領先", "color": "#c9c9d3"},
]
BLUE_GREEN = ["#123f94", "#2f6fd0", "#8fb2e8", "#f3efe2", "#9ad3a4", "#1f9d49", "#0b6b2b"]


# ---------------------------------------------------------------- build


def build() -> None:
    p26, p22, pref = (load_interim_payload(s) for s in (SRC, SRC_PREV, SRC_REF))
    now, prev, ref = p26["data"], p22["data"], pref["data"]
    world, bounds = sample_world()
    geoids = world["counties"]
    if set(geoids) != set(now["towns"]):
        raise ValueError("the election's townships are not the map's 368 townships")

    towns = {g: town_record(g, now["towns"][g], now["counties"][now["towns"][g]["county"]], prev["towns"].get(g),
                            prev["counties"].get(now["towns"][g]["county"]), ref["towns"].get(g)) for g in geoids}
    order = [s["fips"] for s in sorted(bounds["states"], key=lambda s: s["fips"])]
    cities = [county_record(c, now["counties"][c], prev["counties"][c], ref["counties"][c],
                            [t for t in towns.values() if t["city"] == c]) for c in order]
    cities.sort(key=lambda c: -c["electors"])

    # --- nation -----------------------------------------------------------------------------------------------
    seats, prev_seats = Counter(c["winner"]["party"] for c in cities), Counter(c["prev"]["winner"]["party"] for c in cities)
    votes = Counter()
    for v in now["nation"]["mayor_party_votes"]:
        votes[pid(v["party"])] += v["votes"]
    total_votes = sum(votes.values())
    used = set(seats) | set(prev_seats) | {t["lead"] for t in towns.values()} | {t["prev_lead"] for t in towns.values() if t["prev_lead"]}
    council = Counter()
    for s in now["nation"]["council_party_seats"]:
        council[pid(s["party"])] += s["seats"]
    used |= set(council)
    electors, ballots = sum(c["electors"] for c in cities), sum(c["ballots"] for c in cities)
    pe, pb = sum(c["electors"] for c in prev["counties"].values()), sum(c["ballots"] for c in prev["counties"].values())
    nation = {
        "mayors": [{"party": p, "seats": seats.get(p, 0), "prev_seats": prev_seats.get(p, 0), "votes": votes.get(p, 0),
                    "pct": round(100 * votes.get(p, 0) / total_votes, 2)} for p in PARTY_ORDER if p in used],
        "council": [{"party": p, "seats": council.get(p, 0)} for p in PARTY_ORDER if council.get(p)],
        "council_total": sum(council.values()),
        "electors": electors, "ballots": ballots, "turnout": round(100 * ballots / electors, 2),
        "prev_turnout": round(100 * pb / pe, 2),
        "flipped": [c["id"] for c in cities if c["flipped"]],
        "closest": [c["id"] for c in sorted(cities, key=lambda c: c["margin"])[:5]],
        "towns_led": dict(Counter(t["lead"] for t in towns.values()).most_common()),
    }
    rn = ref["nation"]
    referendum = {
        "case": ref["case"], "question": ref["question"], "date": ref["date"], "result": rn["result"],
        "agree": rn["agree"], "disagree": rn["disagree"], "agree_share": share(rn["agree"], rn["valid"]),
        "valid": rn["valid"], "invalid": rn["invalid"], "electors": rn["electors"], "turnout": rn["turnout"],
        "agree_of_electors": rn["agree_of_electors"],
        "rule": "有效同意票多於不同意票，且有效同意票達投票權人總額四分之一以上，即為通過。",
        "counties_agree": sum(1 for c in cities if c["referendum"]["agree_share"] > 0.5),
        "towns_agree": sum(1 for t in towns.values() if (t["ref_agree"] or 0) > 0.5),
    }
    doc = {
        "election": {"name": now["name"], "date": now["date"], "data_time": now["data_time"], "stations": now["stations"],
                     "recounts_as_of": RECOUNTS_AS_OF,
                     "note": COUNT_NOTE, "party_note": PARTY_NOTE, "source": SRC,
                     "prev": {"name": prev["name"], "date": prev["date"], "source": SRC_PREV}},
        "parties": party_table(used),
        "nation": nation,
        "cities": cities,
        "towns": [towns[g] for g in geoids],
        "referendum": {**referendum, "source": SRC_REF},
    }
    write_web("elections.json", doc)
    for p in nation["mayors"]:
        print(f"    {p['party']:6s} seats {p['seats']:2d} (2022: {p['prev_seats']:2d})  votes {p['pct']}%")
    print(f"    flipped: {', '.join(c['name'] + ' ' + c['prev']['winner']['party'] + '→' + c['winner']['party'] for c in cities if c['flipped'])}")
    print(f"    turnout {nation['turnout']}% (2022: {nation['prev_turnout']}%); referendum agree {referendum['agree_share']:.1%} → {referendum['result']}")

    # --- hexes ------------------------------------------------------------------------------------------------
    weightsrc = [towns[g]["electors"] for g in geoids]
    rep = representative_cells(world, bounds, far=True)
    people, weights, _area, notes = hex_weights(world, weightsrc, rep)
    on_hexes = sum(p for p in people if p)
    names = {g: towns[g]["name"] for g in geoids}
    print(f"    electors on hexes {on_hexes:,.0f} of {electors:,} ({on_hexes / electors:.4%}); "
          f"{len(notes['placed'])} unsampled townships placed by their centre: {', '.join(names[geoids[k]] for k in notes['placed'])}")
    if notes["lost"]:
        print(f"    ! townships not on the map: {', '.join(names[geoids[k]] for k in notes['lost'])}")

    def col(fn):
        return [fn(towns[g]) for g in geoids]

    def categorical(tvals: list, ids: list[str]) -> list:
        """Per hex: the category with the most elector weight among the townships in it."""
        out = [None] * len(weights)
        for i, parts in enumerate(weights):
            tot = Counter()
            for k, p in parts:
                if tvals[k] is not None:
                    tot[tvals[k]] += p
            if tot:
                out[i] = ids.index(max(tot, key=lambda c: (tot[c], -ids.index(c))))
        return out

    def lead_by_votes() -> list:
        """Per hex: the party id with the most votes, each township's votes spread like its electors."""
        ids = [p["id"] for p in doc["parties"]]
        out = [None] * len(weights)
        for i, parts in enumerate(weights):
            tot = Counter()
            for k, p in parts:
                t = now["towns"][geoids[k]]
                party = {c["no"]: pid(c["party"]) for c in now["counties"][t["county"]]["candidates"]}
                for c in t["candidates"]:
                    tot[party[c["no"]]] += c["votes"] * p / t["electors"]
            if tot:
                out[i] = max(tot, key=lambda c: (tot[c], -ids.index(c)))
        return out

    def no_pair(key_a, key_b) -> list[str]:
        """Counties where the two shares are not both available (a party ran no candidate)."""
        return [c["name"] for c in cities if not any(t[key_a] is not None and t[key_b] is not None
                                                     for t in towns.values() if t["city"] == c["id"])]

    lead_ids = lead_by_votes()
    parties = [p for p in doc["parties"] if p["id"] in set(lead_ids)]  # the parties that lead at least one hex
    lead_vals = [None if v is None else [p["id"] for p in parties].index(v) for v in lead_ids]
    bg = col(lambda t: None if t["dpp"] is None or t["kmt"] is None else t["dpp"] - t["kmt"])
    flip_ids = [f["id"] for f in FLIPS]
    flips = categorical(col(flip_category), flip_ids)
    flip_cats = [f for f in FLIPS if flip_ids.index(f["id"]) in set(flips)]
    flips = [None if v is None else [f["id"] for f in flip_cats].index(flip_ids[v]) for v in flips]
    date, pdate = now["date"].replace("-", "/"), prev["date"].replace("-", "/")
    vintage = f"{date} 投票，中選會計票資料時間 {now['data_time']}"
    base = {"group": "elections", "scale": "linear", "higher_is": "neutral"}
    lenses = [
        {**base, "id": "elec_lead", "name": "領先政黨", "icon": "l-elec-lead", "emoji": "🗳️", "format": "category",
         "unit": "縣市長選舉得票最多的政黨", "source": SRC,
         "categories": [{"id": p["id"], "name": p["short"], "color": p["color"]} for p in parties],
         "ramp": [p["color"] for p in parties], "domain": [0, len(parties) - 1], "values": lead_vals,
         "description": f"{date} 縣市長選舉各地得票最多的政黨。這是當地誰領先，不是誰當選。",
         "note": COUNT_NOTE},
        {**base, "id": "elec_margin", "name": "綠藍差距", "icon": "l-elec-margin", "emoji": "⚖️", "format": "pp",
         "unit": "民進黨得票率 − 國民黨得票率（百分點）", "source": SRC, "ramp": BLUE_GREEN, "domain": [-40, 40],
         "values": spread(weights, bg, 2),
         "description": f"{date} 縣市長選舉民進黨得票率減國民黨得票率：綠色偏綠、藍色偏藍。"
                        f"兩黨沒有都提名的縣市不顯示（{'、'.join(no_pair('dpp', 'kmt')) or '無'}）。",
         "note": COUNT_NOTE},
        {**base, "id": "elec_flip", "name": "政黨變化", "icon": "l-elec-flip", "emoji": "🔄", "format": "category",
         "unit": f"與 {pdate[:4]} 年相比，縣市長選舉的領先政黨", "source": SRC_PREV,
         "categories": flip_cats, "ramp": [f["color"] for f in flip_cats], "domain": [0, len(flip_cats) - 1], "values": flips,
         "description": f"各地縣市長選舉的領先政黨，{date[:4]} 年與 {pdate[:4]} 年相比。深色是換了政黨的地方。",
         "note": "以候選人登記的政黨比較，同一人換黨籍也算變化。" + COUNT_NOTE},
        {**base, "id": "elec_turnout", "name": "投票率", "icon": "l-elec-turnout", "emoji": "🙋", "format": "pct",
         "unit": "縣市長選舉投票數 ÷ 選舉人數", "source": SRC,
         "ramp": ["#1a1033", "#43307a", "#6f5bb5", "#a08fdc", "#d2c8f2", "#f7f3ff"],
         "values": spread(weights, col(lambda t: None if t["turnout"] is None else t["turnout"] / 100), 4),
         "description": f"{date} 縣市長選舉的投票率。選舉人以戶籍計算，人在外地的多，投票率就低（例如金門）。",
         "note": COUNT_NOTE},
        {**base, "id": "ref_nuclear", "name": "核電公投", "icon": "l-ref-nuclear", "emoji": "☢️", "format": "pct",
         "unit": f"公投第 {ref['case']} 案同意票 ÷ 有效票", "source": SRC_REF,
         "ramp": ["#0d6b63", "#4fb3a5", "#c5e8df", "#f3efe2", "#f6cf8a", "#e8912d", "#a84a0a"], "domain": [0.3, 0.7],
         "values": spread(weights, col(lambda t: t["ref_agree"]), 4),
         "description": f"公投第 {ref['case']} 案「{ref['question']}」的同意率。全國 {share(rn['agree'], rn['valid']):.1%} 同意，{rn['result']}。",
         "note": "中選會計票結果，正式結果以公告為準。"},
    ]
    for l in lenses:
        if "domain" not in l:
            vals = sorted(v for v in l["values"] if v is not None)
            l["domain"] = [math.floor(vals[int(0.02 * (len(vals) - 1))] * 100) / 100, math.ceil(vals[int(0.98 * (len(vals) - 1))] * 100) / 100]
        print(f"    lens {l['id']:13s} hexes {sum(1 for v in l['values'] if v is not None)}  domain {l['domain']}")
    write_web("election_lenses.json", {"vintage": vintage, "groups": [{"id": "elections", "name": "選舉"}], "lenses": lenses})


# ---------------------------------------------------------------- checks


def check(web_dir) -> list[tuple[str, str]]:
    """elections.json and election_lenses.json: shape, cross references with world.json and internal sums."""
    from pathlib import Path

    web_dir = Path(web_dir)
    out: list[tuple[str, str]] = []
    path, lpath = web_dir / "elections.json", web_dir / "election_lenses.json"
    if not path.exists() or not lpath.exists():
        return [("NOTE", "elections.json / election_lenses.json not built")]
    doc, lens = json.loads(path.read_text()), json.loads(lpath.read_text())
    world = json.loads((web_dir / "world.json").read_text()) if (web_dir / "world.json").exists() else None
    pids = {p["id"] for p in doc["parties"]}
    bad = [c["name"] for c in doc["cities"] if sum(1 for x in c["candidates"] if x["elected"]) != 1
           or c["winner"]["party"] not in pids or abs(sum(x["pct"] for x in c["candidates"]) - 100) > 0.1]
    out.append(("FAIL", f"elections.json: bad county records {bad}") if bad else
               ("PASS", f"elections.json: {len(doc['cities'])} counties, one winner each, shares sum to 100%"))
    seats = sum(p["seats"] for p in doc["nation"]["mayors"])
    out.append(("PASS" if seats == len(doc["cities"]) else "FAIL", f"elections.json: {seats} seats by party for {len(doc['cities'])} counties"))
    if world:
        ids = {c["geoid"] for c in world["counties"]}
        fips = {s["fips"] for s in world["states"]}
        ok = {t["id"] for t in doc["towns"]} == ids and {c["id"] for c in doc["cities"]} == fips
        out.append(("PASS" if ok else "FAIL", "elections.json: townships and counties match world.json"))
        n = world["grid"]["cols"] * world["grid"]["rows"]
        land = sum(1 for o in world["owner"] if o >= 0)
        for l in lens["lenses"]:
            if len(l["values"]) != n:
                out.append(("FAIL", f"election lens {l['id']}: {len(l['values'])} values for {n} cells"))
                continue
            have = sum(1 for v in l["values"] if v is not None)
            off = sum(1 for v, o in zip(l["values"], world["owner"]) if v is not None and o < 0)
            if l["format"] == "category":
                k = len(l["categories"])
                if l["domain"] != [0, k - 1] or l["ramp"] != [c["color"] for c in l["categories"]] or any(v is not None and not 0 <= v < k for v in l["values"]):
                    out.append(("FAIL", f"election lens {l['id']}: categories, ramp and domain disagree"))
            if l["format"] == "pct" and any(v is not None and not 0 <= v <= 1 for v in l["values"]):
                out.append(("FAIL", f"election lens {l['id']}: pct values outside 0..1"))
            out.append(("FAIL" if off else "PASS", f"election lens {l['id']}: {have}/{land} land hexes" + (f", {off} values on water" if off else "")))
    r = doc["referendum"]
    passed = r["agree"] > r["disagree"] and r["agree"] * 4 >= r["electors"]
    out.append(("PASS" if passed == (r["result"] == "通過") else "FAIL",
                f"referendum case {r['case']}: agree {r['agree']:,} vs disagree {r['disagree']:,}, {r['agree_of_electors']}% of electors → {r['result']}"))
    return out
