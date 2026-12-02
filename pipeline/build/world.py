"""The map itself: hex grid, land/water, relief, land cover, states, counties, rivers.

Also saves interim "_world" (grid + projection + per-cell state/county/water/cover)
so the other builders can drop their data onto the same hexes.
"""

from __future__ import annotations

import math
from collections import Counter

from ..core.geo import HEX_KM, HEX_RADIUS, SCALE, MapProjection, ScaledAlbers, Shape, ShapeIndex
from ..core.hexgrid import SQRT3, HexGrid
from ..core.store import load_interim, save_interim, write_web

REQUIRES = ["tw_boundaries", "natural_earth", "srtm15", "worldcover", "tw_rivers"]
PRODUCES = ["_world", "world.json"]

# Map units, not km: the map is real km × SCALE (core/geo.py), so a 25-unit hex is HEX_KM km across its corners.
HEX_RADIUS_KM = HEX_RADIUS
MARGIN_KM = 200.0
FOREIGN_SKIP = {"Taiwan"}  # Natural Earth's own Taiwan outline: the county outlines decide Taiwan's land

# Cell owner codes (besides state index >= 0)
WATER, FOREIGN = -1, -2

# --- tables (written to world.json so the frontend and Almanac read one definition) ---------

LAND, OCEAN, COAST, LAKE = range(4)
TIDAL_SEA_SHARE = 0.5  # share of ETOPO samples below 0 m that keeps a sea-centred hex as water
COAST_DEPTH_M = -200
WATER_TABLE = [
    {"id": LAND, "name": "陸地", "rule": "六角格的 7 個取樣點（中心＋6 個）中至少 4 個落在內政部縣市界或 Natural Earth 國界內；但若中心在海上且 SRTM15+ 平均高程不高於海平面，或至少一半 SRTM15+ 樣本在海平面以下，則維持水域（潟湖與潮間帶）。"},
    {"id": OCEAN, "name": "外海", "color": "#1b4266", "rule": "水深超過 200 m 且不與陸地相鄰的海域。"},
    {"id": COAST, "name": "近海", "color": "#2d6d97", "rule": "與陸地格相鄰，或水深淺於 200 m（SRTM15+ 平均）的海域。"},
    {"id": LAKE, "name": "湖泊", "color": "#3a80b0", "rule": "水域格（7 個取樣點多數不在陸地上），且落在 Natural Earth 1:50m 湖泊內的點多於海上的點，或高於海平面。"},
]

WATER_NOTE = (
    "內政部縣市界（taiwan-atlas）與 Natural Earth 1:50m 國界（福建沿岸）並不完全接合。SRTM15+ 平均高程高於海平面"
    "（且不到一半樣本在海平面以下）的海上六角格，若 6 個鄰格中至少 4 個是陸地，或同時接觸臺灣與境外陸地，就改為陸地，"
    "歸屬鄰格多數的所屬單位。寬度不到半格的水庫算陸地。中心在海上且 SRTM15+ 平均高程不高於海平面、或至少一半樣本在海平面"
    "以下的格子，維持水域（潟湖與潮間帶）。海上六角格的高程是其海平面以下 SRTM15+ 樣本的平均（即水深）。東沙與南沙"
    "（高雄市旗津區）在地圖範圍外。"
)

FLAT, HILLS, MOUNTAINS, PEAKS = range(4)
LAND_MIN_ALT_M = -100  # ETOPO samples below this inside a land hex are treated as sea floor
MOUNTAIN_MIN_M = 1000  # Taiwan's official landform classes: plains < 100 m, hills 100-1,000 m, mountains above
RELIEF_TABLE = [
    {"id": FLAT, "name": "平原", "rule": "既非丘陵也非山地：平原，以及地勢高但平坦（高程起伏小於 30 m）的台地。"},
    {"id": HILLS, "name": "丘陵", "rule": "格內高程標準差 ≥ 85 m，或平均高程 ≥ 100 m 且標準差 ≥ 30 m。"},
    {"id": MOUNTAINS, "name": "山地", "rule": f"平均高程 ≥ {MOUNTAIN_MIN_M:,} m（官方山地門檻），或高程標準差 ≥ 260 m。"},
    {"id": PEAKS, "name": "高山", "rule": "平均高程 ≥ 2,700 m（高山帶）。"},
]
RELIEF_NOTE = (
    f"取自 SRTM15+ 樣本（15 角秒，間距約 460 m，每格約 {round(2.598 * HEX_KM**2 / 0.21)} 個），只用高程 ≥ -100 m 的樣本，"
    "海灣與海床不計；若沒有樣本符合則全部採用。水域格一律為平原。"
)

