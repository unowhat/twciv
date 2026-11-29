"""Greenhouse-gas emissions reported by each plant (事業溫室氣體年排放量), Ministry of Environment, with the
position of each plant from the Ministry's register of regulated facilities.

Plants above the reporting threshold file their yearly emissions (scope 1 direct + scope 2 from purchased
energy, tonnes CO2e). The list has the plant's county, township and industry but no coordinates; the register
of facilities (環境保護許可管理系統 列管事業) has the same control number with WGS84 coordinates.

The API wants an `api_key` parameter. The key below is the public one data.gov.tw prints in the dataset's own
download link (no registration); it is not a secret.
"""

from __future__ import annotations

import json
import time

from ..core.source import Source, SourceInfo

API = "https://data.moenv.gov.tw/api/v2"
KEY = "e75b1660-e564-4107-aad5-a8be1f905dd9"  # the shared key in data.gov.tw's download link for dataset 16059
PAGE = 1000
MAX_PAGES = 40
PAUSE = 0.05


def _num(text) -> float | None:
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


class MoenvGhg(Source):
    info = SourceInfo(
        id="moenv_ghg",
        title="Greenhouse-gas emissions by plant (事業溫室氣體年排放量) and the register of regulated facilities",
        publisher="Ministry of Environment (環境部)",
        homepage="https://data.gov.tw/dataset/16059",
        license="Government Open Data License v1.0",
        description="Yearly greenhouse-gas emissions that each plant above the reporting threshold files with the "
        "Ministry (direct emissions plus those of purchased electricity and steam, tonnes CO2e), with the plant's "
        "industry class. Plant positions come from the Ministry's register of regulated facilities, matched by "
        "control number.",
        used_for=["Heavy industry on the map: semiconductor fabs, panel plants, petrochemicals, steel, cement"],
    )

    def _pages(self) -> list[str]:
        return sorted((p.name for p in self.raw_dir.glob("ghg_*.json")), key=lambda n: int(n[4:-5]))

    def _rows(self) -> list[dict]:
        rows = []
        for name in self._pages():
            rows += json.loads((self.raw_dir / name).read_text(encoding="utf-8"))
        return rows

    @staticmethod
    def latest(rows: list[dict]) -> tuple[int, list[dict]]:
        year = max(int(r["app_year"]) for r in rows)
        return year, [r for r in rows if int(r["app_year"]) == year]

    def fetch(self, force=False):
        for k in range(MAX_PAGES):
            off = k * PAGE
            path = self.download(f"{API}/ghg_p_01?api_key={KEY}&limit={PAGE}&offset={off}&format=JSON", f"ghg_{off}.json", force=force)
            page = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(page, list):
                self.discard(f"ghg_{off}.json")
                raise ValueError(f"unexpected reply from the emissions API: {str(page)[:120]}")
            if len(page) < PAGE:
                break
        # One small request per plant of the latest year: its record in the facility register (for the position).
        _, plants = self.latest(self._rows())
        for no in sorted({r["controlno"] for r in plants if r.get("controlno")}):
            rel = f"facility/{no}.json"
            fresh = force or not (self.raw_dir / rel).exists()
            self.download(f"{API}/ems_s_01?api_key={KEY}&limit=5&format=JSON&filters=emsno,EQ,{no}", rel, force=force)
            if fresh:
                time.sleep(PAUSE)

    def process(self):
        files = self._pages()
        year, rows = self.latest(self._rows())
        plants, nopos = [], []
        for r in rows:
            t = _num(r.get("tot_value"))
            no = r.get("controlno") or ""
            if t is None or not no:
                continue
            lon = lat = None
            rel = f"facility/{no}.json"
            if (self.raw_dir / rel).exists():
                files.append(rel)
                recs = json.loads((self.raw_dir / rel).read_text(encoding="utf-8"))
                for f in recs if isinstance(recs, list) else []:
                    lon, lat = _num(f.get("wgs84lon")), _num(f.get("wgs84lat"))
                    if lon and lat:
                        break
                    lon = lat = None
            if lon is None:
                nopos.append(r["companyname"])
            plants.append({"no": no, "name": r["companyname"].strip(), "county": r["city"].strip(), "town": r["town"].strip(),
                           "code": r["ccksicco1"].strip(), "industry": r["sicname1"].strip(), "t": round(t, 1),
                           "direct": _num(r.get("tot1_value")), "indirect": _num(r.get("tot2_value")), "lon": lon, "lat": lat})
        total = sum(p["t"] for p in plants)
        print(f"    {year + 1911}: {len(plants)} plants, {total / 1e6:,.1f} Mt CO2e; {len(nopos)} without a position in the register")
        return {"vintage": f"{year + 1911} 年度排放量（民國 {year} 年）", "_files": files, "year": year + 1911,
                "plants": plants, "no_position": sorted(nopos)}
