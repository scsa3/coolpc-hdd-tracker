// 硬碟頁和歷史價格頁共用：硬碟名稱、規格的顯示和篩選範圍。

const HDD_NOTE = "2026/12/14 以前不是每天都有完整的紀錄（2026/4/4 以前平均四天一筆），變動的日期可能差幾天，中間的短期特價也可能沒記到。";
const USAGE = { desktop: "桌上型", nas: "NAS", surveillance: "監控", enterprise: "企業級", laptop: "2.5吋筆記型" };
const CAPS = [["s", "4TB 以下"], ["m", "6–10TB"], ["l", "12–18TB"], ["xl", "20TB 以上"]];
const IN_CAP = { s: d => d.c <= 4, m: d => d.c >= 6 && d.c <= 10, l: d => d.c >= 12 && d.c <= 18, xl: d => d.c >= 20 };
const capText = c => (c < 1 ? c * 1000 + "GB" : c + "TB");
const capHtml = d => `<span class="cap">${d.c < 1 ? d.c * 1000 : d.c}<small>${d.c < 1 ? "GB" : "TB"}</small></span>`;
const nickHtml = d => (d.s && d.sr && d.sr.toLowerCase() !== d.s.toLowerCase() ? `<span class="nick">${esc(d.sr)}</span>` : "");
const driveName = d => [d.b, d.s || d.sr].filter(Boolean).join(" ").toLowerCase(); // 排序用
const driveWords = d => [d.b, d.m, d.s, d.sr, USAGE[d.u]].filter(Boolean).join(" ").toLowerCase(); // 搜尋用
function seriesLabel(d) {
  const series = d.s || d.sr || "";
  // 「WD」+「WD Blue」會重複品牌，顯示時去掉系列名開頭的品牌
  return series.startsWith(d.b + " ") ? series.slice(d.b.length + 1) : series;
}
