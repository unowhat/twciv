"""2026 local elections (115年地方公職人員選舉, 28 November 2026): the Central Election Commission's count.

Mayors and magistrates (直轄市長、縣市長) of the 22 counties, with the votes of every candidate in every
township, the turnout of every township, and the party make-up of each county council. The numbers are the
count the Commission published on election night (every polling station reported); the official result is the
one the Commission announces (公告) afterwards and may differ slightly.
"""

from __future__ import annotations

import time

from ..core.source import Source, SourceInfo
from . import _cec_html as cec

BASE = "https://vote.cec.gov.tw/2026-local"
TREE = "tree-compiled.2026-local.min.json"
ELECTION_DATE = "2026-11-28"
PAUSE = 0.05  # seconds between page requests: about 450 small pages from one host


def parse_candidates(page: dict) -> list[dict]:
    """The candidate table of a 候選人得票數 page: 註記, 號次, 姓名, 性別, 得票數, 得票率%, 推薦之政黨."""
    rows = page["tables"][0]
    head = rows[0]
    want = ["註記", "號次", "姓名", "性別", "得票數", "得票率%", "推薦之政黨"]
    if head != want:
        raise ValueError(f"{page['title']}: unexpected candidate columns {head}")
    out = []
    for r in rows[1:]:
        out.append({"no": cec.num(r[1]), "name": r[2], "sex": r[3], "votes": cec.num(r[4]), "pct": cec.pct(r[5]),
                    "party": r[6], "elected": "◎" in r[0]})
    return out


def parse_overview(page: dict) -> list[dict]:
    """The rows of a 選舉概況 page: area, electors, ballots cast, valid, invalid, turnout %."""
    rows = page["tables"][0]
    if rows[0][1:] != ["選舉人數", "投票數", "有效票數", "無效票數", "投票率%"]:
        raise ValueError(f"{page['title']}: unexpected overview columns {rows[0]}")
    return [{"area": r[0], "electors": cec.num(r[1]), "ballots": cec.num(r[2]), "valid": cec.num(r[3]),
             "invalid": cec.num(r[4]), "turnout": cec.pct(r[5])} for r in rows[1:]]


def parse_party_votes(page: dict) -> list[dict]:
    """A 政黨得票數 page: 政黨編號, 政黨名稱, 得票數, 得票率%."""
    rows = page["tables"][0]
    if rows[0] != ["政黨編號", "政黨名稱", "得票數", "得票率%"]:
        raise ValueError(f"{page['title']}: unexpected party-vote columns {rows[0]}")
    return [{"code": cec.num(r[0]), "party": r[1], "votes": cec.num(r[2]), "pct": cec.pct(r[3])} for r in rows[1:]]


def parse_party_seats(page: dict) -> list[dict]:
    """The 政黨 table of a 當選人分析 page (after the sex, education and age tables): party, seats."""
    for t in page["tables"]:
        if t and t[0][:2] == ["政黨", "當選名額"]:
            return [{"party": r[0], "seats": cec.num(r[1])} for r in t[1:]]
    raise ValueError(f"{page['title']}: no party table found")


