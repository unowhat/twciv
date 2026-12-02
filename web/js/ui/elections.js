// The 2026 local elections (data/elections.json, pipeline/build/elections.py), prepared once for the panels, the
// tooltip and the banners. Everything here is optional: without the file every function answers "nothing".
import { esc, int } from "../format.js";

let E = null;

/** Hand over elections.json (or null). Returns the prepared object. */
export function setElections(doc) {
  if (!doc || !Array.isArray(doc.cities)) { E = null; return null; }
  const party = new Map(doc.parties.map((p) => [p.id, p]));
  E = {
    doc, party,
    city: new Map(doc.cities.map((c) => [String(c.id), c])),
    town: new Map(doc.towns.map((t) => [String(t.id), t])),
  };
  return E;
}
export const elections = () => E;

const FALLBACK = { id: "other", short: "其他", name: "其他政黨", color: "#b58ad6" };
export const partyOf = (id) => E?.party.get(id) || FALLBACK;
export const pct1 = (v) => (Number.isFinite(v) ? `${v.toFixed(1)}%` : "–");
export const share1 = (v) => (Number.isFinite(v) ? `${(v * 100).toFixed(1)}%` : "–");
export const signed1 = (v) => {
  if (!Number.isFinite(v)) return "–";
  const r = Math.round(v * 10) / 10; // sign of the rounded value, so −0.04 reads 0.0, not −0.0
  return `${r > 0 ? "+" : r < 0 ? "−" : ""}${Math.abs(r).toFixed(1)}`;
};
/** A party chip: a coloured dot and the short name. */
export const partyChip = (id) => {
  const p = partyOf(id);
  return `<span class="el-party"><i style="background:${esc(p.color)}"></i>${esc(p.short)}</span>`;
};
const year = (d) => String(d || "").slice(0, 4);

/** What happened to the seat, in a few words: 連任 / 政黨輪替 / 同黨接棒 … */
export function outcomeOf(c) {
  const a = partyOf(c.prev.winner.party).short, b = partyOf(c.winner.party).short;
  if (c.same_person) return c.flipped ? { tag: "連任", note: `${a} → ${b}`, kind: "hold" } : { tag: "連任", note: "", kind: "hold" };
  if (c.flipped) return { tag: "政黨輪替", note: `${a} → ${b}`, kind: "flip" };
  return { tag: "同黨接棒", note: `接替${c.prev.winner.name}`, kind: "hold" };
}

/** City marks for the map banners: Map city id → {color, flipped}. */
export function cityMarks() {
  if (!E) return null;
  return new Map(E.doc.cities.map((c) => [String(c.id), { color: partyOf(c.winner.party).color, flipped: c.flipped && !c.same_person }]));
}

/** The seats of a council as one strip plus a legend. */
function councilHtml(c) {
  const k = c.council;
  if (!k?.total) return "";
  const strip = k.seats.map((s) => `<i style="width:${((s.seats / k.total) * 100).toFixed(2)}%;background:${esc(partyOf(s.party).color)}" title="${esc(`${s.party_name} ${s.seats} 席`)}"></i>`).join("");
  // Small parties are folded into one entry so the legend stays on two lines.
  const by = new Map();
  for (const s of k.seats) by.set(s.party, (by.get(s.party) || 0) + s.seats);
  const legend = [...by].map(([p, n]) => `<span class="el-leg">${partyChip(p)} <b>${n}</b></span>`).join("");
  return `<div class="el-sub">議會 ${k.total} 席</div><div class="el-strip" role="img" aria-label="議會席次">${strip}</div><div class="el-legs">${legend}</div>`;
}

/**
 * The election block of a city / county panel: {title, html}, or null when there is no data for that id.
 * id = COUNTYCODE (cities.json id = states.json fips).
 */
