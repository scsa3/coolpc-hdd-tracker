# 原價屋硬碟價格追蹤

每天抓一次原價屋估價頁，把「傳統內接硬碟」「固態硬碟」「記憶體」「主機板」「處理器」五個分類的品項拆成結構化資料，產生比價網頁。

目前完成的是：每日原始快照、硬碟、SSD、記憶體、主機板與 CPU 的規則解析器、新產品的規格查詢（記憶體除外），以及比價網頁。
只用 Python 標準函式庫，不需要安裝任何套件（Python 3.9 以上）。

## 用法

```bash
python3 -m scraper fetch
```

抓今天的估價頁，存成 `snapshots/YYYY/YYYY-MM-DD.html.gz`（日期用台灣時間）。

```bash
python3 -m scraper parse -o out/parsed.json
```

解析最新快照裡的硬碟、SSD、記憶體、主機板和 CPU，列出解析失敗與需要留意的品項，並把結果寫成 JSON。
也可以指定某一天的快照：`python3 -m scraper parse snapshots/2026/2026-12-15.html.gz`。

```bash
python3 -m scraper catalog --limit 3
```

幫還不在規格表裡的產品上網查規格，硬碟、SSD、主機板、CPU 各最多查 3 個；不加 `--limit` 就全部查。
- 硬碟：查原廠規格（CMR／SMR、原廠系列名等），存在 `data/products.json`，以型號為鍵。
- SSD：查顆粒（TLC／QLC）、有沒有 DRAM、寫入壽命（TBW），存在 `data/ssd_products.json`，以「品牌|產品名|容量GB」為鍵。
  這份只放 AI 查到的資料，跟原價屋條目上寫的分開；網頁上也分開顯示，兩者不一致時會標出來。
- 主機板：查 M.2、PCIe、記憶體插槽、後方的孔等規格，存在 `data/mb_products.json`，以 `MbOffer.model` 為鍵。
  第一批 329 張是 Claude 在 2026 年 12 月查原廠規格頁、規格檔和說明書建好的（`"by": "claude"`），之後新上架的才由這個指令查。
  這份也只放 AI 查到的資料，網頁上用虛線框跟原價屋寫的分開。
  第一批主機板的完整規格另外存在 `data/mb_full_specs.json`（網路和音效晶片、風扇和燈光接頭、每條插槽、RAID、盒裝配件等），`null` 是原廠沒寫，`0`、`false` 和空的清單是原廠寫沒有。
  這個指令不會更新這個檔案，新上架的主機板不會有這些。
  技嘉和微星的官網擋自動查詢，這兩家新上架的主機板不查，網頁上也不顯示它們的 AI 規格，點開只寫「官網不給 AI 查」（`scraper/catalog.py` 的 `MB_CLOSED`）。第一批查到的還留在這兩個檔案裡，但是網頁沒有用到。