URBAN_MIN_PCT = 30
# A hex is forest only when trees cover at least this share of its land. Taiwan is about 59% forest by the national land-use
# survey, but the satellite classes orchards, betel-nut groves and street trees as trees too, and "the largest class wins"
# turns a hex that is 45% trees into a forest hex: without this floor 78% of the land hexes came out as forest.
FOREST_MIN_PCT = 90
BROADLEAF_MAX_M, MIXED_MAX_M = 1500, 2500  # Taiwan's forest zones: broadleaf below, mixed, then conifer above
# id, key, name, colour, WorldCover codes, rule. Ids are fixed by docs/DATA_CONTRACTS.md (the frontend draws them).
COVER = [
    (1, "forest_deciduous", "闊葉林", "#4f7a35", [10], f"樹林（10）占格內陸地 ≥ {FOREST_MIN_PCT}%，且格的平均高程低於 {BROADLEAF_MAX_M:,} m：低地與淺山的常綠闊葉林。"),
    (2, "forest_evergreen", "針葉林", "#2f5a3a", [10], f"樹林占格內陸地 ≥ {FOREST_MIN_PCT}%，且平均高程在 {MIXED_MAX_M:,} m 以上：鐵杉、雲杉與冷杉。"),
    (3, "forest_mixed", "針闊葉混合林", "#43703f", [10], f"樹林占格內陸地 ≥ {FOREST_MIN_PCT}%，且平均高程在 {BROADLEAF_MAX_M:,}–{MIXED_MAX_M:,} m：櫟林、樟楠類與針葉樹混生。"),
    (4, "scrub", "灌叢", "#c9b07a", [20], "灌叢（20）是最大類別。"),
    (5, "grassland", "草地", "#a9b35a", [30], "草地（30）是最大類別：高山箭竹草原、河岸草地、公園與草坪。"),
    (6, "pasture", "牧草地", "#8fb04e", [], "未繪製：WorldCover 沒有牧草地類別（放牧地歸在草地或農地）。"),
    (7, "cropland", "農地", "#c2b84e", [40], "農地（40）是最大類別：水田、旱田與果園。"),
    (8, "wetland", "濕地", "#4f8a6e", [90, 95], "草本濕地（90）加紅樹林（95）是最大類別。"),
    (9, "urban", "都市", "#8a8378", [50], f"建成區（50）占格內陸地 ≥ {URBAN_MIN_PCT}%，不論其他類別多寡。"),
    (10, "barren", "裸地", "#bfae95", [60, 100], "裸露或稀疏植被（60）加苔蘚地衣（100）是最大類別：高山稜線、崩塌地與臺灣河川寬闊的礫石河床。"),
    (11, "ice", "冰雪", "#e8eef2", [70], "冰雪（70）是最大類別。"),
]
COVER_NOTE = (
    "取自 ESA WorldCover 2021（10 m，讀其 1/16 概覽層：像素約 148 m），在每個臺灣六角格內以格點取樣（約 500 點）。"
    "永久水體（80）與無資料像素不計；比例以其餘陸地點計算、四捨五入到整數百分比，都市門檻套用在四捨五入後的建成區比例。"
    f"樹林要占格內陸地 {FOREST_MIN_PCT}% 以上才算森林格，否則由其餘類別中最大的一類決定（衛星把果園、檳榔園與行道樹也算成樹，"
    "國土利用調查的森林只占約 59%）。"
    "WorldCover 只有單一樹林類別，所以森林類型依臺灣植群的海拔帶、以格的平均高程判定（闊葉林低於 "
    f"{BROADLEAF_MAX_M:,} m、混合林到 {MIXED_MAX_M:,} m、以上為針葉林）。WorldCover 沒有牧草地類別，所以各處牧草地皆為 0。"
    "境外格（福建沿岸）的地表覆蓋為 0（無）。"
)
# Groups competing for the dominant cover (urban is decided by its threshold first).
GROUPS = {
    "forest": (10,), "scrub": (20,), "grassland": (30,), "cropland": (40,),
    "wetland": (90, 95), "barren": (60, 100), "ice": (70,),
}
GROUP_ID = {"scrub": 4, "grassland": 5, "cropland": 7, "wetland": 8, "barren": 10, "ice": 11}
URBAN_ID = 9
PCT = {
    "forest": (10,), "crop": (40,), "pasture": (), "grass": (30,), "shrub": (20,),
    "wetland": (90, 95), "developed": (50,),
}
WC_STEP = 0.135 * SCALE  # lattice spacing in map units (~135 m real, a little under the 148 m pixel)


