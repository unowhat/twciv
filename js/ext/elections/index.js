// Elections extension: the 2026 local elections on the map (data/elections.json, pipeline/build/elections.py).
//
//   * a party-coloured seal on each city banner (app.state.cityMarks, drawn by render/banners.js);
//   * a top-bar tally of the mayors and magistrates by party; click it for the election advisor;
//   * the election block in the city and county panels and the tooltip line come from ui/elections.js, which this
//     extension feeds;
//   * the lenses (group 選舉) are loaded by main.js from election_lenses.json.
// Without elections.json nothing is added.
import { setElections, cityMarks, partyOf } from "../../ui/elections.js";
import { esc } from "../../format.js";
import { svgIcon } from "../../icons.js";
import { installHomeCard } from "./homecard.js";

export async function install(app) {
  const doc = await app.loadData("elections").catch(() => null);
  const E = setElections(doc);
  if (!E) return;

  app.state.cityMarks = cityMarks();
  app.invalidate?.();

  // --- top-bar tally ----------------------------------------------------------------------------------------------
  const seats = doc.nation.mayors.filter((m) => m.seats > 0);
  const tally = seats.map((m) => `<span class="el-seat" title="${esc(partyOf(m.party).name)} ${m.seats} 席"><i style="background:${esc(partyOf(m.party).color)}"></i>${m.seats}</span>`).join("");
  const year = String(doc.election.date).slice(0, 4);
  const pending = doc.cities.filter((c) => c.recount).map((c) => c.name);
  const title = `${year} 地方選舉：${seats.map((m) => `${partyOf(m.party).short} ${m.seats} 席`).join("、")}`
    + `${pending.length ? `（${pending.join("、")}已聲請重新驗票，結果未定）` : ""}。點擊開啟選舉顧問。`;
  const open = () => (app.mode === "advisor" && app.modeParams?.id === "elections" ? app.setMode(null) : app.setMode("advisor", { id: "elections" }));
  const btn = app.ui.addTopButton({ id: "btn-election", icon: "🗳", label: `${year} 選舉`, title, onClick: open });
  if (btn) {
    btn.innerHTML = `<span class="el-tally">${svgIcon("l-elec-lead", { size: 15 })}<span class="el-word">選舉</span>${tally}</span>`;
    btn.setAttribute("aria-label", title);
    const sync = () => btn.setAttribute("aria-pressed", String(app.mode === "advisor" && app.modeParams?.id === "elections"));
    app.on("mode", sync);
    sync();
  }

  installHomeCard(app, doc);

  // A panel that was opened before the data arrived (a deep link to a city) gets its election block now.
  const sel = app.state.selectedCity;
  if (sel && !app.mode) app.selectCity(sel, { fly: false });
}
