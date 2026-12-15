# 原價屋硬碟價格追蹤

每天抓一次原價屋估價頁，把「傳統內接硬碟」分類的品項拆成結構化資料。

目前完成的是第 0、1 階段：每日原始快照，以及硬碟的規則解析器。
只用 Python 標準函式庫，不需要安裝任何套件（Python 3.9 以上）。

## 用法

```bash
python3 -m scraper fetch
```

抓今天的估價頁，存成 `snapshots/YYYY/YYYY-MM-DD.html.gz`（日期用台灣時間）。

```bash
python3 -m scraper parse -o out/hdd.json
```

解析最新的快照，列出解析失敗與需要留意的品項，並把結果寫成 JSON。
也可以指定某一天的快照：`python3 -m scraper parse snapshots/2026/2026-12-15.html.gz`。

```bash
python3 -m unittest discover -s tests
```

跑測試。

## 檔案

| 路徑 | 內容 |
|---|---|
| `scraper/fetch.py` | 抓取估價頁、存取快照 |
| `scraper/extract.py` | 從頁面抽出某個分類的品項 |
| `scraper/hdd.py` | 把一行硬碟品項拆成欄位，並檢查是否合理 |
| `scraper/series.py` | 店家叫法 → 原廠系列名的對照表 |
| `snapshots/` | 每日原始快照（原始位元組，gzip 壓縮） |
| `tests/golden_hdd.json` | 人工標註的正確答案 |
| `.github/workflows/snapshot.yml` | 每天自動抓快照的排程 |

## 解析結果的欄位

| 欄位 | 說明 |
|---|---|
| `brand`、`model` | 品牌、型號（`｛｝` 裡的字串） |
| `capacity_tb` | 容量（TB） |
| `series_raw`、`series` | 店家叫法、原廠系列名（對照表查不到時為 `null`） |
| `usage` | `desktop`／`surveillance`／`nas`／`enterprise`／`laptop` |
| `form_factor` | `3.5` 或 `2.5` |
| `cache_mb`、`rpm`、`warranty_years` | 快取、轉速、保固年數 |
| `rescue_years` | Seagate 原廠資料救援年限 |
| `price`、`list_price` | 現在的售價、調價前的價格 |
| `variant` | `standard` 或 `bundle`（搭機價） |
| `flags` | `low_stock`（少量到貨）、`bundle_only`（限搭機）、`oem`（裝機版）、`hot`（熱賣） |
| `issues` | 解析時發現的問題；有 `error` 等級的代表這筆需要 AI 或人工處理 |

## 原價屋改版時

- 找不到硬碟分類，或有品項解析失敗：每日排程會顯示失敗，但當天的原始快照已經先存好了。
- 出現新的系列叫法：在 `scraper/series.py` 加一行。
- 出現新的販售狀態（例如【預購】）：在 `scraper/hdd.py` 的 `STATUS_FLAGS` 加一行。
- 改完規則後，可以對舊快照重新解析。
