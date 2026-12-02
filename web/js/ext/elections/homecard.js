// 我家那區: pick a county and a township, get a share card (a 1080×1440 PNG) with how it voted in 2026, how that
// compares with 2022, and its vote on the nuclear referendum. Data: elections.json (pipeline/build/elections.py).
// The dialog opens from a top-bar button or from a link: #home=<TOWNCODE>.
import { svgIcon } from "../../icons.js";
import { icon } from "../../ui/icon.js";
import { esc } from "../../format.js";
import { SERIF, SANS } from "../../fonts.js";
import { partyOf, pct1, signed1, share1 } from "../../ui/elections.js";
import { siteLabel } from "../../app/share.js";
import { loadCountyIcon, countyIconLabel } from "../../ui/countyIcons.js";

const W = 1080, H = 1440, PAD = 68;
const INK = "#efe4c6", DIM = "#b9ab88", GOLD = "#c9a45c", GOLD_BRIGHT = "#ecd08e", AGREE = "#e8912d", DISAGREE = "#4fb3a5";
const CITY_FIRST = ["63000", "65000", "68000", "66000", "67000", "64000"]; // the six special municipalities first

// --- drawing ----------------------------------------------------------------------------------------------------------

function rr(g, x, y, w, h, r) {
  g.beginPath();
  g.moveTo(x + r, y);
  g.arcTo(x + w, y, x + w, y + h, r);
  g.arcTo(x + w, y + h, x, y + h, r);
  g.arcTo(x, y + h, x, y, r);
  g.arcTo(x, y, x + w, y, r);
  g.closePath();
}

/** Text at a baseline. opts: size, color, font, bold, align, spacing. Returns its width. */
function text(g, s, x, y, { size = 34, color = INK, font = SANS, bold = false, align = "left", spacing = 0 } = {}) {
  g.font = `${bold ? "bold " : ""}${size}px ${font}`;
  g.fillStyle = color;
  g.textAlign = align;
  g.textBaseline = "alphabetic";
  if ("letterSpacing" in g) g.letterSpacing = `${spacing}px`;
  g.fillText(s, x, y);
  const w = g.measureText(s).width;
  if ("letterSpacing" in g) g.letterSpacing = "0px";
  return w;
}

const width = (g, s, size, bold = false, font = SANS) => {
  g.font = `${bold ? "bold " : ""}${size}px ${font}`;
  return g.measureText(s).width;
};

/** A party pill with its short name at (x, y) = top-left. Returns its width. */
function pill(g, x, y, partyId, { size = 30 } = {}) {
  const p = partyOf(partyId), label = p.short;
  const w = width(g, label, size, true) + 40, h = size + 20;
  rr(g, x, y, w, h, h / 2);
  g.fillStyle = p.color;
  g.fill();
  g.lineWidth = 2;
  g.strokeStyle = "rgba(0,0,0,.45)";
  g.stroke();
  text(g, label, x + w / 2, y + h / 2 + size * 0.36, { size, color: "#fffaf0", bold: true, align: "center" });
  return w;
}

/** Wrap CJK text into lines no wider than maxW. */
function wrap(g, s, maxW, size) {
  g.font = `${size}px ${SANS}`;
  const out = [];
  let line = "";
  for (const ch of s) {
    if (g.measureText(line + ch).width > maxW) { out.push(line); line = ch; } else line += ch;
  }
  if (line) out.push(line);
  return out;
}

function section(g, label, y) {
  text(g, label, PAD, y, { size: 30, color: GOLD, spacing: 4 });
  g.fillStyle = "rgba(201,164,92,.35)";
  g.fillRect(PAD + width(g, label, 30) + label.length * 4 + 20, y - 11, W - PAD - (PAD + width(g, label, 30) + label.length * 4 + 20), 2);
}

