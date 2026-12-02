"""Earlier elections, township by township: the presidential elections of 2016, 2020 and 2024 and the mayor and
magistrate elections of 2018, from the Central Election Commission's election database.

Used to show how each township's leading party changed from election to election. The 2022 and 2026 elections have
their own sources (`cec_2022_local`, `cec_2026_local`).
"""

from __future__ import annotations

import json

from ..core.source import Source, SourceInfo

BASE = "https://db.cec.gov.tw/static/elections"
NATION = "00_000_00_000_0000"
# id, label, kind, database subjects and the session (屆次) of the election in those subjects' lists.
ELECTIONS = [
    {"id": "p2016", "name": "2016 總統", "kind": "總統", "subjects": ["P0"], "session": 14},
    {"id": "l2018", "name": "2018 縣市長", "kind": "縣市長", "subjects": ["C1", "C2"], "session": 107},
    {"id": "p2020", "name": "2020 總統", "kind": "總統", "subjects": ["P0"], "session": 15},
    {"id": "p2024", "name": "2024 總統", "kind": "總統", "subjects": ["P0"], "session": 16},
]


class CecHistory(Source):
    info = SourceInfo(
        id="cec_history",
        title="Presidential elections 2016, 2020, 2024 and the 2018 mayor and magistrate elections, election database",
        publisher="Central Election Commission (中央選舉委員會)",
        homepage="https://db.cec.gov.tw/",
        license="Government Open Data License v1.0",
        description="Official results of the presidential elections of 16 January 2016, 11 January 2020 and "
        "13 January 2024 and of the mayor and magistrate elections of 24 November 2018: each candidate's votes in "
        "every township, with electors and ballots cast.",
        used_for=["Leading party of each township, 2016-2024 (the election time-lapse)"],
    )

    def _themes(self, e: dict) -> list[dict]:
        """The database's elections of this entry: [{subject, theme_id, name, date}]."""
        out = []
        for subj in e["subjects"]:
            doc = json.loads((self.raw_dir / f"list_{subj}.json").read_text(encoding="utf-8"))
            for area in doc:
                for t in area["theme_items"]:
                    if t["session"] == e["session"] and t["has_data"]:
                        out.append({"subject": subj, "theme_id": t["theme_id"], "name": t["theme_name"], "date": t["vote_date"]})
        if not out:
            raise ValueError(f"{e['name']}: not found in the election database lists")
        return out

    @staticmethod
    def _rel(kind: str, t: dict, level: str, area: str) -> str:
        return f"{kind}/{t['subject']}_{t['theme_id'][:8]}_{level}_{area}.json"

    @staticmethod
    def _url(kind: str, t: dict, level: str, area: str) -> str:
        return f"{BASE}/data/{kind}/ELC/{t['subject']}/00/{t['theme_id']}/{level}/{area}.json"

    def fetch(self, force=False):
        for subj in sorted({s for e in ELECTIONS for s in e["subjects"]}):
            self.download(f"{BASE}/list/ELC_{subj}.json", f"list_{subj}.json", force=force)
        for e in ELECTIONS:
            for t in self._themes(e):
                path = self.download(self._url("tickets", t, "C", NATION), self._rel("tickets", t, "C", NATION), force=force)
                rows = json.loads(path.read_text(encoding="utf-8"))[NATION]
                # One file per county holds all its townships (level D).
                for code in sorted({(r["prv_code"], r["city_code"]) for r in rows}):
                    area = f"{code[0]}_{code[1]}_00_000_0000"
                    for kind in ("tickets", "profiles"):
                        self.download(self._url(kind, t, "D", area), self._rel(kind, t, "D", area), force=force)

    def process(self):
        files = [f"list_{s}.json" for s in sorted({s for e in ELECTIONS for s in e["subjects"]})]

        def load(kind, t, level, area) -> list[dict]:
            rel = self._rel(kind, t, level, area)
            files.append(rel)
            return json.loads((self.raw_dir / rel).read_text(encoding="utf-8"))[area]

        out = {}
        for e in ELECTIONS:
            towns = {}
            date = None
            for t in self._themes(e):
                date = date or t["date"]
                counties = sorted({(r["prv_code"], r["city_code"]) for r in load("tickets", t, "C", NATION)})
                for prv, city in counties:
                    area = f"{prv}_{city}_00_000_0000"
                    prof = {r["dept_code"]: r for r in load("profiles", t, "D", area)}
                    for r in load("tickets", t, "D", area):
                        if r.get("is_vice") == "Y":
                            continue  # a presidential ticket has a row for each of its two names: keep the candidate
                        g = prv + city + r["dept_code"]
                        p = prof[r["dept_code"]]
                        town = towns.setdefault(g, {"name": r["area_name"], "county": prv + city, "electors": p["votable_population"],
                                                    "ballots": p["vote_ticket"], "turnout": p["vote_to_elect"], "candidates": []})
                        town["candidates"].append({"no": r["cand_no"], "name": r["cand_name"], "party": r["party_name"], "votes": r["ticket_num"]})
            out[e["id"]] = {"name": e["name"], "kind": e["kind"], "date": date, "towns": towns}
            print(f"    {e['name']} ({date}): {len(towns)} townships")
        return {"vintage": "中選會選舉及公投資料庫：2016、2018、2020、2024 年選舉", "_files": files, "elections": out}
