"""2022 mayor and magistrate elections (111年直轄市長、縣市長選舉), from the Central Election Commission's
election database. The baseline the 2026 results are compared with.

Chiayi City voted on 18 December 2022, three weeks after the rest (a candidate died during the campaign), so
its result is a separate election in the database (111年嘉義市長重行選舉).
"""

from __future__ import annotations

import json

from ..core.source import Source, SourceInfo

BASE = "https://db.cec.gov.tw/static/elections"
SESSION = 111  # ROC year of the election
# Election subjects in the database: C1 = special-municipality mayors, C2 = county magistrates and city mayors.
SUBJECTS = ("C1", "C2")
NATION = "00_000_00_000_0000"


def county_code(row: dict) -> str:
    """COUNTYCODE from a database row ('63' + '000' → 63000, '10' + '004' → 10004)."""
    return row["prv_code"] + row["city_code"]


class Cec2022Local(Source):
    info = SourceInfo(
        id="cec_2022_local",
        title="2022 mayor and magistrate elections (111年直轄市長、縣市長選舉), election database",
        publisher="Central Election Commission (中央選舉委員會)",
        homepage="https://db.cec.gov.tw/",
        license="Government Open Data License v1.0",
        description="Official results of the 26 November 2022 elections for the mayors and magistrates of the 22 "
        "counties (Chiayi City voted on 18 December 2022): every candidate's votes by county and township, with "
        "electors and ballots cast.",
        used_for=["Change since 2022: counties that changed party, swing by township, change in turnout"],
    )

    def _themes(self) -> list[dict]:
        """The session's elections of both subjects: [{subject, theme_id, name, date}]."""
        out = []
        for subj in SUBJECTS:
            doc = json.loads((self.raw_dir / f"list_{subj}.json").read_text(encoding="utf-8"))
            for area in doc:
                for t in area["theme_items"]:
                    if t["session"] == SESSION and t["has_data"]:
                        out.append({"subject": subj, "theme_id": t["theme_id"], "name": t["theme_name"], "date": t["vote_date"]})
        if len(out) < 2:
            raise ValueError(f"expected the {SESSION} elections of {SUBJECTS}, found {out}")
        return out

    def _url(self, kind: str, t: dict, level: str, area: str) -> tuple[str, str]:
        rel = f"{kind}/{t['subject']}_{t['theme_id'][:8]}_{level}_{area}.json"
        return f"{BASE}/data/{kind}/ELC/{t['subject']}/00/{t['theme_id']}/{level}/{area}.json", rel

    def fetch(self, force=False):
        for subj in SUBJECTS:
            self.download(f"{BASE}/list/ELC_{subj}.json", f"list_{subj}.json", force=force)
        for t in self._themes():
            for kind in ("tickets", "profiles"):
                url, rel = self._url(kind, t, "C", NATION)
                path = self.download(url, rel, force=force)
                if kind != "tickets":
                    continue
                # One file per county holds all its townships (level D).
                rows = json.loads(path.read_text(encoding="utf-8"))[NATION]
                for code in sorted({(r["prv_code"], r["city_code"]) for r in rows}):
                    area = f"{code[0]}_{code[1]}_00_000_0000"
                    for k2 in ("tickets", "profiles"):
                        self.download(*self._url(k2, t, "D", area), force=force)

    def process(self):
        files = [f"list_{s}.json" for s in SUBJECTS]

        def load(kind, t, level, area) -> list[dict]:
            rel = self._url(kind, t, level, area)[1]
            files.append(rel)
            return json.loads((self.raw_dir / rel).read_text(encoding="utf-8"))[area]

        def cand(r: dict) -> dict:
            return {"no": r["cand_no"], "name": r["cand_name"], "party": r["party_name"], "votes": r["ticket_num"],
                    "pct": r["ticket_percent"], "elected": r["is_victor"].strip() == "*"}

        def prof(r: dict) -> dict:
            return {"electors": r["votable_population"], "ballots": r["vote_ticket"], "valid": r["valid_ticket"],
                    "invalid": r["invalid_ticket"], "turnout": r["vote_to_elect"]}

        counties, towns = {}, {}
        for t in self._themes():
            profiles = {county_code(r): prof(r) for r in load("profiles", t, "C", NATION)}
            by_county: dict[str, list] = {}
            for r in load("tickets", t, "C", NATION):
                by_county.setdefault(county_code(r), []).append(r)
            for code, rows in by_county.items():
                if code in counties:
                    raise ValueError(f"county {code} appears in two {SESSION} elections")
                counties[code] = {"name": rows[0]["area_name"], "election": t["name"], "date": t["date"],
                                  "candidates": [cand(r) for r in sorted(rows, key=lambda r: r["cand_no"])],
                                  **profiles[code]}
                area = f"{code[:2]}_{code[2:]}_00_000_0000"
                tprof = {r["dept_code"]: prof(r) for r in load("profiles", t, "D", area)}
                for r in load("tickets", t, "D", area):
                    g = code + r["dept_code"]
                    town = towns.setdefault(g, {"name": r["area_name"], "county": code, "candidates": [], **tprof[r["dept_code"]]})
                    town["candidates"].append({"no": r["cand_no"], "votes": r["ticket_num"], "pct": r["ticket_percent"]})
        if len(counties) != 22 or len(towns) != 368:
            raise ValueError(f"expected 22 counties and 368 townships, got {len(counties)} and {len(towns)}")
        won = {}
        for c in counties.values():
            w = [x for x in c["candidates"] if x["elected"]]
            if len(w) != 1:
                raise ValueError(f"{c['name']}: {len(w)} winners in 2022")
            won[w[0]["party"]] = won.get(w[0]["party"], 0) + 1
        print(f"    2022: {len(counties)} counties, {len(towns)} townships; winners by party {won}")
        return {
            "vintage": "中選會選舉及公投資料庫：2022/11/26（嘉義市 2022/12/18）",
            "_files": files,
            "date": "2022-11-26", "name": "111年直轄市長、縣市長選舉",
            "counties": counties, "towns": towns,
        }
