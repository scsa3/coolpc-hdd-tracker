// 每一頁共用的價格走勢圖：列裡的縮圖按鈕，點了在下一列展開大圖。
// 每筆 DATA 的 h 是價格有變動的日子：[[日期, 價格, 1 代表有特價但不知道多少], ...]。
// 每個價格持續到下一筆為止，最後一筆持續到 TODAY；價格是 null 代表沒有上架。
// 頁面要先呼叫 startTrend() 再呼叫 start()，並在 rowHtml 裡放 sparkHtml(d) 和 trendRow(d)。

const TODAY = "{{DATE}}";
const OWN_SINCE = "2026-12-15"; // 這天起是自己的快照，之前是匯入的
const OPEN = new Set(); // 展開走勢圖的品項
const toNumber = day => Date.parse(day) / 864e5;
const toDay = number => new Date(number * 864e5).toISOString().slice(0, 10);
const dayText = day => (day.slice(0, 4) === TODAY.slice(0, 4) ? day.slice(5) : day).split("-").map(Number).join("/");

let RECORD_START; // 最早有紀錄的日子
let OLD_NOTE;
let START, SPAN; // 現在顯示的期間：從哪天開始、共幾天。所有圖都用同一個期間，才能互相對照
const xOf = day => ((toNumber(day) - START) / SPAN) * 100;

// 換期間：重算每個品項在這段期間裡的價格變化
function showFrom(day) {
  START = toNumber(day);
  SPAN = Math.max(1, toNumber(TODAY) - START);
  for (const d of DATA) {
    if (!d.h) continue;
    const before = d.h.filter(point => point[0] <= day).pop();
    d.view = [...(before ? [[day, ...before.slice(1)]] : []), ...d.h.filter(point => point[0] > day)];
    const listed = d.view.filter(point => point[1] !== null), prices = listed.map(point => point[1]);
    d.from = listed[0]; // 期間內整段都沒有上架時是 undefined
    d.to = listed[listed.length - 1];
    d.low = prices.length ? Math.min(...prices) : null;
    d.high = prices.length ? Math.max(...prices) : null;
    d.change = prices.length ? d.to[1] / d.from[1] - 1 : null;
  }
}

const isListed = d => d.view[d.view.length - 1][1] !== null;

function percentText(change) {
  const percent = Math.round(change * 100);
  return percent ? `<b class="${percent > 0 ? "up" : "down"}">${percent > 0 ? "+" : "−"}${Math.abs(percent)}%</b>` : "持平";
}
const changeText = d => (d.low === d.high ? "沒變" : percentText(d.change));

function yScale(d) {
  const { low, high } = d;
  const rough = Math.max(high - low, high * 0.1) / 3, unit = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].find(n => n * unit >= rough) * unit;
  let bottom = Math.max(0, Math.floor(low / step - 0.3) * step), top = Math.ceil(high / step + 0.3) * step;
  // 範圍至少涵蓋售價的 10%，小幅變動才不會看起來像暴漲暴跌
  while (top - bottom < high * 0.1) {
    if (bottom > 0 && low - bottom <= top - high) bottom -= step;
    else top += step;
  }
  const ticks = [];
  for (let value = bottom; value <= top; value += step) ticks.push(value);
  return { ticks, y: price => ((top - price) / (top - bottom)) * 100 };
}

function dateTicks() {
  const ticks = [];
  if (SPAN <= 45) {
    for (let number = START; number <= toNumber(TODAY); number += 7) ticks.push([xOf(toDay(number)), dayText(toDay(number))]);
    return ticks;
  }
  const every = [1, 2, 3, 4, 6, 12].find(n => SPAN / 30 / n <= 9) || 12, date = new Date(START * 864e5);
  for (date.setUTCDate(1); ; ) {
    date.setUTCMonth(date.getUTCMonth() + 1);
    const day = date.toISOString().slice(0, 10), month = date.getUTCMonth();
    if (day > TODAY) return ticks;
    if (month % every === 0) ticks.push([xOf(day), month ? month + 1 + "月" : date.getUTCFullYear()]);
  }
}