/** The card for one township. `t` is a towns[] record, `c` its county's cities[] record. */
export function drawCard(doc, t, c, icon = null) {
  const e = doc.election, r = doc.referendum;
  const cv = document.createElement("canvas");
  cv.width = W;
  cv.height = H;
  const g = cv.getContext("2d");
  const bg = g.createLinearGradient(0, 0, 0, H);
  bg.addColorStop(0, "#0d1b2c");
  bg.addColorStop(1, "#16273b");
  g.fillStyle = bg;
  g.fillRect(0, 0, W, H);
  // a gold frame
  g.lineWidth = 3;
  g.strokeStyle = "rgba(201,164,92,.7)";
  rr(g, 22, 22, W - 44, H - 44, 14);
  g.stroke();
  g.lineWidth = 1;
  g.strokeStyle = "rgba(201,164,92,.28)";
  rr(g, 32, 32, W - 64, H - 64, 10);
  g.stroke();

  // --- header
  text(g, `我家那區 · ${String(e.date).slice(0, 4)} 地方選舉`, PAD, 100, { size: 30, color: GOLD, spacing: 5 });
  text(g, c.name, PAD, 168, { size: 46, color: DIM });
  text(g, t.name, PAD, 288, { size: 120, color: GOLD_BRIGHT, font: SERIF, bold: true });
  if (icon) {
    // the county's icon, in a round cream seal, at the top right
    const S = 196, cx = W - PAD - S / 2, cy = 168;
    g.save();
    g.shadowColor = "rgba(0,0,0,.5)";
    g.shadowBlur = 14;
    g.beginPath();
    g.arc(cx, cy, S / 2, 0, Math.PI * 2);
    g.fillStyle = "rgba(255,244,214,.97)";
    g.fill();
    g.restore();
    g.lineWidth = 5;
    g.strokeStyle = "#a8833f";
    g.stroke();
    g.drawImage(icon, cx - S * 0.43, cy - S * 0.43, S * 0.86, S * 0.86);
    text(g, countyIconLabel(c.id), cx, cy + S / 2 + 38, { size: 26, color: DIM, align: "center" });
  }

  // --- the county election in this township
  section(g, "縣市長選舉 · 這一區誰領先", 372);
  text(g, t.lead_name, PAD, 478, { size: 92, font: SERIF, bold: true });
  const leadColor = partyOf(t.lead).color;
  text(g, pct1(t.lead_pct), W - PAD, 478, { size: 112, color: leadColor, font: SERIF, bold: true, align: "right" });
  pill(g, PAD, 504, t.lead);
  // a bar: 國民黨 | 其他 | 民進黨 (the two parties that ran in nearly every county)
  const bx = PAD, bw = W - 2 * PAD, by = 580, bh = 38;
  const k = t.kmt, d = t.dpp;
  const rest = Math.max(0, 100 - (k || 0) - (d || 0));
  rr(g, bx, by, bw, bh, bh / 2);
  g.save();
  g.clip();
  g.fillStyle = "#2a3a4c";
  g.fillRect(bx, by, bw, bh);
  let cx = bx;
  const seg = (v, color) => { const wv = (v / 100) * bw; g.fillStyle = color; g.fillRect(cx, by, wv, bh); cx += wv; };
  if (k != null) seg(k, partyOf("kmt").color);
  seg(k != null && d != null ? rest : 100 - (k ?? d ?? 0), "#8c93a2");
  if (d != null) seg(d, partyOf("dpp").color);
  g.restore();
  rr(g, bx, by, bw, bh, bh / 2);
  g.lineWidth = 2;
  g.strokeStyle = "rgba(0,0,0,.55)";
  g.stroke();
  const label = (s, x, align) => text(g, s, x, 676, { size: 32, align });
  if (k != null) label(`國民黨 ${pct1(k)}`, bx, "left");
  if (d != null) label(`民進黨 ${pct1(d)}`, bx + bw, "right");
  if (k != null && d != null && rest >= 3) label(`其他 ${pct1(rest)}`, bx + bw / 2, "center");
  if (t.lead !== "kmt" && t.lead !== "dpp") label(`${partyOf(t.lead).short} ${pct1(t.lead_pct)}`, bx + bw, "right"); // an independent or another party leads
  text(g, `領先 ${Number.isFinite(t.margin) ? t.margin.toFixed(1) : "–"} 個百分點　·　投票率 ${pct1(t.turnout)}`, PAD, 730, { size: 34, color: DIM });

  // --- against 2022
  section(g, `跟 ${String(e.prev.date).slice(0, 4)} 年比`, 806);
  const rows = [];
  rows.push({ label: "領先政黨", party: [t.prev_lead, t.lead] });
  if (t.prev_dpp != null && t.dpp != null) rows.push({ label: "民進黨得票率", num: [t.prev_dpp, t.dpp] });
  if (t.prev_kmt != null && t.kmt != null) rows.push({ label: "國民黨得票率", num: [t.prev_kmt, t.kmt] });
  if (t.prev_turnout != null) rows.push({ label: "投票率", num: [t.prev_turnout, t.turnout] });
  rows.forEach((row, n) => {
    const y = 880 + n * 60;
    text(g, row.label, PAD, y, { size: 36, color: DIM });
    if (row.party) {
      const [a, b] = row.party;
      if (!a) { text(g, "沒有 2022 年資料", W - PAD, y, { size: 34, color: DIM, align: "right" }); return; }
      const tag = a !== b ? "翻盤" : "";
      let right = W - PAD;
      if (tag) {
        const tw = width(g, tag, 28, true) + 28;
        rr(g, right - tw, y - 34, tw, 46, 23);
        g.fillStyle = "#e0b24a";
        g.fill();
        text(g, tag, right - tw / 2, y + 0, { size: 28, color: "#1a1206", bold: true, align: "center" });
        right -= tw + 16;
      }
      const wb = width(g, partyOf(b).short, 30, true) + 40;
      pill(g, right - wb, y - 40, b);
      text(g, "→", right - wb - 22, y, { size: 36, color: DIM, align: "center" });
      const wa = width(g, partyOf(a).short, 30, true) + 40;
      pill(g, right - wb - 44 - wa, y - 40, a);
    } else {
      const [a, b] = row.num;
      const dlt = b - a;
      const dtxt = `${signed1(dlt)}`;
      const dw = text(g, dtxt, W - PAD, y, { size: 40, color: GOLD_BRIGHT, bold: true, align: "right" });
      text(g, `${pct1(a)}  →  ${pct1(b)}`, W - PAD - dw - 26, y, { size: 38, align: "right" });
    }
  });

  // --- the referendum
  const yR = 880 + (rows.length - 1) * 60 + 68;
  section(g, `核電公投 · 第 ${r.case} 案同意率`, yR);
  const ref = t.ref_agree;
  text(g, ref == null ? "–" : share1(ref), PAD, yR + 92, { size: 96, color: AGREE, font: SERIF, bold: true });
  text(g, `全縣市 ${share1(c.referendum.agree_share)}`, W - PAD, yR + 56, { size: 32, align: "right", color: INK });
  text(g, `全國 ${share1(r.agree_share)}　${r.result}`, W - PAD, yR + 100, { size: 32, align: "right", color: DIM });
  const rby = yR + 124, rbh = 30;
  if (ref != null) {
    rr(g, bx, rby, bw, rbh, rbh / 2);
    g.save();
    g.clip();
    g.fillStyle = DISAGREE;
    g.fillRect(bx, rby, bw, rbh);
    g.fillStyle = AGREE;
    g.fillRect(bx, rby, ref * bw, rbh);
    g.restore();
    rr(g, bx, rby, bw, rbh, rbh / 2);
    g.lineWidth = 2;
    g.strokeStyle = "rgba(0,0,0,.55)";
    g.stroke();
    const mx = bx + r.agree_share * bw; // the national figure
    g.fillStyle = "#fffaf0";
    g.fillRect(mx - 2, rby - 8, 4, rbh + 16);
  }

  // --- footer: the source and the caveat, the recount mark when the county has one, and the address
  const note = `資料：中央選舉委員會。${e.note}`;
  wrap(g, note, W - 2 * PAD, 24).forEach((line, n) => text(g, line, PAD, H - 124 + n * 30, { size: 24, color: DIM }));
  if (c.recount) {
    const [, m, d] = c.recount.date.split("-");
    text(g, `* 縣長選舉聲請驗票，預定 ${+m}/${+d} 驗票，結果未定`, PAD, H - 52, { size: 26, color: "#ffd36a" });
  }
  text(g, siteLabel(), W - PAD, H - 52, { size: 28, color: GOLD, align: "right", spacing: 1 });
  return cv;
}

