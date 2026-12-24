// 點開的詳細規格和勾選比較，主機板頁和 CPU 頁共用，接在 common.js 後面。
// 每頁自己的 <script> 要定義：
//   shopLines(items)  比較表最上面「原價屋寫的」那幾列：[[項目, 取值], ...]
//   specLines(items)  AI 依原廠資料整理的規格：[[分類, [[項目, 取值], ...]], ...]；取到 null 是沒查到，空字串是沒有。
//                     分類後面多放一個 true 的，不是 AI 整理的，比較表不標 AI
// 最後在 start() 後面呼叫 startCompare({ unit, blank, more, noSource })：
//   unit 是量詞（張、顆）；blank(d) 是 null 要顯示的字；more(d) 是詳細規格下面要多放的 HTML；
//   noSource(d) 是比較表的「規格來源」沒有網址時要顯示的字。
// 每筆資料要有：b 品牌、m 型號、p 價格、ai（null 是還沒有規格；ai.no 備註、ai.src 來源網址）。

const OPEN = new Set(); // 點開詳細規格的品項
const PICKED = new Set(), MOST = 4; // 勾選的品項；換篩選條件、搜尋別的型號都會留著
const COMPARE = { unit: "張", blank: () => "沒查到", more: () => "", noSource: () => "沒查到" };
const valueText = (value, d) => (value === null ? COMPARE.blank(d) : value === "" ? "沒有" : value);
const sourceHtml = ai => (ai && ai.src && /^https?:\/\//.test(ai.src) ? `<a href="${esc(ai.src)}" target="_blank" rel="noopener nofollow">來源${/\.pdf$/i.test(ai.src) ? "（PDF）" : ""}</a>` : "");

function sheetRow(d) {
  if (!OPEN.has(d)) return "";
  const line = ([label, pick]) => { const value = pick(d); return `<div><dt>${esc(label)}</dt><dd${value ? "" : ` class="none"`}>${esc(valueText(value, d))}</dd></div>`; };
  return `<tr class="sheet"><td colspan="${$("table").tHead.rows[1].cells.length}"><div class="spec">
${specLines([d]).map(([title, lines]) => `<section><h3>${title}</h3><dl>${lines.map(line).join("")}</dl></section>`).join("")}
${COMPARE.more(d)}<p><b class="aib">AI</b> 依原廠資料整理，可能有誤。${d.ai.no ? esc(d.ai.no) + "。" : ""}${sourceHtml(d.ai)}</p>
</div></td></tr>`;
}

// 名稱前面的勾選框
const pickHtml = d => `<label class="pick" title="勾選來比較，最多 ${MOST} ${COMPARE.unit}"><input type="checkbox" data-at="${DATA.indexOf(d)}" aria-label="比較 ${esc(d.b)} ${esc(d.m)}"${PICKED.has(d) ? " checked" : PICKED.size >= MOST ? " disabled" : ""}></label>`;

function drawBar() {
  const unit = COMPARE.unit;
  $("cmpbar").hidden = !PICKED.size;
  $("cmpcount").textContent = PICKED.size === 1 ? `已選 1 ${unit}，再選一${unit}就能比` : `已選 ${PICKED.size} ${unit}${PICKED.size === MOST ? "（最多）" : ""}`;
  $("cmpwho").innerHTML = [...PICKED].map(d => `<button type="button" class="chip" data-at="${DATA.indexOf(d)}" title="取消勾選 ${esc(d.b)} ${esc(d.m)}"><span>${esc(d.m)}</span>✕</button>`).join("");
  $("cmpopen").disabled = PICKED.size < 2;
  document.querySelectorAll(".pick input").forEach(box => {
    box.checked = PICKED.has(DATA[box.dataset.at]);
    box.disabled = !box.checked && PICKED.size >= MOST;
  });
}

function drawCompare() {
  const items = [...PICKED];
  const row = ([label, pick]) => {
    const values = items.map(pick), known = new Set(values.filter(value => value !== null));
    // 有一個沒查到時不能說一樣，所以「只看不一樣的」也會留著
    const kind = known.size > 1 ? "diff" : values.includes(null) ? "" : "same";
    return `<tr class="${kind}"><th scope="row">${esc(label)}</th>${values.map((value, at) => `<td${value ? "" : ` class="none"`}>${esc(valueText(value, items[at]))}</td>`).join("")}</tr>`;
  };
  $("cmptable").style.minWidth = 104 + items.length * 128 + "px";
  $("cmptable").innerHTML = `<colgroup><col style="width:${innerWidth > 760 ? 170 : 104}px"></colgroup>
<thead><tr><th></th>${items.map(d => `<th scope="col">${esc(d.b)} ${esc(d.m)}<span class="now"><span class="cur">NT$</span> ${money(d.p)}</span></th>`).join("")}</tr></thead>
${[["原價屋寫的", shopLines(items)], ...specLines(items)].map(([title, lines, plain], at) => {
    const rows = lines.map(row).join("");
    return `<tbody><tr class="sect${/class="(diff)?"/.test(rows) ? "" : " same"}"><th colspan="${items.length + 1}">${title}${at && !plain ? ` <b class="aib">AI</b>` : ""}</th></tr>${rows}</tbody>`;
  }).join("")}
<tbody><tr><th scope="row">規格來源</th>${items.map(d => `<td>${sourceHtml(d.ai) || COMPARE.noSource(d)}</td>`).join("")}</tr></tbody>`;
  $("cmptable").classList.toggle("only", $("cmponly").checked);
}

function startCompare(page) {
  Object.assign(COMPARE, page);
  $("rows").addEventListener("change", event => {
    const d = DATA[event.target.dataset.at];
    if (!PICKED.delete(d)) PICKED.add(d);
    drawBar();
  });
  $("cmpwho").addEventListener("click", event => {
    const chip = event.target.closest(".chip");
    if (chip) PICKED.delete(DATA[chip.dataset.at]);
    drawBar();
  });
  $("cmpclear").addEventListener("click", () => { PICKED.clear(); drawBar(); });
  $("cmpopen").addEventListener("click", () => { drawCompare(); $("compare").showModal(); document.querySelector(".cmpwrap").scrollTo(0, 0); });
  $("cmpclose").addEventListener("click", () => $("compare").close());
  $("compare").addEventListener("click", event => { if (event.target === $("compare")) $("compare").close(); }); // 點旁邊的空白也能關
  $("cmponly").addEventListener("change", drawCompare);
  $("rows").addEventListener("click", event => {
    const row = !event.target.closest(".pick, a") && event.target.closest(".item");
    if (!row || (String(getSelection()) && !event.target.closest(".more-btn"))) return; // 正在選字的時候不要開關
    const d = DATA[row.dataset.at];
    if (!OPEN.delete(d)) OPEN.add(d);
    render();
    document.querySelector(`.item[data-at="${row.dataset.at}"] .more-btn`).focus({ preventScroll: true }); // 整張表重畫過，把焦點放回同一個按鈕
  });
}