// 每個價格從 from 到 to（都是圖上的橫向百分比）
const spans = d => d.view.map(([day, price, sale], i) => ({
  price, sale, from: xOf(day), to: xOf(i + 1 < d.view.length ? d.view[i + 1][0] : TODAY),
}));

function lineSvg(d, y) {
  let path = "", before = null;
  for (const { price, from, to } of spans(d)) {
    if (price !== null) path += (before !== null && before !== price ? `M${from} ${y(before)}V${y(price)}` : "") + `M${from} ${y(price)}H${to}`;
    before = price;
  }
  return `<svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><path d="${path}"/></svg>`;
}

function chartHtml(d) {
  const { ticks, y } = yScale(d), last = d.view[d.view.length - 1], [fromDay, fromPrice] = d.from, price = d.to[1];
  const sales = spans(d).filter(span => span.sale).map(({ from, to }) => `<div class="sale" style="left:${from}%;width:${to - from}%"></div>`).join("");

  const range = d.low === d.high
    ? `${dayText(fromDay)} 起標價都是 NT$ ${money(price)}` + (isListed(d) ? "" : `，${dayText(last[0])} 下架`)
    : `${dayText(fromDay)} 的 NT$ ${money(fromPrice)} → ${isListed(d) ? "現在" : dayText(last[0]) + " 下架前"} NT$ ${money(price)}（${changeText(d)}），期間最低 ${money(d.low)}、最高 ${money(d.high)}`;
  // 窄螢幕隔一個顯示一個日期，留下的那一半要包含年份（年份是數字，月份是文字）
  const dates = dateTicks(), kept = Math.max(0, dates.findIndex(([, label]) => typeof label === "number")) % 2;
  const notes = [];
  if (sales) notes.push("淡色底是下殺期間，實際售價更低，但沒有記到是多少。");
  if (d.view.some(point => point[1] === null)) notes.push("線斷開的地方是沒有上架。");
  if (fromDay < OWN_SINCE) notes.push(OLD_NOTE);

  return `<figure>
<figcaption>${range}</figcaption>
<div><div class="frame"><div class="plot" data-at="${d.at}" tabindex="0" role="img" aria-label="${esc(d.m || d.n)} 的價格走勢圖，每次變動列在圖的旁邊。左右方向鍵可以逐次查看。">
  ${ticks.map(value => `<div class="y" style="top:${y(value)}%"><span>${money(value)}</span></div>`).join("")}
  ${dates.map(([x, label], i) => `<span class="x${i % 2 === kept ? "" : " odd"}" style="left:${x}%">${label}</span>`).join("")}
  ${sales}<div class="cross"></div>
  ${lineSvg(d, y)}
  ${isListed(d) ? `<span class="dot" style="left:100%;top:${y(price)}%"></span><span class="end" style="top:${y(price)}%">${money(price)}</span>` : ""}
  <span class="dot here"></span><div class="tip"><b></b><span></span></div>
</div></div>
${notes.length ? `<p class="note">${notes.join("")}</p>` : ""}</div>
<ol class="moves" aria-label="價格變動，新的在前">${movesHtml(d)}</ol>
</figure>`;
}

function movesHtml(d) {
  let last = null; // 上一個有標價的價格
  return d.view.map(([day, price, sale], i) => {
    const before = d.view[i - 1];
    let note = "";
    if (price === null) note = "沒有上架";
    else if (!before) note = d.h[0][0] < day ? "期間開始" : day === RECORD_START ? "開始記錄" : "首次上架";
    else if (last !== null && price !== last) note = price > last ? `<span class="up">↑ ${money(price - last)}</span>` : `<span class="down">↓ ${money(last - price)}</span>`;
    else if (before[1] === null) note = "重新上架";
    else if (!sale) note = "下殺結束";
    if (sale) note += " 下殺中";
    if (price !== null) last = price;
    return `<li><span>${dayText(day)}</span><b>${price === null ? "–" : money(price)}</b><span>${note}</span></li>`;
  }).reverse().join("");
}

