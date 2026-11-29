"""sources.json – the Almanac's bibliography, generated from the registry + manifests.

Each source cites only the raw files its latest process() used (interim "files"),
or every manifest entry if it did not say.
"""

import json

from ..core.fetch import read_manifest
from ..core.paths import WEB_DATA
from ..core.store import load_interim_payload, write_web
from ..sources import SOURCES
from .catalog_zh import LICENSES, ZH

REQUIRES: list[str] = []
PRODUCES = ["sources.json"]
RUN_LAST = True
MAX_FILES = 12  # files listed per source
CORE = ["ris_population", "dgbas_labor", "ics_census", "mof_county_income", "tw_boundaries", "srtm15", "worldcover",
        "natural_earth"]


def build() -> None:
    out = []
    # A checkout that rebuilds only some layers has not processed the other sources: their published entries
    # (files, hashes, vintage) are kept as they are instead of being emptied.
    path = WEB_DATA / "sources.json"
    published = {e["id"]: e for e in json.loads(path.read_text())} if path.exists() else {}
    kept = []
    for s in SOURCES:
        try:
            payload = load_interim_payload(s.id)
        except FileNotFoundError:
            payload = {}
        manifest = read_manifest(s.id)
        if not payload and s.id in published:
            out.append(published[s.id])
            kept.append(s.id)
            continue
        used = payload.get("files")  # raw files the latest process() said it used, else cite them all
        names = sorted(manifest) if used is None else [f for f in sorted(used) if f in manifest]
        if used is not None and len(names) < len(used):
            print(f"    ! {s.id}: {len(used) - len(names)} used file(s) missing from manifest")
        files = [
            {"file": name, "url": m["url"], "retrieved": m["retrieved"], "sha256": m["sha256"], "bytes": m["bytes"]}
            for name in names
            for m in [manifest[name]]
        ]
        # A source made of hundreds of small pages (one per township or plant) lists its first files and says how
        # many more there are: sources.json loads with the app, and every file stays in data/raw/<id>/manifest.json.
        more = max(0, len(files) - MAX_FILES)
        files = files[:MAX_FILES]
        vintage = payload.get("vintage")
        info = s.info.to_dict()
        zh = ZH.get(s.id)
        if zh is None:
            print(f"    ! {s.id}: no 繁中 entry in catalog_zh.py, shown in English")
        else:
            info.update({k: zh[k] for k in ("title", "publisher", "description", "used_for") if k in zh})
            vintage = zh.get("vintage", {}).get(vintage, vintage)  # a refreshed (changed) vintage stays English
        info["license"] = LICENSES.get(info["license"], info["license"])
        out.append({**info, "vintage": vintage, "files": files, **({"files_more": more} if more else {})})
    # The core sources lead (the Almanac lists them in this order and the share image credits the first publishers);
    # the rest keep registry order.
    if kept:
        print(f"    {len(kept)} sources not processed here keep their published entry")
    rank = {sid: i for i, sid in enumerate(CORE)}
    out.sort(key=lambda s: rank.get(s["id"], len(CORE)))
    write_web("sources.json", out)
