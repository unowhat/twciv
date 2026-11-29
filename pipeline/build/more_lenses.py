"""Three more township lenses, kept apart from lenses.json so they can be rebuilt on their own:

* ``pop_change``   change in registered population over the years ris_population covers (2020 → 2025);
* ``infants``      residents aged 0 per 1,000 residents at the end of the year: close to the birth rate (babies
                   born that year and still registered there), without needing a births table;
* ``home_change``  change in the median price per square metre of home sales over five years.

``extra_lenses.json`` has the lenses.json shape; the app appends its lenses to the existing groups. Changes are
fractions with the format ``spct`` (signed percent). Red is up and green is down, as on Taiwan's stock boards.
"""

from __future__ import annotations

from ..core.store import load_interim_payload, write_web
from .elections import sample_world
from .lenses import hex_weights, representative_cells, spread

REQUIRES = ["world.json", "tw_boundaries", "ris_population", "ris_demographics", "lvr_prices", "lvr_prices_past"]
PRODUCES = ["extra_lenses.json"]

MIN_SALES = 10  # a township's price change is shown only with at least this many home sales in each period
UP_DOWN = ["#0f6b2f", "#4faa5c", "#b9dba0", "#f3efe2", "#f2b48c", "#de5a3a", "#b3160f"]  # green (down) … red (up)


def build() -> None:
    world, bounds = sample_world()
    geoids = world["counties"]
    pop_p, demo_p = load_interim_payload("ris_population"), load_interim_payload("ris_demographics")
    now_p, past_p = load_interim_payload("lvr_prices"), load_interim_payload("lvr_prices_past")
    rp, demo = pop_p["data"], demo_p["data"]
    years = rp["years"]
    pop = [rp["towns"][g]["pop"][-1] if g in rp["towns"] else None for g in geoids]
    rep = representative_cells(world, bounds, far=True)
    _people, weights, _area, _notes = hex_weights(world, pop, rep)

    def town(fn):
        out = []
        for g in geoids:
            try:
                out.append(fn(g))
            except (KeyError, TypeError, ZeroDivisionError):
                out.append(None)
        return out

    change = town(lambda g: rp["towns"][g]["pop"][-1] / rp["towns"][g]["pop"][0] - 1)
    infants = town(lambda g: 1000 * demo["towns"][g]["age_0"] / demo["towns"][g]["pop"])

    def price(g):
        a, b = now_p["data"]["towns"][g], past_p["data"]["towns"][g]
        if a["sales"] < MIN_SALES or b["sales"] < MIN_SALES:
            return None
        return a["median_per_m2"] / b["median_per_m2"] - 1

    home = town(price)
    nat_infants = 1000 * sum(t["age_0"] for t in demo["towns"].values()) / sum(t["pop"] for t in demo["towns"].values())
    base = {"scale": "linear", "higher_is": "neutral"}
    lenses = [
        {**base, "id": "pop_change", "group": "people", "name": "人口增減", "icon": "l-pop-change", "emoji": "📉", "format": "spct",
         "unit": f"{years[0]} 至 {years[-1]} 年底戶籍人口變化", "source": "ris_population", "ramp": UP_DOWN, "domain": [-0.1, 0.1],
         "values": spread(weights, change, 4),
         "description": f"各鄉鎮市區 {years[-1]} 年底的戶籍人口與 {years[0]} 年底相比。紅色在長大，綠色在縮小。",
         "note": "戶籍人口，不是實際居住人口。"},
        {**base, "id": "infants", "group": "people", "name": "新生兒", "icon": "l-infants", "emoji": "👶", "format": "float",
         "unit": "每千人 0 歲人口", "source": "ris_demographics",
         "ramp": ["#1b1035", "#4b2377", "#9a3b8a", "#e0645e", "#f9b24a", "#fff3a8"], "domain": [2, 12],
         "values": spread(weights, infants, 2),
         "description": f"{demo['year']} 年底每千位居民中 0 歲的人數，接近當年的出生率。全國是 {nat_infants:.1f}。",
         "note": "以年底設籍的 0 歲人口計算，不是出生登記數。"},
        {**base, "id": "home_change", "group": "prosperity", "name": "房價漲幅", "icon": "l-home-change", "emoji": "📈", "format": "spct",
         "unit": "住宅成交單價中位數的五年變化", "source": "lvr_prices_past", "ramp": UP_DOWN, "domain": [-0.8, 0.8],
         "values": spread(weights, home, 4),
         "description": f"住宅買賣每平方公尺單價的中位數，{now_p['data']['seasons'][0]}–{now_p['data']['seasons'][-1]} 季與五年前"
                        f"（{past_p['data']['seasons'][0]}–{past_p['data']['seasons'][-1]} 季）相比。紅漲綠跌。",
         "note": f"兩個期間各至少 {MIN_SALES} 筆成交才顯示；新竹市與嘉義市的登錄沒有分區，不顯示。成交的房屋類型不同，不是同一批房子的漲幅。"},
    ]
    for l in lenses:
        have = [v for v in l["values"] if v is not None]
        print(f"    lens {l['id']:12s} hexes {len(have)}  median {sorted(have)[len(have) // 2]}")
    write_web("extra_lenses.json", {"vintage": f"戶籍登記 {years[-1]} 年底；實價登錄 {now_p['data']['seasons'][-1]}", "groups": [], "lenses": lenses})


def check(web_dir) -> list[tuple[str, str]]:
    """extra_lenses.json: one value per cell, changes within a sane range."""
    import json
    from pathlib import Path

    path = Path(web_dir) / "extra_lenses.json"
    if not path.exists() or not (Path(web_dir) / "world.json").exists():
        return [("NOTE", "extra_lenses.json not built")]
    doc = json.loads(path.read_text())
    world = json.loads((Path(web_dir) / "world.json").read_text())
    n = world["grid"]["cols"] * world["grid"]["rows"]
    out = []
    for l in doc["lenses"]:
        vals = [v for v in l["values"] if v is not None]
        bad = len(l["values"]) != n or (l["format"] == "spct" and any(not -1 < v < 20 for v in vals))
        out.append(("FAIL" if bad else "PASS", f"extra lens {l['id']}: {len(vals)} hexes, range {min(vals)}…{max(vals)}"))
    return out
