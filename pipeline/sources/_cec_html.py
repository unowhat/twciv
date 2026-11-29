"""Helpers for the Central Election Commission's count site (vote.cec.gov.tw). Not a source itself.

The site is a tree of small static HTML pages, one per (kind of table, area). A page address is a two-letter
prefix plus a 17-digit area code: COUNTYCODE (5) + constituency (2) + district (3) + village (3) + polling
station (4). COUNTYCODE + district is the Ministry of the Interior TOWNCODE the rest of the map uses.
"""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path


def area_code(county: str = "00000", district: str = "000") -> str:
    """The 17-digit page name of a county (district "000") or of one of its districts."""
    return f"{county}00{district}0000000"


class _Tables(HTMLParser):
    """Collects the page title, the subtitle bullets and every table as rows of cell texts."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.bullets, self.tables = "", [], []
        self._row, self._cell, self._in = None, None, ""

    def handle_starttag(self, tag, attrs):
        cls = dict(attrs).get("class") or ""
        if tag == "table":
            self.tables.append([])
        elif tag == "tr" and self.tables:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []
        elif tag == "b" and not self.title:
            self._in = "title"
        elif tag == "div" and "bullet" in cls:
            self._in = "bullet"
            self.bullets.append("")

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self.tables[-1].append(self._row)
            self._row = None
        elif tag in ("b", "div") and self._in in ("title", "bullet"):
            self._in = ""

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)
        elif self._in == "title":
            self.title += data.strip()
        elif self._in == "bullet":
            self.bullets[-1] += data.strip()


def parse_page(path: Path) -> dict:
    """{"title", "bullets", "tables": [[row, ...], ...], "time"} of one count-site page."""
    text = Path(path).read_text(encoding="utf-8")
    p = _Tables()
    p.feed(text)
    m = re.search(r"資料時間[:：](?:&nbsp;|\s)*([0-9/]+\s+[0-9:]+)", text)
    return {"title": p.title, "bullets": [b for b in p.bullets if b], "tables": p.tables, "time": m.group(1) if m else None}


def num(text: str) -> int | None:
    """'1,465,498' → 1465498; blank or non-numeric → None."""
    t = (text or "").replace(",", "").strip()
    return int(t) if re.fullmatch(r"-?\d+", t) else None


def pct(text: str) -> float | None:
    """'72.14' (percent) → 72.14; blank → None."""
    t = (text or "").replace(",", "").strip()
    return float(t) if re.fullmatch(r"-?\d+(\.\d+)?", t) else None


def stations(page: dict) -> tuple[int, int] | None:
    """(polling stations reported, polling stations in the area) from the '已送投票所數/總投票所數' bullet."""
    for b in page["bullets"]:
        m = re.search(r"已送投票所數/總投票所數[:：]\s*(\d+)\s*/\s*(\d+)", b)
        if m:
            return int(m.group(1)), int(m.group(2))
    return None


def areas_from_tree(path: Path) -> list[dict]:
    """The counties and their districts from a count site's navigation tree.

    Returns [{"code": COUNTYCODE, "name", "name_en", "kind": "CM" | "CO" | "CI", "districts": [{"code": 3 digits,
    "name", "name_en"}]}], in the site's order. A county node is a dict with serial.c and a `next` list of district
    keys; a district node is a list [flag, code, zh, en, (villages)].
    """
    tree = json.loads(Path(path).read_text(encoding="utf-8"))
    out = []
    for key in tree["_AREAROOT"]["next"]:
        node = tree[key]
        kind = next((t for t in node.get("tags", []) if t in ("CM", "CO", "CI")), None)
        districts = []
        for dk in node["next"]:
            d = tree[dk]
            if not isinstance(d, list) or len(d) < 4:
                raise ValueError(f"unexpected district node {dk!r} under {node.get('zh')}")
            districts.append({"code": d[1], "name": d[2], "name_en": d[3]})
        out.append({"code": node["serial"]["c"], "name": node["zh"], "name_en": node["en"], "kind": kind,
                    "districts": districts})
    return out
