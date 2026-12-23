// 每一頁共用的篩選、排序與表格繪製。
// 每頁自己的 <script> 要定義：DATA、GROUPS（按鈕篩選，每個按鈕是 [值, 文字]，加上第三項就依它分成一塊一塊）、PICK（每組按鈕對應的欄位）、
// TEST（用範圍判斷的按鈕組，例如容量）、SORT_KEY、DEFAULT_DIR、prepare(d)、rowHtml(d, isLowest)、
// summaryName(d)，最後呼叫 start()。預設依每 TB 單價排序，摘要顯示最便宜的一筆；
// 要改就傳給 start({ sort, dir, summary, peers })，這時不需要 summaryName。
// d.ptb 是單位容量的價格：硬碟和 SSD 是每 TB，記憶體是每 GB；主機板沒有容量，就是價格。
// peers(d) 相同的品項才互相比最低價（例如 DDR4 和 DDR5 不能互換）；預設全部一起比。
// 「只看可單買」、系列、價格範圍這幾個篩選，頁面上沒有就跳過。
// 手機上篩選收在 #folded 裡，由 #fold 按鈕展開；電腦上按鈕不出現。
// 按鈕篩選可以多選：每組存一個 Set，空的代表「全部」；同一組內是「或」，不同組之間是「且」。

const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"']/g, ch => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
const money = n => n.toLocaleString("zh-TW");
// 當天資料裡出現過的值，排序後當按鈕選項；出現新的值時不用改網頁
const uniq = key => [...new Set(DATA.map(d => d[key]))].sort((a, b) => (a > b) - (a < b));
// 名稱排序：名稱相同時依容量由小到大
const byName = (a, b) => a.name.localeCompare(b.name) || a.c - b.c;

let MAX_PTB = 1;
let state;
const cheapest = (list, [lowest]) =>
  `<span>每 TB 最低：<strong>NT$ ${money(lowest.ptb)}</strong>，${esc(summaryName(lowest))}</span>`;
const PAGE = { sort: "ptb", dir: 1, summary: cheapest, peers: () => "" };
const fresh = () => ({
  q: "", series: "all", pmin: "", pmax: "", solo: false, sort: PAGE.sort, dir: PAGE.dir,
  ...Object.fromEntries(Object.keys(GROUPS).map(group => [group, new Set()])),
});

function buildChips() {
  for (const [group, options] of Object.entries(GROUPS)) {
    const chip = ([value, label]) => `<button type="button" class="chip" data-group="${group}" data-value="${esc(value)}" aria-pressed="false">${esc(label)}</button>`;
    const blocks = [...new Set(options.map(option => option[2]))].filter(Boolean);
    $("f-" + group).innerHTML = [["all", "全部"], ...options.filter(option => !option[2])].map(chip).join("")
      + blocks.map(block => `<div class="block" role="group" aria-label="${esc(block)}"><b>${esc(block)}</b>${options.filter(option => option[2] === block).map(chip).join("")}</div>`).join("");
  }
}

function buildSeries() {
  const option = (value, label) => `<option value="${esc(value)}">${esc(label)}</option>`;
  $("f-series").innerHTML = option("all", "全部") + [...new Set(DATA.map(d => d.sk))].sort((a, b) => a.localeCompare(b))
    .map(key => option(key, key.replace("|", " ").trim() + (key.endsWith("|") ? " （未標示）" : ""))).join("");
}

function matches(d) {
  for (const group in PICK) if (state[group].size && !state[group].has(PICK[group](d))) return false;
  for (const group in TEST) if (state[group].size && ![...state[group]].some(key => TEST[group][key](d))) return false;
  if (state.solo && (d.v === "bundle" || d.f.includes("bundle_only"))) return false;
  if (state.series !== "all" && d.sk !== state.series) return false;
  if (state.pmin !== "" && d.p < Number(state.pmin)) return false;
  if (state.pmax !== "" && d.p > Number(state.pmax)) return false;
  if (state.q) {
    const words = state.q.toLowerCase().split(/\s+/).filter(Boolean);
    if (!words.every(word => d.hay.includes(word))) return false;
  }
  return true;
}

const isOpen = () => $("fold").getAttribute("aria-expanded") === "true";
// 選了幾個篩選條件；價格範圍算一個
const pickedCount = () => Object.keys(GROUPS).reduce((n, group) => n + state[group].size, 0)
  + state.solo + (state.series !== "all") + (state.pmin !== "" || state.pmax !== "");

