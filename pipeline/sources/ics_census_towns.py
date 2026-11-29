"""2021 Industry and Service Census, regional table 11: establishments by township and detailed industry.

One ODS file per county (工業及服務業場所單位數－按行政區別及細行業別分). Each sheet holds about ten townships as
columns and about 660 industry rows; the level of an industry (大類, 中類, 小類 / 細類) is the column its name sits
in. The census publishes only the number of establishments at this level of detail: employees and output by
township are not split by industry.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile

from ..core.source import Source, SourceInfo
from ._tw_towns import TownIndex, norm

INDEX = "https://ws.dgbas.gov.tw/001/Upload/461/relfile/11525/234063/mp07003a110.xml"  # data.gov.tw 10905
INDEX_FILE = "index.xml"
TABLE = "表１１　工業及服務業場所單位數－按行政區別及細行業別分"
T = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"
X = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
O = "{urn:oasis:names:tc:opendocument:xmlns:office:1.0}"
CJK = re.compile(r"[一-鿿]")
NUMBER = re.compile(r"-?\d+(\.\d+)?")


def county_files(index_xml: str) -> list[tuple[str, str]]:
    """(county name, url) of table 11 for every county listed in the census index."""
    out = []
    for item, url in re.findall(r"<資料項目>(.*?)</資料項目>\s*<連結>(.*?)</連結>", index_xml, re.S):
        parts = [p.strip() for p in item.split("\\")]
        if parts[0] == "地區別統計表" and parts[-1].replace(" ", "") == TABLE.replace(" ", "") and len(parts) >= 4:
            out.append((parts[-3], url.strip()))
    return out


def ods_rows(path):
    """Rows of every sheet as lists of cell texts; a ("SHEET", name) tuple starts each sheet."""
    root = ET.fromstring(zipfile.ZipFile(path).read("content.xml"))
    for sheet in root.iter(T + "table"):
        yield ("SHEET", sheet.get(T + "name"))
        for r in sheet.iter(T + "table-row"):
            out = []
            for c in r:
                if c.tag not in (T + "table-cell", T + "covered-table-cell"):
                    continue
                n = int(c.get(T + "number-columns-repeated", "1"))
                v = c.get(O + "value") or "".join("".join(p.itertext()) for p in c.iter(X + "p"))
                out.extend([v] * min(n, 60))
            while out and not out[-1]:
                out.pop()
            if out:
                yield out


def table11(path) -> dict[str, dict[str, int]]:
    """{industry name: {township name (or 總計): establishments}} of one county file."""
    out: dict[str, dict[str, int]] = {}
    cols = None
    for r in ods_rows(path):
        if isinstance(r, tuple):
            cols = None
            continue
        r = [x.strip() for x in r]
        names = [(i, x.replace(" ", "").replace("　", "")) for i, x in enumerate(r) if i >= 4 and x]
        # A header row: nothing in the industry columns, township names (Chinese) in the value columns.
        if not any(r[1:4]) and names and all(CJK.search(n) for _, n in names) and not any(
                k in n for _, n in names for k in ("表", "民國", "單位")):
            cols = dict(names)
            continue
        if cols is None:
            continue
        level = next((i for i in (1, 2, 3) if len(r) > i and r[i]), None)
        if level is None:
            continue
        name = r[level].replace("　", "").replace(" ", "")
        if name.startswith(("註", "Note")) or not CJK.search(name):
            continue
        d = out.setdefault(name, {})
        for i, town in cols.items():
            if i < len(r) and NUMBER.fullmatch(r[i] or ""):
                d.setdefault(town, int(float(r[i])))
    return out


class IcsCensusTowns(Source):
    info = SourceInfo(
        id="ics_census_towns",
        title="Industry and Service Census 2021: establishments by township and detailed industry (table 11)",
        publisher="Directorate-General of Budget, Accounting and Statistics (行政院主計總處)",
        homepage="https://data.gov.tw/dataset/10905",
        license="Government Open Data License v1.0",
        description="Number of establishments (場所單位) at the end of 2021 in every township, by detailed industry, "
        "from the regional reports of the census. An establishment is one place of production or service; the census "
        "does not publish employees or output by township and industry.",
        used_for=["Industry clusters on the map: townships with many establishments of one industry"],
    )

    def _counties(self) -> list[tuple[str, str]]:
        files = county_files((self.raw_dir / INDEX_FILE).read_text(encoding="utf-8-sig"))
        if len(files) != 22:
            raise ValueError(f"expected table 11 of 22 counties in the census index, found {len(files)}")
        return files

    def fetch(self, force=False):
        self.download(INDEX, INDEX_FILE, force=force)
        for county, url in self._counties():
            self.download(url, f"{county}_11.ods", force=force, expect_binary=True)

    def process(self):
        towns = TownIndex()
        files = [INDEX_FILE]
        industries: dict[str, dict[str, int]] = {}  # industry → TOWNCODE → establishments
        totals: dict[str, int] = {}  # industry → sum of the county totals (總計)
        unmatched = set()
        for county, _ in self._counties():
            rel = f"{county}_11.ods"
            files.append(rel)
            table = table11(self.raw_dir / rel)
            for name, row in table.items():
                d = industries.setdefault(name, {})
                for town, n in row.items():
                    if norm(town) == "總計":
                        totals[name] = totals.get(name, 0) + n
                        continue
                    g = towns.town(county, town)
                    if g is None:
                        unmatched.add(county + town)
                    elif n:
                        d[g] = n
        mfg = industries.get("製造業", {})
        print(f"    {len(industries)} industries; manufacturing establishments {sum(mfg.values()):,} in {len(mfg)} townships "
              f"(county totals {totals.get('製造業', 0):,})" + (f"; unmatched {sorted(unmatched)}" if unmatched else ""))
        if sum(mfg.values()) != totals.get("製造業"):
            raise ValueError("township counts of 製造業 do not add up to the county totals")
        return {"vintage": "2021 年工業及服務業普查（2021 年底場所單位數）", "_files": files, "year": 2021,
                "industries": industries, "totals": totals, "unmatched": sorted(unmatched)}
