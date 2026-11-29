"""Industry as tile resources: where Taiwan's heavy industry and its manufacturing clusters are.

``industry.json`` has the resources.json shape (types, items, summary); the app appends it to the resources, so
industry sites sit on the map next to the power plants, with the same tooltips, filters and tables.

Two kinds of site, because no single public file covers both:

* **Heavy industry** (semiconductor fabs, panel plants, petrochemicals, steel, cement):
  the plants that report greenhouse-gas emissions to the Ministry of Environment (`moenv_ghg`). One item per
  township and type: the plants of that type in the township, sized by their emissions together (scope 1 + 2,
  10,000 tonnes CO2e a year) and placed at the largest plant's registered coordinates. Emissions stand in for
  scale: a public, plant-level number that exists for every large plant. They are not output or employment.
* **Clusters** (machine tools, fasteners, bicycles, textiles, tea):
  townships with an unusual number of establishments of one industry in the 2021 census (`ics_census_towns`).
  One item per township and type, sized by the number of establishments and placed on the township's centre hex.

* **The 20 largest listed companies** by market value (`twse_companies`: shares issued × the latest closing
  price), each on the centre hex of its head office's township.

Which industries to show and the thresholds are choices made here (TYPES, HEAVY, CLUSTER); every number and
position comes from the downloaded files.
"""

from __future__ import annotations

import json
from collections import defaultdict

from ..core.geo import MapProjection
from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web
from ..sources._tw_towns import TownIndex
from .lenses import representative_cells

REQUIRES = ["world.json", "tw_boundaries", "moenv_ghg", "ics_census_towns", "twse_companies"]
PRODUCES = ["industry.json"]

GHG, CENSUS, TWSE = "moenv_ghg", "ics_census_towns", "twse_companies"
LISTED_TOP = 20
LEADERS_PER_COUNTY = 3
# The exchange's address of a few head offices has no township. These say which township such an address is in
# (a science park or a road section lies in one township); the address itself is from the file.
ADDRESS_TOWN = {
    "新竹科學園區": ("新竹市", "東區"),
    "台北市仁愛路四段": ("臺北市", "大安區"),
    "台北市信義路一段": ("臺北市", "中正區"),
}
HEAVY_MIN_T = 500_000  # tonnes CO2e a year: a township's plants of one type together must reach this
HEAVY_UNIT = "萬公噸 CO₂e／年"
CLUSTER_SHARE = 0.03  # a township needs this share of the nation's establishments of the industry ...
CLUSTER_MIN = 10  # ... and at least this many establishments
CLUSTER_TOP = 3  # at most this many townships per type
CLUSTER_UNIT = "家"

HEAVY_NOTE = (f"環境部公布的事業溫室氣體年排放量（直接排放加上外購電力與蒸汽）。同一鄉鎮市區同類工廠合計達 "
              f"{HEAVY_MIN_T // 10000} 萬公噸 CO₂e 以上才標示，圖示放在其中排放量最大的工廠（位置取自環境部列管事業資料）。"
              "排放量在這裡代表規模，不是產值或就業人數。")
CLUSTER_NOTE = (f"2021 年工業及服務業普查的場所單位數。該行業全國場所單位的 {CLUSTER_SHARE:.0%} 以上集中在同一個鄉鎮市區、"
                f"且達 {CLUSTER_MIN} 家以上才標示，每種產業最多 {CLUSTER_TOP} 處，圖示放在鄉鎮市區的中心。"
                "普查在這個層級只公布家數，沒有產值與員工數。")

# Heavy industry: type → the Ministry's industry codes (行業代碼, the standard industrial classification).
HEAVY = {
    "semiconductor": ("2611", "2613"),                     # 積體電路製造、半導體封裝及測試
    "panel": ("2641", "2649"),                             # 液晶面板、其他光電材料及元件
    "petrochemical": ("1700", "1810", "1820", "1841", "1842", "1850", "1990"),  # 石油煉製、化學原材料、塑膠、人造纖維
    "steel": ("2411", "2413"),                             # 鋼鐵冶鍊、鋼鐵軋延
    "cement": ("2331",),                                   # 水泥
}
# Clusters: type → census industry names (table 11), added together.
CLUSTER = {
    "machine_tools": ("金屬切削工具機製造業",),
    "fasteners": ("螺絲、螺帽及鉚釘製造業",),
    "bicycle": ("自行車及其零件製造業",),
    "textiles": ("紡織業", "成衣及服飾品製造業"),
    "tea": ("製茶業",),
}