function render() {
  const key = SORT_KEY[state.sort];
  const missing = d => key !== undefined && key(d) === null; // 沒有值的，不管升冪降冪都排最後
  const order = state.sort === "name" ? byName : (a, b) => key(a) - key(b);
  const list = DATA.filter(matches).sort((a, b) => missing(a) - missing(b) || order(a, b) * state.dir || a.ptb - b.ptb || a.p - b.p);
  const lowest = new Map(); // 每一種裡單價最低的那一筆
  for (const d of list) {
    const kind = PAGE.peers(d);
    if (!lowest.has(kind) || d.ptb < lowest.get(kind).ptb) lowest.set(kind, d);
  }

  $("rows").innerHTML = list.map(d => rowHtml(d, d === lowest.get(PAGE.peers(d)))).join("");
  $("table").hidden = list.length === 0;
  $("empty").hidden = list.length !== 0;

  $("summary").innerHTML = `<span>符合 <strong>${list.length}</strong> 筆</span>` + (list.length ? PAGE.summary(list, [...lowest.values()]) : "");

  document.querySelectorAll(".chip[data-group]").forEach(chip => {
    const picked = state[chip.dataset.group];
    chip.setAttribute("aria-pressed", String(chip.dataset.value === "all" ? picked.size === 0 : picked.has(chip.dataset.value)));
  });
  document.querySelectorAll("th[data-sort]").forEach(th => {
    const active = th.dataset.sort === state.sort;
    if (active) th.setAttribute("aria-sort", state.dir === 1 ? "ascending" : "descending");
    else th.removeAttribute("aria-sort");
    th.querySelector(".arrow").textContent = active ? (state.dir === 1 ? "▲" : "▼") : "";
  });
  const picked = pickedCount();
  $("fold").textContent = isOpen() ? `收起篩選，看 ${list.length} 筆結果` : "篩選" + (picked ? `（已選 ${picked} 個）` : "");
  $("fold").classList.toggle("active", picked > 0);
  $("sort").value = state.sort + ":" + state.dir;
  $("q").value = state.q;
  if ($("solo")) $("solo").checked = state.solo;
  if ($("f-series")) $("f-series").value = state.series;
  // 正在輸入的價格欄不要覆寫，游標才不會跳掉
  for (const id of ["pmin", "pmax"]) if ($(id) && document.activeElement !== $(id)) $(id).value = state[id];
}

function start(page) {
  Object.assign(PAGE, page);
  DATA.forEach(prepare);
  MAX_PTB = Math.max(1, ...DATA.map(d => d.ptb));
  state = fresh();
  buildChips();
  if ($("f-series")) buildSeries();
  $("total").textContent = DATA.length;

  document.querySelector(".filters").addEventListener("click", event => {
    const chip = event.target.closest(".chip[data-group]");
    if (!chip) return;
    const picked = state[chip.dataset.group], value = chip.dataset.value;
    if (value === "all") picked.clear();
    else if (picked.has(value)) picked.delete(value);
    else picked.add(value);
    render();
  });
  $("fold").addEventListener("click", () => {
    $("fold").setAttribute("aria-expanded", String(!isOpen()));
    render();
    // 往下捲過才收起來時，回到篩選區開頭，下面就是結果
    const filters = document.querySelector(".filters");
    if (!isOpen() && filters.getBoundingClientRect().top < 0) filters.scrollIntoView();
  });
  $("q").addEventListener("input", event => {
    state.q = event.target.value;
    const position = event.target.selectionStart;
    render();
    event.target.setSelectionRange(position, position);
  });
  if ($("solo")) $("solo").addEventListener("change", event => { state.solo = event.target.checked; render(); });
  if ($("f-series")) $("f-series").addEventListener("change", event => { state.series = event.target.value; render(); });
  for (const id of ["pmin", "pmax"]) {
    if ($(id)) $(id).addEventListener("input", event => { state[id] = event.target.value; render(); });
  }
  $("sort").addEventListener("change", event => {
    const [sort, dir] = event.target.value.split(":");
    state.sort = sort;
    state.dir = Number(dir);
    render();
  });
  document.querySelectorAll("th[data-sort] button").forEach(button => {
    button.addEventListener("click", () => {
      const sort = button.closest("th").dataset.sort;
      if (state.sort === sort) state.dir = -state.dir;
      else { state.sort = sort; state.dir = DEFAULT_DIR[sort]; }
      render();
    });
  });
  $("reset").addEventListener("click", () => { state = fresh(); render(); });

  render();
}
