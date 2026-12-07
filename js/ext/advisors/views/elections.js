// Elections advisor: the 2026 local elections (elections.json, pipeline/build/elections.py) and the referendum
// held the same day. Every number comes from the file; the party colours are its `parties` table.
import { esc, fin } from "../core/util.js";
import { int } from "../core/fmt.js";
import { barList, shareBar, stackedBars } from "../core/charts.js";
import { createTable } from "../core/table.js";
import { section, tiles, mapPicker, sourcesHtml } from "../core/view.js";
import { countyIconHtml } from "../../../ui/countyIcons.js";
import { setElections, partyOf, partyChip, outcomeOf, pct1, share1, signed1 } from "../../../ui/elections.js";

const AGREE = "#e8912d", DISAGREE = "#4fb3a5";

export function mount(ctx) {
  const { app, data, el, link } = ctx;
  const doc = app.data.elections;
  if (!doc || !setElections(doc)) {
    el.innerHTML = `<p class="adv-empty pad">尚未建置 elections.json，這裡沒有可顯示的內容。</p>`;
    return {};
  }
  const { election: e, nation: n, referendum: r } = doc;
  const year = String(e.date).slice(0, 4), prevYear = String(e.prev.date).slice(0, 4);
  const short = (p) => partyOf(p).short, color = (p) => partyOf(p).color;
  const hasLens = (id) => !!app.lensById?.has(id);

  // Map handle of a county: its index in world.json states.
  const states = app.w.raw.states || [];
  const stateIdx = new Map(states.map((s, i) => [String(s.fips), i]));
  const cityName = new Map(doc.cities.map((c) => [String(c.id), c.name]));
  let townCells = null; // TOWNCODE → the hexes of that township (built on first use)
  const cellsOf = (geoid) => {
    if (!townCells) {
      townCells = new Map();
      const { county, counties } = app.w.raw;
      for (let i = 0; i < county.length; i++) {
        if (county[i] < 0) continue;
        const g = String(counties[county[i]].geoid);
        (townCells.get(g) || townCells.set(g, new Set()).get(g)).add(i);
      }
    }
    return townCells.get(String(geoid)) || null;
  };
  const hoverCity = (c) => link.hover(c && stateIdx.has(String(c.id)) ? { states: new Set([stateIdx.get(String(c.id))]), dimOthers: true, label: c.name } : null);
  const openCity = (c) => app.selectCity(String(c.id), { fly: true });
  const hoverCities = (list, label) => link.hover(list.length ? { states: new Set(list.map((c) => stateIdx.get(String(c.id))).filter((i) => i != null)), dimOthers: true, label } : null);

  // --- headline -------------------------------------------------------------------------------------------------
  const big = n.mayors.filter((m) => m.seats > 0 || m.prev_seats > 0);
  const delta = (m) => (m.seats === m.prev_seats ? `與 ${prevYear} 年相同` : `${prevYear} 年 ${m.prev_seats} 席，${signed1(m.seats - m.prev_seats).replace(".0", "")}`);
  el.insertAdjacentHTML("beforeend", tiles([
    ...big.slice(0, 2).map((m) => ({ label: `${short(m.party)}縣市長`, value: `${m.seats} 席`, sub: delta(m), color: color(m.party) })),
    { label: "投票率", value: pct1(n.turnout), sub: `${prevYear} 年 ${pct1(n.prev_turnout)}，${signed1(n.turnout - n.prev_turnout)}` },
  ]) + `<p class="adv-callout">${esc(e.name)}，${esc(e.date.replace(/-/g, "/"))} 投票。${esc(e.note)}</p>`);

  // --- map colour ------------------------------------------------------------------------------------------------
  const mapRow = document.createElement("div");
  mapRow.className = "adv-sec adv-mapsec";
  el.appendChild(mapRow);
  const OPTIONS = [
    ["elec_lead", "領先政黨"], ["elec_margin", "綠藍差距"], ["elec_flip", "變化"], ["elec_turnout", "投票率"], ["ref_nuclear", "核電公投"],
  ].filter(([id]) => hasLens(id)).map(([id, label]) => ({ value: id, label, lens: () => id }));
  const picker = mapPicker(ctx, mapRow, {
    value: OPTIONS[0]?.value || "terrain", label: "地圖",
    options: [...OPTIONS, { value: "terrain", label: "地形", lens: () => null }],
  });

  const canHover = typeof matchMedia === "function" ? matchMedia("(hover: hover)").matches : true;
  // --- seats ------------------------------------------------------------------------------------------------------
  const sBody = section(el, {
    title: `${doc.cities.length} 席縣市長`, kicker: "誰執政",
    note: `上：${year} 年當選人的政黨；下：${prevYear} 年。${canHover ? "將游標移到色塊上，地圖會標出那些縣市。" : "點擊色塊可切換選舉地圖。"}${esc(e.party_note)}`,
  });
  const seatParts = (key) => n.mayors.filter((m) => m[key] > 0).map((m) => ({ key: m.party, label: short(m.party), value: m[key], color: color(m.party), text: `${m[key]} 席` }));
  const citiesOf = (party, prev) => doc.cities.filter((c) => (prev ? c.prev.winner.party : c.winner.party) === party);
  shareBar(sBody, { parts: seatParts("seats"), onHover: (p) => hoverCities(p ? citiesOf(p.key, false) : [], p ? `${p.label} ${p.value} 席` : ""), onClick: () => picker.set("elec_lead") });
  shareBar(sBody, { parts: seatParts("prev_seats"), legend: false, onHover: (p) => hoverCities(p ? citiesOf(p.key, true) : [], p ? `${prevYear} 年 ${p.label} ${p.value} 席` : "") });
  const votes = n.mayors.filter((m) => m.pct >= 0.5);
  sBody.insertAdjacentHTML("beforeend", `<p class="adv-note">全國縣市長得票率：${votes.map((m) => `${esc(short(m.party))} ${pct1(m.pct)}`).join("、")}。得票最多的政黨不一定拿下最多席次：一席看的是各縣市自己的勝負。</p>`);

  // --- flips ------------------------------------------------------------------------------------------------------
  const flips = doc.cities.filter((c) => c.flipped);
  const fBody = section(el, {
    title: `${flips.filter((c) => !c.same_person).length} 個縣市政黨輪替`, kicker: `與 ${prevYear} 年相比`,
    note: `當選人的登記政黨與 ${prevYear} 年當選人不同的縣市。同一人換了黨籍連任的另外標示，不算輪替。點擊可開啟該縣市。`,
  });
  barList(fBody, {
    ariaLabel: "政黨輪替的縣市",
    rows: flips.sort((a, b) => Number(a.same_person) - Number(b.same_person) || a.margin - b.margin).map((c) => ({
      key: c.id, icon: countyIconHtml(c.id, 20), label: c.name, sub: c.same_person ? `${c.winner.name}連任，${short(c.prev.winner.party)} → ${short(c.winner.party)}` : `${short(c.prev.winner.party)} → ${short(c.winner.party)}　${c.winner.name}`,
      value: c.margin, text: `贏 ${c.margin.toFixed(c.margin < 1 ? 2 : 1)} 點`, color: color(c.winner.party), city: c,
    })),
    onHover: (row) => hoverCity(row?.city), onClick: (row) => openCity(row.city),
  });
  if (hasLens("elec_flip")) fBody.insertAdjacentHTML("beforeend", `<button type="button" class="adv-mini" data-pick="elec_flip">在地圖上看各鄉鎮的變化</button>`);

  // --- closest races ----------------------------------------------------------------------------------------------
  const pending = doc.cities.filter((c) => c.recount);
  const cBody = section(el, { title: "最接近的選戰", note: "當選人領先第二名的幅度（得票率的百分點）最小的縣市，括號內是相差的票數。"
    + (pending.length ? `<br><b>*</b> ${pending.map((c) => esc(c.name)).join("、")}已聲請重新驗票，驗票前結果未定（${esc(e.recounts_as_of.replace(/-/g, "/"))} 的消息）。` : "") });
  barList(cBody, {
    rank: true, ariaLabel: "差距最小的縣市",
    rows: [...doc.cities].sort((a, b) => a.margin - b.margin).slice(0, 6).map((c) => ({
      key: c.id, icon: countyIconHtml(c.id, 20), label: c.name + (c.recount ? "*" : ""), sub: `${c.winner.name} 對 ${c.runner_up?.name || ""}（${int(c.margin_votes)} 票）`,
      value: c.margin, text: `${c.margin.toFixed(2)} 點`, color: color(c.winner.party), city: c,
    })),
    onHover: (row) => hoverCity(row?.city), onClick: (row) => openCity(row.city),
  });

  // --- every county -----------------------------------------------------------------------------------------------
  const tBody = section(el, { title: "各縣市的結果", note: canHover ? "點欄位名稱可排序；將游標移到列上會在地圖上標出該縣市，點擊則開啟它。" : "點欄位名稱可排序；點擊列可開啟該縣市。" });
  createTable(tBody, {
    caption: "各縣市的縣市長選舉結果", rows: doc.cities.map((c) => ({ ...c, key: String(c.id) })), sort: { key: "margin", dir: "asc" }, maxHeight: 420,
    search: "搜尋縣市、當選人", searchText: (c) => `${c.name} ${c.winner.name} ${partyOf(c.winner.party).name}`,
    columns: [
      { key: "name", label: "縣市", align: "l", width: "92px", value: (c) => c.name, html: (c) => `${countyIconHtml(c.id, 20)} ${esc(c.name)}`, text: (c) => c.name },
      { key: "winner", label: "當選人", align: "l", width: "minmax(0,1fr)", value: (c) => c.winner.party + c.winner.name,
        html: (c) => `${partyChip(c.winner.party)} ${esc(c.winner.name)}${c.flipped && !c.same_person ? ` <span class="adv-flip" title="政黨輪替">輪替</span>` : ""}`, text: (c) => `${c.winner.name}（${short(c.winner.party)}）` },
      { key: "pct", label: "得票率", width: "58px", value: (c) => c.winner.pct, text: (c) => pct1(c.winner.pct) },
      { key: "margin", label: "差距", width: "50px", value: (c) => c.margin, text: (c) => c.margin.toFixed(1), title: "領先第二名的百分點" },
      { key: "turnout", label: "投票率", width: "58px", value: (c) => c.turnout, text: (c) => pct1(c.turnout) },
    ],
    onHover: (c) => hoverCity(c), onClick: (c) => openCity(c),
  });

  // --- councils ---------------------------------------------------------------------------------------------------
  const kBody = section(el, {
    title: `議會：${int(n.council_total)} 席`, kicker: "縣市議員",
    note: "各縣市議會的政黨席次（當選人的登記政黨），每一列換算成百分比。無黨籍議員在許多縣市是最大的一群。",
  });
  shareBar(kBody, { parts: n.council.map((m) => ({ key: m.party, label: short(m.party), value: m.seats, color: color(m.party), text: `${m.seats} 席` })) });
  const keys = doc.parties.filter((p) => n.council.some((m) => m.party === p.id)).map((p) => ({ key: p.id, label: p.short, color: p.color }));
  stackedBars(kBody, {
    normalize: true, keys, fmt: (v) => `${v} 席`, ariaLabel: "各縣市議會席次",
    rows: doc.cities.map((c) => {
      const parts = {};
      for (const s of c.council.seats) parts[s.party] = (parts[s.party] || 0) + s.seats;
      return { key: c.id, label: c.name, parts, total: c.council.total, text: `${c.council.total} 席`, city: c };
    }),
    onHover: (x) => hoverCity(x?.row.city), onClick: (x) => openCity(x.row.city),
  });

  // --- referendum -------------------------------------------------------------------------------------------------
  const rBody = section(el, {
    title: `核電公投：${r.result}`, kicker: `全國性公民投票第 ${r.case} 案`,
    note: `「${esc(r.question)}」${esc(r.rule)}`,
  });
  rBody.insertAdjacentHTML("beforeend", tiles([
    { label: "同意", value: share1(r.agree_share), sub: `${int(r.agree)} 票`, color: AGREE },
    { label: "不同意", value: share1(1 - r.agree_share), sub: `${int(r.disagree)} 票`, color: DISAGREE },
    { label: "同意票占投票權人", value: pct1(r.agree_of_electors), sub: `門檻 25%，投票率 ${pct1(r.turnout)}` },
  ]));
  shareBar(rBody, { legend: false, parts: [{ key: "agree", label: "同意", value: r.agree, color: AGREE, text: `${int(r.agree)} 票` }, { key: "disagree", label: "不同意", value: r.disagree, color: DISAGREE, text: `${int(r.disagree)} 票` }], onClick: () => picker.set("ref_nuclear") });
  rBody.insertAdjacentHTML("beforeend", `<p class="adv-note">${r.counties_agree} 個縣市、${r.towns_agree} 個鄉鎮市區的同意票過半。下面是各縣市的同意率，由高到低。</p>`);
  barList(rBody, {
    compact: true, max: 1, ariaLabel: "各縣市的公投同意率",
    rows: [...doc.cities].sort((a, b) => b.referendum.agree_share - a.referendum.agree_share).map((c) => ({
      key: c.id, icon: countyIconHtml(c.id, 18), label: c.name, sub: short(c.winner.party), value: c.referendum.agree_share, text: share1(c.referendum.agree_share),
      color: c.referendum.agree_share > 0.5 ? AGREE : DISAGREE, city: c,
    })),
    onHover: (row) => hoverCity(row?.city), onClick: (row) => openCity(row.city),
  });
  if (hasLens("ref_nuclear")) rBody.insertAdjacentHTML("beforeend", `<button type="button" class="adv-mini" data-pick="ref_nuclear">在地圖上看各鄉鎮的同意率</button>`);

  // --- townships --------------------------------------------------------------------------------------------------
  const wBody = section(el, {
    title: `${doc.towns.length} 個鄉鎮市區`, kicker: "各地怎麼投",
    note: "縣市長選舉在各鄉鎮市區的領先者：這是當地誰得票最多，不是誰當選。將游標移到列上會在地圖上標出該鄉鎮市區。",
  });
  const led = Object.entries(n.towns_led).map(([p, k]) => `${esc(short(p))} ${k} 個`).join("、");
  wBody.insertAdjacentHTML("beforeend", `<p class="adv-note">領先的鄉鎮市區數：${led}。</p>`);
  createTable(wBody, {
    caption: "各鄉鎮市區的縣市長選舉結果", rows: doc.towns.map((t) => ({ ...t, key: String(t.id) })), sort: { key: "margin", dir: "asc" }, maxHeight: 360,
    search: "搜尋鄉鎮市區、縣市", searchText: (t) => `${cityName.get(String(t.city)) || ""}${t.name} ${t.lead_name}`,
    columns: [
      { key: "name", label: "鄉鎮市區", align: "l", width: "minmax(0,1.3fr)", value: (t) => `${cityName.get(String(t.city))}${t.name}`,
        html: (t) => `${esc(t.name)} <span class="sub">${esc(cityName.get(String(t.city)) || "")}</span>`, text: (t) => `${cityName.get(String(t.city)) || ""}${t.name}` },
      { key: "lead", label: "領先", align: "l", width: "minmax(0,1.2fr)", value: (t) => t.lead + t.lead_name, html: (t) => `${partyChip(t.lead)} ${esc(t.lead_name)}`, text: (t) => `${t.lead_name}（${short(t.lead)}）` },
      { key: "margin", label: "差距", width: "50px", value: (t) => t.margin, text: (t) => (fin(t.margin) ? t.margin.toFixed(1) : "–"), title: "領先第二名的百分點" },
      { key: "turnout", label: "投票率", width: "58px", value: (t) => t.turnout, text: (t) => pct1(t.turnout) },
      { key: "ref", label: "核電同意", width: "64px", value: (t) => t.ref_agree, text: (t) => share1(t.ref_agree), hideBelow: 420 },
    ],
    onHover: (t) => {
      const cells = t ? cellsOf(t.id) : null;
      link.hover(cells?.size ? { cells, dimOthers: true, label: `${cityName.get(String(t.city)) || ""}${t.name}` } : null);
    },
    onClick: (t) => { const c = doc.cities.find((x) => String(x.id) === String(t.city)); if (c) openCity(c); },
  });

  el.addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-pick]");
    if (b) picker.set(b.dataset.pick);
  });

  el.insertAdjacentHTML("beforeend", sourcesHtml(data, [e.source, e.prev.source, r.source], [
    esc(e.note), esc(e.party_note),
    "地圖上的顏色是各地的領先者或比率，不是面積與人口：山區的大片顏色只代表很少的選票。",
    `與 ${prevYear} 年的比較以候選人登記的政黨為準；嘉義市 ${prevYear} 年的選舉延至 12 月 18 日舉行。`,
  ]));
  return {};
}
