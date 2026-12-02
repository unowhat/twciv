// The largest listed companies headquartered in each county (industry.json `leaders`, pipeline/build/industry.py).
import { esc } from "../format.js";

let L = null;
/** {date, note, counties: {COUNTYCODE: [{name, code, cap}]}} or null. */
export function setLeaders(doc) { L = doc && doc.counties ? doc : null; }

const cap = (v) => (v >= 1e12 ? `NT$${(v / 1e12).toFixed(v >= 1e13 ? 1 : 2)} 兆` : `NT$${Math.round(v / 1e8).toLocaleString("en-US")} 億`);

/** {title, html} for a city / county panel, or null when no listed company has its head office there. */
export function leadersSection(id) {
  const rows = L?.counties?.[String(id)];
  if (!rows?.length) return null;
  const max = rows[0].cap;
  const html = rows.map((c, i) => `<div class="ld-row"><span class="ld-rk">${i + 1}</span><span class="ld-name">${esc(c.name)} <span class="muted">${esc(c.code)}</span></span>
      <span class="ld-cap">${cap(c.cap)}</span><span class="ld-bar"><i style="width:${Math.max(2, (c.cap / max) * 100).toFixed(1)}%"></i></span></div>`).join("")
    + `<p class="el-foot muted">${esc(L.note || "")}</p>`;
  return { title: "龍頭企業 · 上市公司市值", html };
}