def _t(id, name, emoji, color, what, heavy):
    return {"id": id, "name": name, "category": "industry", "emoji": emoji, "icon": f"r-{id}", "color": color,
            "unit": HEAVY_UNIT if heavy else CLUSTER_UNIT, "description": what + (HEAVY_NOTE if heavy else CLUSTER_NOTE),
            "source": GHG if heavy else CENSUS}


TYPES = [
    {"id": "listed", "name": "前 20 大公司", "category": "industry", "emoji": "📈", "icon": "r-listed", "color": "#c8221f",
     "unit": "兆元", "source": TWSE,
     "description": f"臺灣證券交易所上市公司中市值最大的 {LISTED_TOP} 家（已發行股數 × 最近交易日收盤價），標在總公司登記地址所在的"
                    "鄉鎮市區中心。位置是總公司，不是工廠；多家公司在同一個鄉鎮市區時圖示會疊在一起。"},
    _t("semiconductor", "半導體", "💾", "#3d6fd6", "晶圓廠與封裝測試廠（積體電路製造業、半導體封裝及測試業）。", True),
    _t("petrochemical", "石化", "⚗️", "#b0563a", "煉油、石化原料、塑膠與人造纖維工廠。", True),
    _t("steel", "鋼鐵", "🏗️", "#6f7f8f", "鋼鐵冶鍊與軋延工廠。", True),
    _t("panel", "面板與光電", "🖥️", "#2f9aa6", "液晶面板與其他光電材料及元件工廠。", True),
    _t("cement", "水泥", "🧱", "#9a9384", "水泥廠。", True),
    _t("machine_tools", "工具機", "⚙️", "#8a6f3c", "金屬切削工具機製造業的聚落。", False),
    _t("fasteners", "螺絲螺帽", "🔩", "#7d8794", "螺絲、螺帽及鉚釘製造業的聚落。", False),
    _t("bicycle", "自行車", "🚲", "#3f9c82", "自行車及其零件製造業的聚落。", False),
    _t("textiles", "紡織成衣", "🧵", "#b05a9a", "紡織業與成衣及服飾品製造業的聚落。", False),
    _t("tea", "製茶", "🍵", "#5f9a3c", "製茶業的聚落。", False),
]
TYPE = {t["id"]: t for t in TYPES}
SUMMARY_NOTE = ("產業圖示只計入達到門檻的地點：重工業以環境部的申報排放量計、產業聚落以普查的場所單位數計，"
                "兩者單位不同、不能相加，也都不是全國或各縣市的產業總量。")