// --- the dialog ------------------------------------------------------------------------------------------------------

export function installHomeCard(app, doc) {
  const towns = new Map(doc.towns.map((t) => [String(t.id), t]));
  const cities = new Map(doc.cities.map((c) => [String(c.id), c]));
  const order = [...doc.cities].sort((a, b) => {
    const ia = CITY_FIRST.indexOf(String(a.id)), ib = CITY_FIRST.indexOf(String(b.id));
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib) || String(a.id).localeCompare(String(b.id));
  });
  const byCity = new Map();
  for (const t of doc.towns) (byCity.get(String(t.city)) || byCity.set(String(t.city), []).get(String(t.city))).push(t);

  const overlay = document.createElement("div");
  overlay.className = "hc-overlay";
  overlay.hidden = true;
  overlay.innerHTML = `
    <section class="hc-dialog panel" role="dialog" aria-modal="true" aria-labelledby="hc-title">
      <header class="hc-head"><h2 id="hc-title">我家那區</h2>
        <button type="button" class="icon-btn hc-close" aria-label="關閉（Esc）" title="關閉（Esc）">${icon("close", "✕", { size: 12 })}</button></header>
      <div class="hc-body">
        <div class="hc-controls">
          <p class="hc-lede">選你住的地方，看這一區怎麼投：誰領先、跟 2022 年比、核電公投。</p>
          <label>縣市<select class="hc-city" aria-label="縣市"></select></label>
          <label>鄉鎮市區<select class="hc-town" aria-label="鄉鎮市區"></select></label>
          <div class="hc-actions">
            <button type="button" class="btn hc-dl">下載圖片</button>
            <button type="button" class="btn hc-copy">複製連結</button>
          </div>
          <p class="hc-status muted" aria-live="polite"></p>
        </div>
        <div class="hc-preview"><canvas class="hc-canvas" role="img" aria-label="我家那區的分享圖"></canvas></div>
      </div>
    </section>`;
  document.body.appendChild(overlay);
  const citySel = overlay.querySelector(".hc-city"), townSel = overlay.querySelector(".hc-town");
  const status = overlay.querySelector(".hc-status"), canvas = overlay.querySelector(".hc-canvas");
  citySel.innerHTML = order.map((c) => `<option value="${esc(String(c.id))}">${esc(c.name)}</option>`).join("");
  let current = null, restore = null;

  function fillTowns(cityId, keep) {
    const list = byCity.get(String(cityId)) || [];
    townSel.innerHTML = list.map((t) => `<option value="${esc(String(t.id))}">${esc(t.name)}</option>`).join("");
    if (keep && list.some((t) => String(t.id) === String(keep))) townSel.value = String(keep);
  }
  let token = 0;
  async function render() {
    const t = towns.get(townSel.value);
    if (!t) return;
    current = t;
    const c = cities.get(String(t.city));
    const mine = ++token;
    const icon = await loadCountyIcon(c.id); // before drawing: the card is a canvas
    if (mine !== token) return; // another township was picked meanwhile
    const card = drawCard(doc, t, c, icon);
    canvas.width = card.width;
    canvas.height = card.height;
    canvas.getContext("2d").drawImage(card, 0, 0);
    canvas.setAttribute("aria-label", `${c.name}${t.name}的分享圖：縣市長選舉領先 ${t.lead_name}（${partyOf(t.lead).short}），核電公投同意 ${share1(t.ref_agree)}`);
    status.textContent = "";
    app.hash?.update?.();
  }
  function open(code) {
    const t = towns.get(String(code)) || towns.get("63000030") || doc.towns[0];
    restore = document.activeElement;
    citySel.value = String(t.city);
    fillTowns(t.city, t.id);
    overlay.hidden = false;
    document.body.classList.add("hc-open");
    render();
    overlay.querySelector(".hc-town").focus();
  }
  function close() {
    if (overlay.hidden) return;
    overlay.hidden = true;
    document.body.classList.remove("hc-open");
    current = null;
    app.hash?.update?.();
    if (restore && document.contains(restore)) restore.focus();
  }
  citySel.addEventListener("change", () => { fillTowns(citySel.value); render(); });
  townSel.addEventListener("change", render);
  overlay.addEventListener("click", async (ev) => {
    if (ev.target === overlay || ev.target.closest(".hc-close")) return close();
    if (ev.target.closest(".hc-dl") && current) {
      const c = cities.get(String(current.city));
      const blob = await new Promise((res) => canvas.toBlob(res, "image/png"));
      if (!blob) { status.textContent = "這個瀏覽器無法產生圖片。"; return; }
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `twciv-${c.name}${current.name}.png`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 4000);
      status.textContent = `已儲存 ${a.download}`;
    } else if (ev.target.closest(".hc-copy") && current) {
      const link = location.href;
      try {
        await navigator.clipboard.writeText(link);
        status.textContent = "已複製連結：打開就是這一區的圖。";
      } catch {
        status.textContent = `請複製這個連結：${link}`;
      }
    }
  });
  document.addEventListener("keydown", (ev) => { if (ev.key === "Escape" && !overlay.hidden) { ev.stopPropagation(); close(); } }, true);

  // The link: #home=<TOWNCODE>
  app.hash?.register?.("home", {
    get: () => (overlay.hidden || !current ? null : String(current.id)),
    set: (v) => (v && towns.has(String(v)) ? open(v) : close()),
  });

  const btn = app.ui.addTopButton({ id: "btn-home", icon: "l-home", label: "我家那區", title: "我家那區：選你住的鄉鎮市區，做一張可以分享的圖", onClick: () => open(current?.id) });
  if (btn) btn.innerHTML = `${svgIcon("l-home", { size: 15 })}<span class="lbl">我家那區</span>`;
  return { open, close };
}