- CPU：查核心、時脈、快取、功耗、內顯、支援的晶片組等規格，存在 `data/cpu_products.json`，以 `CpuOffer.model` 為鍵。
  第一批 35 顆是 Claude 在 2026 年 12 月查 AMD 和 Intel 的規格頁建好的（`"by": "claude"`），之後新上架的才由這個指令查。
  `null` 是原廠沒寫，空字串和 `0` 是原廠寫沒有。第一批在原廠規格頁上的每一列，原文照抄在 `data/cpu_full_specs.json`，網頁沒有用到這個檔案。
  跑分另外存在 `data/cpu_bench.json`，每一種都要用同一個版本才能互相比。這個指令不會更新這個檔案，新上架的 CPU 會寫「沒查到」。
  表格上的是 Cinebench 2024 單核和多核，取自 [CPU-Monkey](https://www.cpu-monkey.com/en/)，它沒有的 4 顆改用 [NanoReview](https://nanoreview.net/en/)，每一顆的 `page` 是來源網址。這兩個網站都沒有寫准不准轉載；詳細規格裡另外有 [Blender 公開資料](https://opendata.blender.org/)的 Blender 4.5.0 成績中位數和測試次數。
  PassMark 和 3DMark 的條款要先取得同意才能轉載，Geekbench 擋自動查詢，所以不用這幾家。

記憶體不查，網頁上只用原價屋條目寫的規格。

需要環境變數 `OPENAI_API_KEY`，每查一筆都會花 OpenAI 的費用。

查到的容量、轉速、快取、晶片組、記憶體插槽數，還有 CPU 的核心數、執行緒數、腳位，會跟原價屋條目比對；會顯示在網頁上的欄位（CMR／SMR、顆粒、DRAM、TBW、主機板和 CPU 的規格、來源網址）
只收 `scraper/catalog.py` 的 `ACCEPTED` 裡列的值。某一筆找不到、對不上、值不合理或 API 出錯時，
印出完整紀錄並繼續查下一筆，最後回傳失敗。查到的型號都會存檔，重跑時只會再查失敗的那幾筆。
某個 SSD、主機板或 CPU 一直查不到時，可以在 `data/ssd_products.json`、`data/mb_products.json` 或 `data/cpu_products.json` 手動加一筆（`"by": "manual"`，欄位照其他筆，查不到的填 `null`），之後就不會再查它。

```bash
python3 -m scraper site -o out/site
```

產生六個網頁：硬碟頁 `index.html`（加上 `data/products.json` 的規格）、SSD 頁 `ssd.html`、記憶體頁 `ram.html`、主機板頁 `mb.html`（加上 `data/mb_products.json` 和 `data/mb_full_specs.json` 的規格）、CPU 頁 `cpu.html`（加上 `data/cpu_products.json` 的規格），和硬碟的歷史價格頁 `history.html`。每頁都是單一檔案，資料內嵌。
主機板頁和 CPU 頁以外，每一頁的「走勢」欄有小走勢圖，點了會展開大圖和每次變動。
記憶體頁用每 GB 單價比價；DDR 世代和桌上型／筆電／伺服器不能互換，所以每一種各自標出最低價。
主機板頁點任何一張主機板會展開詳細規格；勾選兩到四張可以並排比較。這一頁直接比價格，每種晶片組（同一代記憶體）各自標出最便宜的。「主機板加 CPU」這類合購組合不列，因為那個價格不是一張主機板的價格。
CPU 頁一樣可以點開詳細規格、勾選比較，每種腳位各自標出最便宜的。「CP 值」是每一千元買到幾分 Cinebench 2024 多核。詳細規格裡的「可搭主機板」要腳位一樣，晶片組也在原廠支援名單裡，只算原價屋當天有賣的；
只看腳位會錯，例如 R5 3400G 和 A520、B550 主機板都是 AM4 腳位，但是 AMD 沒有把這兩種列進支援名單（有些主機板廠自己寫有支援，網頁會提醒去查）。那裡的「看這些主機板」會連到主機板頁，只列這些晶片組（`mb.html#chipset=B850,X870`）。
主機板的舊報價也存在 `data/history/`，由 `history.daily_mb_offers` 讀取，但網頁目前沒有用到。
歷史價格頁列出有紀錄以來的每個硬碟型號，包含已經下架的，可以選期間、依漲跌幅排序。只放一般售價，不放搭機價。
每日排程會把網頁產生到 `docs/`，由 GitHub Pages 公開在 https://scsa3.github.io/coolpc-hdd-tracker/ 。
網頁的版面在 `scraper/web/`：`hdd.html`、`ssd.html`、`ram.html`、`mb.html`、`cpu.html`、`history.html` 是各頁的欄位與篩選，`style.css`、`common.js` 是每一頁共用的樣式和程式，`trend.css`、`trend.js` 是主機板頁和 CPU 頁以外共用的走勢圖，`compare.css`、`compare.js` 是主機板頁和 CPU 頁共用的詳細規格和勾選比較，`hdd.js` 是硬碟頁和歷史價格頁共用的硬碟規格顯示。

```bash
python3 -m scraper history ST16000NT001
```

列出某個硬碟型號 2025 年 1 月以來的價格變化，只列有變動的日子。型號可以只打一部分，也可以一次給多個；不給型號就列出全部型號的漲跌。

2026-12-15 開始有自己的快照，更早的報價存在 `data/history/`，有兩個來源：

- [網路檔案館](https://web.archive.org/web/*/https://www.coolpc.com.tw/evaluate.php)存下的原價屋估價頁：2025-01-07 到 2026-12-16 共 169 天，平均四天一份。
- [coolpc-crawler](https://github.com/TroyWhiteTW/coolpc-crawler)（提交 `57e4112`）：2026-04-05 起幾乎每天都有，取當天最後一份。遇到「$5990↘$5700」這種調價，它只記了調價前的 5990。

硬碟在 2026-04-05 以後以每天都有的 coolpc-crawler 為主，再用估價頁上的售價修正。估價頁之間的日子是推算的：標價沒變就當作售價也沒變；
「▼下殺到 …」寫的期限相同，就當作同一次特價。查不到特價是多少的會另外註明，目前只有 `ST24000DM001` 2026 年 11/27–12/6 那次。

更早的硬碟、全部的 SSD 和記憶體（常常有一成以上的品項這樣調價，修正不完），以及主機板，都只用估價頁。代價是變動的日期可能晚幾天，中間的短期特價也可能沒記到。

記憶體的條目換過好幾次寫法，料號也不是每次都有，所以用「品牌、系列、容量、時脈、CL、顏色、RGB」等規格認是不是同一個產品，見 `scraper/ram.py` 的 `RamOffer.model`。
主機板用品牌加型號認，只看英文、數字和加號，見 `scraper/mb.py` 的 `MbOffer.model`。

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
| `scraper/ssd.py` | 把一行 SSD 品項拆成欄位 |
| `scraper/ram.py` | 把一行記憶體品項拆成欄位 |
| `scraper/mb.py` | 把一行主機板品項拆成欄位，並認出合購組合 |
| `scraper/mb_detail.py` | 把一張主機板的完整規格整理成網頁「詳細規格」要顯示的字 |
| `scraper/cpu.py` | 把一行 CPU 品項拆成欄位，並認出套餐這類不是單顆 CPU 的 |
| `scraper/site.py`、`scraper/web/` | 產生比價網頁 |
| `scraper/series.py` | 店家叫法 → 原廠系列名的對照表 |
| `scraper/catalog.py` | 新產品上網查規格（OpenAI API 加網路搜尋） |
| `scraper/history.py` | 把匯入的舊報價和每日快照接成硬碟、SSD、記憶體、主機板的價格歷史 |
| `data/history/` | 匯入的舊報價，取自 coolpc-crawler（附授權條款）和網路檔案館 |
| `data/products.json` | 硬碟規格表，以型號為鍵 |
| `data/ssd_products.json` | SSD 規格表（只有 AI 查到的資料），以「品牌\|產品名\|容量GB」為鍵 |
| `data/mb_products.json` | 主機板規格表（只有 AI 查到的資料），以品牌加型號為鍵 |
| `data/mb_full_specs.json` | 第一批主機板的完整規格，鍵跟 `data/mb_products.json` 一樣 |
| `data/cpu_products.json` | CPU 規格表（只有 AI 查到的資料），以品牌加型號為鍵 |
| `data/cpu_full_specs.json` | 第一批 CPU 在原廠規格頁上的每一列原文，留著查對用 |
| `snapshots/` | 每日原始快照（原始位元組，gzip 壓縮；只遮掉頁尾的訪客 IP） |
| `tests/golden_hdd.json` | 人工標註的正確答案 |
| `.github/workflows/snapshot.yml` | 每天自動抓快照、查新型號規格的排程 |

## 解析結果的欄位

| 欄位 | 說明 |
|---|---|
| `brand`、`model` | 品牌、型號（`｛｝` 裡的字串；2026-08-20 以前的頁面是 `( )`） |
| `capacity_tb` | 容量（TB） |
| `series_raw`、`series` | 店家叫法、原廠系列名（對照表查不到時為 `null`） |
| `usage` | `desktop`／`surveillance`／`nas`／`enterprise`／`laptop` |
| `form_factor` | `3.5` 或 `2.5` |
| `cache_mb`、`rpm`、`warranty_years` | 快取、轉速、保固年數（條目沒寫保固時為 `null`，網頁顯示「未標示」） |
| `rescue_years` | Seagate 原廠資料救援年限 |
| `price`、`list_price` | 現在的售價、調價前的價格 |
| `variant` | `standard` 或 `bundle`（搭機價） |
| `flags` | `low_stock`（少量到貨）、`bundle_only`（限搭機）、`oem`（裝機版）、`hot`（熱賣） |
| `issues` | 解析時發現的問題；有 `error` 等級的代表這筆需要 AI 或人工處理 |

上表是硬碟的欄位；SSD 的欄位（介面、尺寸、讀寫速度、顆粒等）見 `scraper/ssd.py` 的 `SsdOffer`，記憶體的欄位（世代、條數、時脈、CL 等）見 `scraper/ram.py` 的 `RamOffer`，主機板的欄位（腳位、晶片組、尺寸、網路、供電相數等）見 `scraper/mb.py` 的 `MbOffer`，CPU 的欄位（系列、腳位、核心、時脈、盒裝或散裝等）見 `scraper/cpu.py` 的 `CpuOffer`。

## 原價屋改版時

- 有品項解析失敗：那一筆先不列在網頁上，其他商品照常更新；每日排程會顯示失敗，由 GitHub 寄信通知。
- 新產品查不到規格：照樣列在網頁上，只是沒有查到的那些規格；每日排程一樣會顯示失敗，隔天再查一次。一直查不到就在規格表手動加一筆。
- 找不到硬碟、SSD、記憶體、主機板或 CPU 分類，或某一類超過一半解析失敗：當天六頁都不更新，每日排程會顯示失敗，但原始快照還是會存進 repo。原價屋恢復正常後，下一次更新會自己恢復，走勢圖跳過壞掉的那天；如果是永久改版，要改解析規則才會恢復。
- 出現新的廣告列寫法（列在商品之間、又有金額，被當成商品而解析失敗）：在 `scraper/extract.py` 的 `_ADVERT_RE` 加上去。
- 出現新的系列叫法：在 `scraper/series.py` 加一行。
- 出現新的販售狀態（例如【預購】）：在 `scraper/hdd.py` 的 `STATUS_FLAGS` 加一行。
- SSD 出現新品牌：在 `scraper/ssd.py` 的 `BRANDS` 加一行（沒加也不會失敗，只會用條目的第一個字當品牌並提醒）。
- 記憶體出現新品牌或新系列：在 `scraper/ram.py` 的 `BRANDS`、`SERIES` 加一行（沒加也不會失敗，沒有系列名的會顯示「一般款」）。
- 主機板出現新品牌：在 `scraper/mb.py` 的 `BRANDS` 加一行（沒加也不會失敗，只會用條目的第一個字當品牌並提醒）。
- CPU 出現新的型號寫法（解析失敗，欄位是 `name`）：在 `scraper/cpu.py` 的 `_NAME_RE` 加上去；出現新腳位時，在 `_SOCKET_RE` 加上去。
- 改完規則後，可以對舊快照重新解析。

## 維護

版號規則和發版步驟寫在 [AGENTS.md](AGENTS.md)。

## 授權

Copyright (C) 2026 scsa3

程式碼採用 [GNU Affero General Public License v3.0](LICENSE)（AGPL-3.0）授權。
你可以自由使用、修改和散布；修改後的版本如果散布出去，或架成網站給別人使用，都必須以同樣的授權公開原始碼。

以下內容不在這份授權的範圍內：

- `snapshots/` 和 `tests/fixtures/` 裡的原價屋頁面快照，內容屬於原價屋。
- `data/products.json` 的規格資料，整理自各硬碟原廠的公開資料；`data/mb_products.json`、`data/mb_full_specs.json` 整理自各主機板原廠的公開資料；`data/cpu_products.json`、`data/cpu_full_specs.json` 整理自 AMD 和 Intel 的公開資料。
- `data/history/` 的舊報價，內容屬於原價屋。`coolpc-crawler-hdd.csv.gz` 取自 coolpc-crawler，採用 [MIT 授權](data/history/coolpc-crawler-LICENSE.txt)；`wayback-*.csv.gz` 取自網路檔案館存下的原價屋頁面。