def build() -> None:
    web = json.loads((WEB_DATA / "world.json").read_text())
    bounds = load_interim("tw_boundaries")
    proj, grid, owner = MapProjection(**web["projection"]), HexGrid(**web["grid"]), web["owner"]
    geoids = [c["geoid"] for c in web["counties"]]
    world = {"projection": web["projection"], "grid": web["grid"], "owner": owner,
             "states": [s["fips"] for s in web["states"]], "counties": geoids}
    rep = dict(zip(geoids, representative_cells(world, bounds, far=True)))
    towns = TownIndex(bounds)
    abbr = {s["fips"]: s["abbr"] for s in web["states"]}
    county_name = {s["fips"]: s["name"] for s in web["states"]}
    town_name = {c["geoid"]: c["name"] for c in web["counties"]}

    def place_town(g: str):
        cell = rep.get(g)
        if cell is None:
            return None
        x, y = grid.center(*grid.col_row(cell))
        return round(x, 1), round(y, 1), cell

    def place_point(lon, lat, g):
        """A plant's own hex when it is Taiwanese land (or right next to it), else its township's centre hex."""
        x, y = proj(lon, lat)
        cell = grid.cell_at(x, y)
        if cell >= 0 and owner[cell] < 0:
            near = [n for n in grid.neighbours(cell) if owner[n] >= 0]
            cell = min(near, key=lambda n: (grid.center(*grid.col_row(n))[0] - x) ** 2 + (grid.center(*grid.col_row(n))[1] - y) ** 2) if near else -1
        if cell < 0:
            return place_town(g)
        return round(x, 1), round(y, 1), cell

    def item(type_id, g, name, value, detail, pos):
        county = g[:5]
        return {"type": type_id, "name": name, "x": pos[0], "y": pos[1], "cell": pos[2], "value": value, "detail": detail,
                "state": abbr.get(county), "cbsa": county, "town": g}

    items, log = [], defaultdict(list)

    # --- heavy industry -----------------------------------------------------------------------------------------
    ghg = load_interim_payload(GHG)
    code_type = {c: t for t, codes in HEAVY.items() for c in codes}
    groups: dict[tuple[str, str], list] = defaultdict(list)
    for p in ghg["data"]["plants"]:
        t = code_type.get(p["code"])
        if t is None:
            continue
        g = towns.town(p["county"], p["town"])
        if g is None:
            log["unmatched"].append(f"{p['county']}{p['town']} {p['name']}")
            continue
        groups[(t, g)].append(p)
    for (t, g), plants in groups.items():
        total = sum(p["t"] for p in plants)
        if total < HEAVY_MIN_T:
            log["below"].append(f"{TYPE[t]['name']} {town_name[g]} {total / 1e4:.1f}")
            continue
        plants.sort(key=lambda p: -p["t"])
        top = plants[0]
        located = next((p for p in plants if p["lon"] is not None), None)
        pos = place_point(located["lon"], located["lat"], g) if located else place_town(g)
        if pos is None:
            log["off_map"].append(f"{TYPE[t]['name']} {town_name[g]}")
            continue
        where = "" if located is top else ("；圖示放在有登記位置的工廠" if located else "；圖示放在鄉鎮市區中心（列管資料沒有位置）")
        detail = (f"{len(plants)} 座申報排放的工廠，最大：{top['name']}（{top['t'] / 1e4:,.1f} 萬公噸）{where}" if len(plants) > 1
                  else f"{top['name']}{where}")
        items.append(item(t, g, f"{town_name[g]}{TYPE[t]['name']}", round(total / 1e4, 1), detail, pos))

    # --- clusters -----------------------------------------------------------------------------------------------
    census = load_interim_payload(CENSUS)
    ind = census["data"]["industries"]
    for t, names in CLUSTER.items():
        missing = [n for n in names if n not in ind]
        if missing:
            raise ValueError(f"census industries not found: {missing}")
        counts: dict[str, int] = defaultdict(int)
        for n in names:
            for g, k in ind[n].items():
                counts[g] += k
        national = sum(counts.values())
        picks = sorted(((k, g) for g, k in counts.items() if k >= CLUSTER_MIN and k >= CLUSTER_SHARE * national), reverse=True)
        for k, g in picks[:CLUSTER_TOP]:
            pos = place_town(g)
            if pos is None:
                log["off_map"].append(f"{TYPE[t]['name']} {town_name.get(g, g)}")
                continue
            detail = f"{'、'.join(names)}：{k:,} 家，占全國 {national:,} 家的 {k / national:.1%}（2021 年底）"
            items.append(item(t, g, f"{town_name[g]}{TYPE[t]['name']}", k, detail, pos))
        if not picks:
            log["empty"].append(TYPE[t]["name"])

    # --- the largest listed companies ----------------------------------------------------------------------------
    twse = load_interim_payload(TWSE)
    def town_of(c):
        if c["town"]:
            return c["town"]
        hint = next((v for k, v in ADDRESS_TOWN.items() if c["address"].startswith(k)), None)
        return towns.town(*hint) if hint else None

    # The largest companies of each county: by the township of the head office, else by the county its address
    # starts with (an address without a township still names its county).
    leaders: dict[str, list] = defaultdict(list)
    for c in twse["data"]["companies"]:
        g = town_of(c)
        county = g[:5] if g else towns.county(c["address"].replace("台", "臺")[:3])
        if county and len(leaders[county]) < LEADERS_PER_COUNTY:
            leaders[county].append({"name": c["name"], "code": c["code"], "cap": round(c["cap"])})

    for rank, c in enumerate(twse["data"]["companies"][:LISTED_TOP], 1):
        g = town_of(c)
        pos = place_town(g) if g else None
        if pos is None:
            log["off_map"].append(f"{c['name']} {c['address']}")
            continue
        detail = f"市值第 {rank} 名 · 股票代號 {c['code']} · 總公司：{c['address']}"
        items.append(item("listed", g, c["name"], round(c["cap"] / 1e12, 2), detail, pos))

    order = {t["id"]: i for i, t in enumerate(TYPES)}
    items.sort(key=lambda it: (order[it["type"]], -it["value"]))

    def summarise(rows):
        out = {}
        for t in TYPES:
            vals = [it["value"] for it in rows if it["type"] == t["id"]]
            if vals:
                out[t["id"]] = {"count": len(vals), "value": round(sum(vals), 1), "unit": t["unit"]}
        return out

    national = {t["id"]: {"count": 0, "value": 0, "unit": t["unit"]} for t in TYPES}
    national.update(summarise(items))
    states = {}
    for a in sorted({it["state"] for it in items if it["state"]}):
        states[a] = summarise([it for it in items if it["state"] == a])
    used = [t for t in TYPES if national[t["id"]]["count"]]
    write_web("industry.json", {
        "vintage": {GHG: ghg["vintage"], CENSUS: census["vintage"], TWSE: twse["vintage"]},
        "sources": [GHG, CENSUS, TWSE],
        "types": used, "items": items,
        "leaders": {"date": twse["data"]["date"], "source": TWSE, "counties": dict(sorted(leaders.items())),
                    "note": f"總公司登記在本縣市的上市公司，市值＝已發行股數 × {twse['data']['date'].replace('-', '/')} 收盤價（臺灣證券交易所）。"},
        "summary": {"note": SUMMARY_NOTE, "national": {t["id"]: national[t["id"]] for t in used}, "states": states},
    })
    for t in used:
        rows = [it for it in items if it["type"] == t["id"]]
        print(f"    {t['name']:6s} {len(rows):2d}  " + "、".join(f"{county_name[it['cbsa']][:2]}{town_name[it['town']]} {it['value']:g}" for it in rows[:7]))
    for k in ("unmatched", "off_map", "empty"):
        if log[k]:
            print(f"    ! {k}: {log[k][:8]}")
    print(f"    {len(items)} industry sites ({len(log['below'])} township groups below {HEAVY_MIN_T // 10000} 萬公噸 not shown)")