class Cec2026Local(Source):
    info = SourceInfo(
        id="cec_2026_local",
        title="2026 local elections: count of votes (115年地方公職人員選舉計票資訊)",
        publisher="Central Election Commission (中央選舉委員會)",
        homepage="https://vote.cec.gov.tw/",
        license="Government Open Data License v1.0",
        description="The Commission's count of the local elections of 28 November 2026: every candidate's votes for "
        "mayor or magistrate in each county and township, electors and turnout by township, and the votes and seats "
        "of each party in the county councils. All polling stations had reported. The count is not the official "
        "announcement (公告), which follows later.",
        used_for=["Mayors and magistrates elected", "Leading party, margin and turnout by township",
                  "County council seats by party"],
    )

    def _pages(self) -> list[tuple[str, str]]:
        """(url, raw file) of every page, read from the navigation tree."""
        areas = cec.areas_from_tree(self.raw_dir / TREE)
        zero = cec.area_code()
        pages = [(f"{BASE}/zh-TW/{p}/{zero}.html", f"{p}/{zero}.html") for p in ("PC", "AC", "PT", "AT")]
        for a in areas:
            code = cec.area_code(a["code"])
            pages += [(f"{BASE}/zh-TW/{p}/{code}.html", f"{p}/{code}.html") for p in ("TC", "SC", "PT", "AT")]
            for d in a["districts"]:
                code = cec.area_code(a["code"], d["code"])
                pages.append((f"{BASE}/zh-TW/TC/{code}.html", f"TC/{code}.html"))
        return pages

    def fetch(self, force=False):
        self.download(f"{BASE}/assets/def/{TREE}", TREE, force=force)
        for url, rel in self._pages():
            fresh = force or not (self.raw_dir / rel).exists()
            self.download(url, rel, force=force)
            if fresh:
                time.sleep(PAUSE)

    def process(self):
        areas = cec.areas_from_tree(self.raw_dir / TREE)
        files = [TREE]

        def page(prefix: str, code: str) -> dict:
            rel = f"{prefix}/{code}.html"
            files.append(rel)
            return cec.parse_page(self.raw_dir / rel)

        zero = cec.area_code()
        nation = {
            "mayor_party_votes": parse_party_votes(page("PC", zero)),
            "mayor_party_seats": parse_party_seats(page("AC", zero)),
            "council_party_votes": parse_party_votes(page("PT", zero)),
            "council_party_seats": parse_party_seats(page("AT", zero)),
        }
        counties, towns, times = {}, {}, set()
        reported = total = 0
        for a in areas:
            code = cec.area_code(a["code"])
            tc = page("TC", code)
            times.add(tc["time"])
            st = cec.stations(tc)
            if st:
                reported, total = reported + st[0], total + st[1]
            office = {"CM": "直轄市長", "CO": "縣長", "CI": "市長"}[a["kind"]]
            overview = parse_overview(page("SC", code))
            if overview[0]["area"] != "總計":
                raise ValueError(f"{a['name']}: the overview has no 總計 row")
            by_name = {r["area"]: r for r in overview[1:]}
            missing = [d["name"] for d in a["districts"] if d["name"] not in by_name]
            if missing or len(by_name) != len(a["districts"]):
                raise ValueError(f"{a['name']}: overview rows do not match the districts (missing {missing})")
            counties[a["code"]] = {
                "name": a["name"], "name_en": a["name_en"], "kind": a["kind"], "office": office,
                "candidates": parse_candidates(tc),
                "stations": list(st) if st else None,
                **{k: overview[0][k] for k in ("electors", "ballots", "valid", "invalid", "turnout")},
                "council_party_votes": parse_party_votes(page("PT", code)),
                "council_party_seats": parse_party_seats(page("AT", code)),
            }
            for d in a["districts"]:
                tp = page("TC", cec.area_code(a["code"], d["code"]))
                o = by_name[d["name"]]
                towns[a["code"] + d["code"]] = {
                    "name": d["name"], "county": a["code"],
                    "candidates": [{k: c[k] for k in ("no", "votes", "pct")} for c in parse_candidates(tp)],
                    **{k: o[k] for k in ("electors", "ballots", "valid", "invalid", "turnout")},
                }
        print(f"    {len(counties)} counties, {len(towns)} townships; polling stations reported {reported:,}/{total:,}; "
              f"data time {sorted(t for t in times if t)}")
        if len(counties) != 22 or len(towns) != 368:
            raise ValueError(f"expected 22 counties and 368 townships, got {len(counties)} and {len(towns)}")
        return {
            "vintage": f"中選會計票結果，資料時間 2026/{max(t for t in times if t)}（投開票所 {reported:,}/{total:,}）",
            "_files": files,
            "date": ELECTION_DATE, "name": "115年地方公職人員選舉", "data_time": max(t for t in times if t),
            "stations": [reported, total],
            "nation": nation, "counties": counties, "towns": towns,
        }