// 縮圖按鈕。沒有歷史價格的品項不放
const sparkHtml = d => (d.h && d.from
  ? `<button type="button" class="trend" data-at="${d.at}" aria-expanded="${OPEN.has(d)}" aria-label="${esc(d.m || d.n)} 的價格走勢" title="${dayText(d.from[0])} 起的價格走勢">${lineSvg(d, yScale(d).y)}</button>` : "");

// 展開時接在品項下面的那一列
const trendRow = d => (OPEN.has(d) && d.h && d.from ? `<tr class="past"><td colspan="${$("table").tHead.rows[0].cells.length}">${chartHtml(d)}</td></tr>` : "");

function showDay(plot, day) {
  document.querySelectorAll(".plot.on").forEach(other => other.classList.remove("on"));
  const d = DATA[plot.dataset.at], [, price, sale] = d.view.filter(point => point[0] <= day).pop() || [day, null];
  const x = xOf(day), tip = plot.querySelector(".tip"), here = plot.querySelector(".here");
  plot.querySelector(".cross").style.left = x + "%";
  here.style.left = x + "%";
  here.style.top = price === null ? "" : yScale(d).y(price) + "%";
  here.hidden = price === null;
  tip.style.left = x + "%";
  tip.style.transform = `translateX(${-x}%)`; // 靠近左右邊緣時不會超出圖外
  tip.querySelector("b").textContent = price === null ? "沒有上架" : "NT$ " + money(price);
  tip.querySelector("span").textContent = dayText(day) + (sale ? "，下殺中，實際更低" : "");
  plot.dataset.day = day;
  plot.classList.add("on");
}

function pointAt(event) {
  const plot = event.target.closest(".plot");
  if (!plot) return;
  const box = plot.getBoundingClientRect(), share = Math.min(1, Math.max(0, (event.clientX - box.left) / box.width));
  showDay(plot, toDay(START + Math.round(share * SPAN)));
}

// oldNote：看到自己開始存快照以前的價格時，圖下方要加的說明
function startTrend(oldNote) {
  OLD_NOTE = oldNote;
  DATA.forEach((d, at) => { d.at = at; });
  RECORD_START = DATA.filter(d => d.h).map(d => d.h[0][0]).sort()[0] || TODAY;
  showFrom(RECORD_START);

  const rows = $("rows");
  rows.addEventListener("click", event => {
    const button = event.target.closest(".trend");
    if (!button) return;
    const d = DATA[button.dataset.at];
    if (!OPEN.delete(d)) OPEN.add(d);
    render();
    document.querySelector(`.trend[data-at="${d.at}"]`).focus(); // 整張表重畫過，把焦點放回同一個按鈕
  });
  rows.addEventListener("pointermove", pointAt);
  rows.addEventListener("pointerdown", pointAt);
  rows.addEventListener("pointerout", event => {
    const plot = event.target.closest(".plot");
    if (plot && event.pointerType === "mouse" && !plot.contains(event.relatedTarget)) plot.classList.remove("on");
  });
  rows.addEventListener("focusin", event => { if (event.target.matches(".plot:focus-visible")) showDay(event.target, TODAY); });
  rows.addEventListener("focusout", event => { if (event.target.matches(".plot")) event.target.classList.remove("on"); });
  rows.addEventListener("keydown", event => {
    if (!event.target.matches(".plot")) return;
    const days = [...new Set([...DATA[event.target.dataset.at].view.map(point => point[0]), TODAY])], now = event.target.dataset.day || TODAY;
    const day = { ArrowLeft: days.filter(d => d < now).pop(), ArrowRight: days.find(d => d > now), Home: days[0], End: TODAY }[event.key];
    if (!day) return;
    event.preventDefault();
    showDay(event.target, day);
  });
}