def check(web_dir) -> list[tuple[str, str]]:
    """industry.json: the resources.json shape, cells on Taiwanese land, summary totals."""
    from pathlib import Path

    web_dir = Path(web_dir)
    path = web_dir / "industry.json"
    if not path.exists():
        return [("NOTE", "industry.json not built")]
    doc = json.loads(path.read_text())
    out = []
    types = {t["id"]: t for t in doc["types"]}
    bad = [it["name"] for it in doc["items"] if it["type"] not in types or not isinstance(it["value"], (int, float)) or it["value"] <= 0]
    out.append(("FAIL", f"industry.json: bad items {bad[:5]}") if bad else ("PASS", f"industry.json: {len(doc['items'])} sites of {len(types)} types"))
    if (web_dir / "world.json").exists():
        world = json.loads((web_dir / "world.json").read_text())
        n = world["grid"]["cols"] * world["grid"]["rows"]
        off = [it["name"] for it in doc["items"] if not 0 <= it["cell"] < n or world["owner"][it["cell"]] < 0]
        out.append(("FAIL", f"industry.json: sites not on Taiwanese land {off[:5]}") if off else ("PASS", "industry.json: every site is on a Taiwanese land hex"))
        abbrs = {s["abbr"] for s in world["states"]}
        if any(it["state"] not in abbrs for it in doc["items"]):
            out.append(("FAIL", "industry.json: unknown county code on an item"))
    for tid, s in doc["summary"]["national"].items():
        rows = [it["value"] for it in doc["items"] if it["type"] == tid]
        if s["count"] != len(rows) or abs(s["value"] - sum(rows)) > 0.06 * max(1, len(rows)):
            out.append(("FAIL", f"industry.json: summary of {tid} does not match its items"))
    return out