def classify_relief(mean: float, std: float) -> int:
    if mean >= 2700:
        return PEAKS
    if std >= 260 or mean >= MOUNTAIN_MIN_M:
        return MOUNTAINS
    if std >= 85 or (mean >= 100 and std >= 30):
        return HILLS
    return FLAT


def is_valley_floor(samples: list) -> bool:
    """True when the lower 60% of a hex's land samples is flat lowland (within 60 m, under 400 m): the hex is mostly
    valley floor even if a range at its edge makes the whole hex's spread look hilly or mountainous."""
    if len(samples) < 6:
        return False
    v = sorted(samples)
    lo = v[: max(3, int(len(v) * 0.6))]
    return lo[-1] < 400 and lo[-1] - lo[0] < 60


def forest_id(elev_m: float) -> int:
    if elev_m < BROADLEAF_MAX_M:
        return 1
    return 3 if elev_m < MIXED_MAX_M else 2


def dominant_cover(counts: Counter, land: int, elev_m: float = 0.0) -> int:
    """Cover id for a hex from its WorldCover class counts (land = points that are not water or no-data)."""
    if not land:
        return 0
    if round(100 * counts[50] / land) >= URBAN_MIN_PCT:  # same rounding as pct.developed
        return URBAN_ID
    best, best_n = None, 0
    for g, codes in GROUPS.items():  # dict order breaks ties
        n = sum(counts[c] for c in codes)
        if n > best_n:
            best, best_n = g, n
    if best is None:
        return 0  # only developed land below the urban threshold
    if best == "forest":
        if round(100 * counts[10] / land) >= FOREST_MIN_PCT:
            return forest_id(elev_m)
        # too few trees for a forest hex: the largest other class decides (a hex that is only trees and built land stays forest)
        rest, rest_n = None, 0
        for g, codes in GROUPS.items():
            n = sum(counts[c] for c in codes)
            if g != "forest" and n > rest_n:
                rest, rest_n = g, n
        return GROUP_ID[rest] if rest else forest_id(elev_m)
    return GROUP_ID[best]


def simplify(points: list[tuple[float, float]], min_km: float) -> list[tuple[float, float]]:
    out = [points[0]]
    for p in points[1:-1]:
        if math.dist(p, out[-1]) >= min_km:
            out.append(p)
    out.append(points[-1])
    return out


def clip_segment(p, q, w, h):
    """Liang–Barsky: the part of segment p→q inside [0,w]×[0,h], or None."""
    (x0, y0), (x1, y1) = p, q
    dx, dy = x1 - x0, y1 - y0
    t0, t1 = 0.0, 1.0
    for pk, qk in ((-dx, x0), (dx, w - x0), (-dy, y0), (dy, h - y0)):
        if pk == 0:
            if qk < 0:
                return None
            continue
        t = qk / pk
        if pk < 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
        if t0 > t1:
            return None
    return (x0 + t0 * dx, y0 + t0 * dy), (x0 + t1 * dx, y0 + t1 * dy)


def clip_polyline(pts, w, h) -> list[list[tuple[float, float]]]:
    """Split a polyline into the pieces that lie inside the map rectangle."""
    pieces, cur = [], []
    for p, q in zip(pts, pts[1:]):
        seg = clip_segment(p, q, w, h)
        if seg is None:
            if len(cur) >= 2:
                pieces.append(cur)
            cur = []
            continue
        a, b = seg
        if cur and math.dist(cur[-1], a) < 1e-9:
            cur.append(b)
        else:
            if len(cur) >= 2:
                pieces.append(cur)
            cur = [a, b]
        if b != q:  # left the map inside this segment
            pieces.append(cur)
            cur = []
    if len(cur) >= 2:
        pieces.append(cur)
    return pieces


