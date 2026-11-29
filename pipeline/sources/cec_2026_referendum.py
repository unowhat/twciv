"""National referendum held with the 2026 local elections (全國性公民投票第22案, 28 November 2026).

The question asks whether the government should use nuclear power and drop the nuclear-free homeland policy.
The Central Election Commission's count gives agree and disagree votes for the nation, each county and each
township. A referendum passes when agree votes outnumber disagree votes and reach a quarter of all eligible voters.
"""

from __future__ import annotations

import re
import time

from ..core.source import Source, SourceInfo
from . import _cec_html as cec

BASE = "https://vote.cec.gov.tw/2026-ref"
TREE = "tree-compiled.2026-ref.min.json"
CASE = 22
PREFIX = "F1"  # the page folder of case 22 (the tree's `serial.prefix`)
PAUSE = 0.05


def parse_result(page: dict) -> dict:
    """One 投票結果 page: a stack of small two-row tables (header row, value row), then the outcome."""
    cells = {}
    for t in page["tables"]:
        if len(t) >= 2 and len(t[0]) == len(t[1]):
            cells.update(zip(t[0], t[1]))
    need = ["同意票數", "不同意票數", "有效票數", "無效票數", "投票數", "投票權人總數"]
    if any(k not in cells for k in need):
        raise ValueError(f"{page['title']}: missing {[k for k in need if k not in cells]}")
    out = {"agree": cec.num(cells["同意票數"]), "disagree": cec.num(cells["不同意票數"]), "valid": cec.num(cells["有效票數"]),
           "invalid": cec.num(cells["無效票數"]), "ballots": cec.num(cells["投票數"]), "electors": cec.num(cells["投票權人總數"]),
           "turnout": cec.pct(cells.get("已完成投票所投票率%")),
           "agree_of_electors": cec.pct(cells.get("有效同意票數對投票權人總數百分比%"))}
    return out


def parse_outcome(html: str) -> str | None:
    """'通過' or '不通過' from the 投票結果 line under the tables (meaningful for the national page only)."""
    m = re.search(r"投票結果[:：]\s*</b>\s*(不通過|通過)", html)
    return m.group(1) if m else None


class Cec2026Referendum(Source):
    info = SourceInfo(
        id="cec_2026_referendum",
        title="2026 national referendum, case 22: count of votes (115年全國性公民投票第22案計票資訊)",
        publisher="Central Election Commission (中央選舉委員會)",
        homepage="https://vote.cec.gov.tw/",
        license="Government Open Data License v1.0",
        description="The Commission's count of national referendum case 22, voted on 28 November 2026 with the local "
        "elections: agree and disagree votes, ballots and eligible voters for the nation, each county and each "
        "township. The count is not the official announcement (公告), which follows later.",
        used_for=["Referendum result by township", "Nuclear power referendum lens"],
    )

    def _pages(self) -> list[tuple[str, str]]:
        areas = cec.areas_from_tree(self.raw_dir / TREE)
        codes = [cec.area_code()]
        for a in areas:
            codes.append(cec.area_code(a["code"]))
            codes += [cec.area_code(a["code"], d["code"]) for d in a["districts"]]
        pages = [(f"{BASE}/zh-TW/{PREFIX}/question.html", f"{PREFIX}/question.html")]
        return pages + [(f"{BASE}/zh-TW/{PREFIX}/{c}.html", f"{PREFIX}/{c}.html") for c in codes]

    def fetch(self, force=False):
        self.download(f"{BASE}/assets/def/{TREE}", TREE, force=force)
        for url, rel in self._pages():
            fresh = force or not (self.raw_dir / rel).exists()
            self.download(url, rel, force=force)
            if fresh:
                time.sleep(PAUSE)

    def process(self):
        areas = cec.areas_from_tree(self.raw_dir / TREE)
        files = [TREE, f"{PREFIX}/question.html"]
        html = (self.raw_dir / PREFIX / "question.html").read_text(encoding="utf-8")
        m = re.search(r'<div[^>]*id="vote-table-content"[^>]*>(.*?)</div>', html, re.S) or re.search(r"</b>(.*)", html, re.S)
        question = " ".join(re.sub(r"<[^>]+>", " ", m.group(1)).split()) if m else ""
        if "？" not in question and "?" not in question:
            raise ValueError(f"could not read the referendum question: {question[:80]!r}")

        def result(code: str) -> tuple[dict, dict]:
            rel = f"{PREFIX}/{code}.html"
            files.append(rel)
            page = cec.parse_page(self.raw_dir / rel)
            return parse_result(page), page

        nation, page = result(cec.area_code())
        nation["result"] = parse_outcome((self.raw_dir / PREFIX / f"{cec.area_code()}.html").read_text(encoding="utf-8"))
        if nation["result"] is None:
            raise ValueError("could not read the referendum outcome")
        st = cec.stations(page)
        counties, towns = {}, {}
        for a in areas:
            counties[a["code"]] = {"name": a["name"], **result(cec.area_code(a["code"]))[0]}
            for d in a["districts"]:
                towns[a["code"] + d["code"]] = {"name": d["name"], "county": a["code"],
                                                **result(cec.area_code(a["code"], d["code"]))[0]}
        if len(counties) != 22 or len(towns) != 368:
            raise ValueError(f"expected 22 counties and 368 townships, got {len(counties)} and {len(towns)}")
        tot = sum(t["agree"] for t in towns.values())
        print(f"    case {CASE}: {question}")
        print(f"    agree {nation['agree']:,} / disagree {nation['disagree']:,} → {nation['result']}; "
              f"townships sum to {tot:,} agree; stations {st}")
        return {
            "vintage": f"中選會計票結果，資料時間 2026/{page['time']}",
            "_files": files,
            "date": "2026-11-28", "case": CASE, "question": question, "data_time": page["time"],
            "stations": list(st) if st else None,
            "nation": nation, "counties": counties, "towns": towns,
        }