export function electionSection(id) {
  const c = E?.city.get(String(id));
  if (!c) return null;
  const e = E.doc.election, r = E.doc.referendum;
  const out = outcomeOf(c);
  const top = c.candidates.slice(0, 4);
  const rest = c.candidates.slice(4);
  const max = Math.max(...c.candidates.map((x) => x.pct), 1);
  const row = (x) => `<div class="el-row${x.elected ? " win" : ""}">
      <span class="el-name">${x.elected ? `<span class="el-won" title="當選">◎</span>` : ""}${esc(x.name)}${x.elected && c.recount ? `<span class="el-star" title="聲請重新驗票，結果未定">*</span>` : ""} ${partyChip(x.party)}</span>
      <span class="el-pct">${pct1(x.pct)}</span>
      <span class="el-bar"><i style="width:${((x.pct / max) * 100).toFixed(1)}%;background:${esc(partyOf(x.party).color)}"></i></span>
      <span class="el-votes">${int(x.votes)} 票</span></div>`;
  const others = rest.length
    ? `<div class="el-rest muted">其他 ${rest.length} 位候選人合計 ${pct1(rest.reduce((a, x) => a + x.pct, 0))}</div>` : "";
  const dT = c.turnout_change;
  const agree = c.referendum?.agree_share;
  const html = `
    <div class="el-head"><span class="el-tag ${out.kind}">${esc(out.tag)}</span>${out.note ? `<span class="muted">${esc(out.note)}</span>` : ""}
      <span class="muted el-prev">${year(c.prev.date)}：${esc(c.prev.winner.name)} ${partyChip(c.prev.winner.party)} ${pct1(c.prev.winner.pct)}</span></div>
    ${c.recount ? `<div class="el-recount">* ${esc(c.recount.note)}（${esc(e.recounts_as_of.replace(/-/g, "/"))} 的消息）</div>` : ""}
    ${top.map(row).join("")}${others}
    <div class="el-meta">差距 <b>${c.margin.toFixed(c.margin < 1 ? 2 : 1)}</b> 個百分點（${int(c.margin_votes)} 票） · 投票率 <b>${pct1(c.turnout)}</b>
      <span class="muted">（${year(c.prev.date)}：${pct1(c.prev.turnout)}，${signed1(dT)}）</span></div>
    ${councilHtml(c)}
    ${Number.isFinite(agree) ? `<div class="el-sub">核電公投（第 ${esc(r.case)} 案）同意 ${share1(agree)}</div>
      <div class="el-strip el-ref" role="img" aria-label="公投同意與不同意"><i style="width:${(agree * 100).toFixed(2)}%;background:#e8912d"></i><i style="width:${((1 - agree) * 100).toFixed(2)}%;background:#4fb3a5"></i></div>
      <div class="el-legs"><span class="el-leg"><span class="el-party"><i style="background:#e8912d"></i>同意</span> <b>${int(c.referendum.agree)}</b></span>
        <span class="el-leg"><span class="el-party"><i style="background:#4fb3a5"></i>不同意</span> <b>${int(c.referendum.disagree)}</b></span></div>` : ""}
    <p class="el-foot muted">${esc(e.note)}</p>`;
  return { title: `${year(e.date)} ${c.office}選舉`, html };
}

/** One tooltip line for a map cell's township: who led there, and by how much. "" when unknown. */
export function electionTipLine(raw, cell) {
  if (!E || raw.county[cell] < 0) return "";
  const t = E.town.get(String(raw.counties[raw.county[cell]].geoid));
  if (!t) return "";
  const lead = `${esc(t.lead_name)}（${esc(partyOf(t.lead).short)}）<b>${pct1(t.lead_pct)}</b>`;
  const bits = [Number.isFinite(t.margin) ? `領先 ${t.margin.toFixed(1)} 個百分點` : "", Number.isFinite(t.turnout) ? `投票率 ${pct1(t.turnout)}` : ""].filter(Boolean).join(" · ");
  return `<span class="el-party"><i style="background:${esc(partyOf(t.lead).color)}"></i></span>${lead}${bits ? ` <span class="muted">· ${bits}</span>` : ""}`;
}