def land_runs(pts, is_land, step: float = 2.0) -> list[list[tuple[float, float]]]:
    """Split a projected polyline (densified every `step` km) into the runs whose points satisfy is_land."""
    runs, cur = [], []
    for k, (p, q) in enumerate(zip(pts, pts[1:])):
        n = max(1, math.ceil(math.dist(p, q) / step))
        for j in range(0 if k == 0 else 1, n + 1):
            t = j / n
            pt = (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]))
            if is_land(pt):
                cur.append(pt)
            else:
                if len(cur) >= 2:
                    runs.append(cur)
                cur = []
    if len(cur) >= 2:
        runs.append(cur)
    return runs


def join_lines(lines: list[list[tuple[float, float]]], tol: float = 0.5) -> list[list[tuple[float, float]]]:
    """Greedily join polylines whose ends meet (within `tol` km), reversing pieces as needed."""
    lines = [list(l) for l in lines]
    joined = True
    while joined:
        joined = False
        for a in range(len(lines)):
            for b in range(len(lines)):
                if a == b or not lines[a] or not lines[b]:
                    continue
                la, lb = lines[a], lines[b]
                for la2, lb2 in ((la, lb), (la, lb[::-1]), (la[::-1], lb), (la[::-1], lb[::-1])):
                    if math.dist(la2[-1], lb2[0]) <= tol:
                        lines[a] = la2 + lb2[1:]
                        lines[b] = []
                        joined = True
                        break
        lines = [l for l in lines if l]
    return lines


def hex_lattice(radius: float, step: float) -> list[tuple[float, float]]:
    """Offsets of a square lattice (spacing `step`) that fall inside a pointy-top hex."""
    half_w = SQRT3 / 2 * radius
    n = int(radius // step) + 1
    out = []
    for iy in range(-n, n + 1):
        for ix in range(-n, n + 1):
            x, y = (ix + 0.5) * step, (iy + 0.5) * step
            if abs(x) <= half_w and abs(y) <= radius - abs(x) / SQRT3:
                out.append((x, y))
    return out


def majority(values: list, centre) -> object:
    """Most common value; ties go to `centre` if it is among the tied, else to the first seen."""
    counts = Counter(values)
    top = max(counts.values())
    tied = [v for v in counts if counts[v] == top]
    return centre if centre in tied else tied[0]


def build() -> None:
    bounds = load_interim("tw_boundaries")
    ne = load_interim("natural_earth")
    srtm = load_interim("srtm15")
    wc = load_interim("worldcover")
    tw_rivers = load_interim("tw_rivers")["rivers"]

    states = sorted(bounds["states"], key=lambda s: s["fips"])
    counties = sorted(bounds["counties"], key=lambda c: c["geoid"])

    # Projection: fit Taiwan, Penghu, Kinmen and Matsu with a margin.
    probe = MapProjection(0, 0, 0)
    xs, ys = [], []
    for s in states:
        for ring in s["rings"]:
            for lon, lat in ring:
                x, y = probe._albers(lon, lat)
                xs.append(x)
                ys.append(y)
    proj = MapProjection(min(xs), max(ys), MARGIN_KM)
    width = max(xs) - min(xs) + 2 * MARGIN_KM
    height = max(ys) - min(ys) + 2 * MARGIN_KM
    grid = HexGrid.covering(width, height, HEX_RADIUS_KM)
    print(f"    grid {grid.cols}×{grid.rows} = {grid.size} hexes of {HEX_KM:g} km ({HEX_RADIUS_KM:g} map units)")

    def shape(rings):
        return Shape([[proj(lon, lat) for lon, lat in r] for r in rings])

    state_idx = ShapeIndex([shape(s["rings"]) for s in states])
    county_idx = ShapeIndex([shape(c["rings"]) for c in counties], cell_km=60)
    foreign_idx = ShapeIndex([shape(c["rings"]) for c in ne["countries"] if c.get("name") not in FOREIGN_SKIP], cell_km=200)
    lake_idx = ShapeIndex([shape(l["rings"]) for l in ne["lakes"]])

    # --- elevation statistics per hex (land samples and all samples) -----------------------------
    stats_all = [[0, 0.0, 0.0] for _ in range(grid.size)]
    stats_land = [[0, 0.0, 0.0] for _ in range(grid.size)]
    samples_land = [[] for _ in range(grid.size)]  # land altitudes, for the peak height and the valley-floor test
    below_sea = [0] * grid.size  # ETOPO samples below 0 m ...
    below_sum = [0.0] * grid.size  # ... and their altitude sum
    def srtm_points():
        for r, row in enumerate(srtm["alt"]):
            lat = srtm["lat0"] + r * srtm["dlat"]
            for c, alt in enumerate(row):
                if alt is not None:
                    yield lat, srtm["lon0"] + c * srtm["dlon"], alt

    for lat, lon, alt in srtm_points():
        i = grid.cell_at(*proj(lon, lat))
        if i < 0:
            continue
        if alt < 0:
            below_sea[i] += 1
            below_sum[i] += alt
        for st in (stats_all[i], stats_land[i]) if alt >= LAND_MIN_ALT_M else (stats_all[i],):
            st[0] += 1
            st[1] += alt
            st[2] += alt * alt
        if alt >= LAND_MIN_ALT_M:
            samples_land[i].append(alt)

    def sea_share(i):
        return below_sea[i] / stats_all[i][0] if stats_all[i][0] else 0.0

    def mean_std(st):
        n, s1, s2 = st
        if not n:
            return None, None
        m = s1 / n
        return m, math.sqrt(max(0.0, s2 / n - m * m))

    # --- ownership: majority of 7 sample points --------------------------------------------------
    # The centre plus six points 60% of the way to each corner. Each point is lake, a state, foreign
    # land or other water; the majority decides (the centre breaks ties). All seven also give an
    # area-weighted county mix for lenses.
    offsets = [(0.0, 0.0)] + [
        (0.6 * HEX_RADIUS_KM * math.cos(math.radians(60 * k - 30)), 0.6 * HEX_RADIUS_KM * math.sin(math.radians(60 * k - 30)))
        for k in range(6)
    ]
    owner = [WATER] * grid.size
    water = [OCEAN] * grid.size
    for i in range(grid.size):
        cx, cy = grid.center(*grid.col_row(i))
        kinds = []
        for dx, dy in offsets:
            x, y = cx + dx, cy + dy
            if lake_idx.locate(x, y) >= 0:
                kinds.append("lake")
            elif (s := state_idx.locate(x, y)) >= 0:
                kinds.append(s)
            elif foreign_idx.locate(x, y) >= 0:
                kinds.append(FOREIGN)
            else:
                kinds.append("sea")
        land = [k for k in kinds if not isinstance(k, str)]
        m_all, _ = mean_std(stats_all[i])
        # Tidal bays (Chesapeake, Mobile, Biscayne, Puget Sound) are narrower than half a hex; keep them
        # water when the centre is sea and the hex is mostly at or below sea level in ETOPO1.
        tidal = kinds[0] == "sea" and m_all is not None and (m_all <= 0 or sea_share(i) >= TIDAL_SEA_SHARE)
        if len(land) * 2 > len(kinds) and not tidal:
            us = [k for k in land if k >= 0]
            n_foreign = len(land) - len(us)
            if len(us) > n_foreign or (len(us) == n_foreign and kinds[0] != FOREIGN):
                owner[i] = majority(us, kinds[0])
            else:
                owner[i] = FOREIGN
            water[i] = LAND
        else:
            wet = [k for k in kinds if isinstance(k, str)]
            # Points in neither the lake nor the land outlines are usually sea, but next to a lake they are
            # mostly gaps between the two datasets' shorelines, so a lake hex needs only to be above sea level.
            above_sea = m_all is not None and m_all > 0
            lakeish = "lake" in wet and (above_sea or majority(wet, kinds[0] if kinds[0] in wet else "lake") == "lake")
            water[i] = LAKE if lakeish else OCEAN

    # Sliver fix: Census (1:20M) and Natural Earth (1:50m) outlines don't meet exactly, leaving water hexes
    # on land along the 49th parallel and the Rio Grande. A non-lake water hex whose ETOPO mean is above sea
    # level becomes land if at least 4 of its neighbours are land, or if it touches both US and foreign land.
    # It takes its land neighbours' majority owner.
    slivers = []
    for i in range(grid.size):
        if water[i] != OCEAN:
            continue
        m, _ = mean_std(stats_all[i])
        land_nb = [owner[j] for j in grid.neighbours(i) if water[j] == LAND]
        border = FOREIGN in land_nb and any(o >= 0 for o in land_nb)
        if m is not None and m > 0 and sea_share(i) < TIDAL_SEA_SHARE and (len(land_nb) >= 4 or border):
            slivers.append((i, Counter(land_nb).most_common(1)[0][0]))
    for i, o in slivers:
        owner[i], water[i] = o, LAND
    print(f"    {len(slivers)} sliver water hexes turned into land: {[i for i, _ in slivers]}")

    # --- townships for Taiwanese cells -------------------------------------------------------------------
    county = [-1] * grid.size
    county_samples: list[list[int]] = [[] for _ in range(grid.size)]
    for i in range(grid.size):
        if owner[i] >= 0:
            cx, cy = grid.center(*grid.col_row(i))
            county_samples[i] = [county_idx.locate(cx + dx, cy + dy) for dx, dy in offsets]
    # Hexes whose seven points all miss the county polygons (e.g. reclaimed slivers) borrow the most
    # common county of their same-state neighbours for the centre sample.
    borrowed = 0
    for i in range(grid.size):
        smp = county_samples[i]
        if smp and max(smp) < 0:
            nb = [k for j in grid.neighbours(i) if owner[j] == owner[i] for k in county_samples[j] if k >= 0]
            if nb:
                smp[0] = Counter(nb).most_common(1)[0][0]
                borrowed += 1
    # The hex's county must lie in its owner state (majority ownership can differ from the centre point):
    # the centre if it does, else the most common in-state sample, else any sample. county_samples keep
    # every point, so lenses still area-weight across state lines.
    county_state = [c["state_fips"] for c in counties]
    off_state = 0
    for i, smp in enumerate(county_samples):
        valid = [k for k in smp if k >= 0]
        if not valid:
            continue
        same = [k for k in valid if county_state[k] == states[owner[i]]["fips"]]
        pool = same or valid
        county[i] = smp[0] if smp[0] in pool else Counter(pool).most_common(1)[0][0]
        off_state += not same
    print(f"    {borrowed} hexes borrowed a neighbour's township; {off_state} have no township in their own 縣市")

    # --- elevation, water depth classes and relief -------------------------------------------------
    elev = [0] * grid.size
    relief = [FLAT] * grid.size
    elev_max = [0] * grid.size  # highest land sample (m): snow on high ranges whose mean is held down by valleys
    valley_floor = 0
    no_elev = 0
    for i in range(grid.size):
        if water[i] == LAND:
            m, sd = mean_std(stats_land[i])
            if m is None:
                m, sd = mean_std(stats_all[i])
                m = None if m is None else max(m, 0.0)
            if m is None:
                no_elev += 1
                continue  # elev 0, flat
            elev[i] = round(m)
            relief[i] = classify_relief(max(m, 0.0), sd)
            if relief[i] in (HILLS, MOUNTAINS) and is_valley_floor(samples_land[i]):
                relief[i] -= 1  # mostly flat lowland with a range at one edge (the Central Valley's rim)
                valley_floor += 1
            if samples_land[i]:
                elev_max[i] = max(0, round(max(samples_land[i])))
        else:
            m, _ = mean_std(stats_all[i])
            if m is None:
                no_elev += 1
                elev[i] = -4000  # outside the elevation window: assume deep ocean
            elif water[i] != LAKE and below_sea[i]:
                elev[i] = round(below_sum[i] / below_sea[i])  # sea: mean depth of the samples under water
            else:
                elev[i] = min(round(m), 0)
            if water[i] == OCEAN:
                near_land = any(water[j] == LAND for j in grid.neighbours(i))
                water[i] = COAST if near_land or elev[i] > COAST_DEPTH_M else OCEAN
    print(f"    {no_elev} hexes without elevation samples; {valley_floor} valley-floor hexes eased one relief class")

    # --- land cover from WorldCover --------------------------------------------------------------
    rows, legend = wc["rows"], wc["legend"]
    lon0, lat0, px, ncols, nrows = wc["lon0"], wc["lat0"], wc["px"], wc["cols"], len(rows)
    lattice = hex_lattice(HEX_RADIUS_KM, WC_STEP)
    cover = [0] * grid.size
    pct = {k: [0] * grid.size for k in PCT}
    no_cover = 0
    for i in range(grid.size):
        if owner[i] < 0:
            continue
        cx, cy = grid.center(*grid.col_row(i))
        counts: Counter = Counter()
        for ox, oy in lattice:
            lon, lat = proj.inverse(cx + ox, cy + oy)
            c, r = round((lon - lon0) / px), round((lat0 - lat) / px)
            if 0 <= c < ncols and 0 <= r < nrows:
                counts[rows[r][c]] += 1
        counts = Counter({legend[ch]: n for ch, n in counts.items()})
        land = sum(n for code, n in counts.items() if code not in (0, 80))
        cover[i] = dominant_cover(counts, land, elev[i])
        if not land:
            no_cover += 1
            continue
        for k, codes in PCT.items():
            pct[k][i] = round(100 * sum(counts[c] for c in codes) / land)
    print(f"    {len(lattice)} WorldCover points per hex; {no_cover} Taiwanese hexes without land-cover samples")

    # --- rivers ----------------------------------------------------------------------------------
    # Lake centerlines are kept only where they cross land hexes (reservoirs narrower than half a hex,
    # e.g. Lake Sakakawea or Lake Mead), so rivers don't stop in the middle of land; over water hexes they go.
    def on_land(pt):
        c = grid.cell_at(*pt)
        return c >= 0 and water[c] == LAND

    by_river: dict[tuple, list] = {}
    for r in ne["rivers"] + tw_rivers:
        if r["rank"] > 8:
            continue
        line = [proj(lon, lat) for lon, lat in r["line"]]
        if (r.get("featurecla") or "").startswith("Lake Centerline"):
            parts = [run for p in clip_polyline(line, width, height) for run in land_runs(p, on_land)]
        else:
            parts = clip_polyline(line, width, height)
        by_river.setdefault((r["name"], r["rank"]), []).extend(parts)
    rivers = []
    for (name, rank), parts in by_river.items():
        for piece in join_lines(parts):
            if sum(math.dist(a, b) for a, b in zip(piece, piece[1:])) < 1.0:
                continue  # a corner clipped down to nothing
            pts = simplify(piece, 4.0)
            if len(pts) >= 2:
                rivers.append({"name": name, "rank": rank, "pts": [round(v, 1) for p in pts for v in p]})

    cover_table = [{"id": 0, "key": "none", "name": "無", "rule": "水域、境外陸地，或沒有 WorldCover 陸地像素。"}] + [
        {"id": cid, "key": key, "name": name, "color": color, "worldcover": codes, "rule": rule}
        for cid, key, name, color, codes, rule in COVER
    ]
    tables = {
        "water": WATER_TABLE,
        "relief": RELIEF_TABLE,
        "cover": cover_table,
        "notes": {"water": WATER_NOTE, "relief": RELIEF_NOTE, "cover": COVER_NOTE},
    }
    states_out = [{"fips": s["fips"], "abbr": s["abbr"], "name": s["name"], "name_en": s["name_en"]} for s in states]
    write_web(
        "world.json",
        {
            "version": 2,
            "grid": grid.to_dict(),
            "width": round(width, 1),
            "height": round(height, 1),
            "margin": MARGIN_KM,
            "projection": proj.to_dict(),
            "owner": owner,
            "county": county,
            "elev": elev,
            "elev_max": elev_max,
            "water": water,
            "relief": relief,
            "cover": cover,
            "pct": pct,
            "tables": tables,
            "states": states_out,
            "counties": [{"geoid": c["geoid"], "name": c["name"], "name_en": c["name_en"]} for c in counties],
            "rivers": rivers,
        },
    )
    save_interim(
        "_world",
        {
            "grid": grid.to_dict(),
            "projection": proj.to_dict(),
            "owner": owner,
            "county": county,
            "county_samples": county_samples,
            "states": [s["fips"] for s in states],
            "counties": [c["geoid"] for c in counties],
            "water": water,
            "cover": cover,
            "pct": pct,
        },
    )
