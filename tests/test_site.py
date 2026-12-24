"""產生網頁的測試。"""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

import scraper
from scraper import catalog, cpu, extract, fetch, hdd, mb, ram, site, ssd
from scraper.history import Point, changes, latest

FIXTURE = Path(__file__).parent / "fixtures" / "coolpc-2026-12-15.html.gz"


class SiteTest(unittest.TestCase):
    def test_page_embeds_every_offer_with_its_recording_type(self) -> None:
        offers = [hdd.parse_line(o.group, o.text) for o in extract.hdd_products(fetch.load_snapshot(FIXTURE))]
        html = site.hdd_page(offers, {"ST8000DM004": {"recording": "SMR"}}, changes({"2026-12-15": offers}), "2026-12-15")

        data = json.loads(re.search(r"const DATA = (\[.*?\]);\n", html, re.S).group(1))
        self.assertEqual(len(data), 81)
        by_model = {d["m"]: d for d in data}
        self.assertEqual(by_model["ST8000DM004"]["rec"], "SMR")
        self.assertIsNone(by_model["WD80EAAZ"]["rec"])  # 規格表裡沒有的型號不會當掉
        self.assertEqual(by_model["ST8000DM004"]["p"], 10890)
        self.assertIn("原價屋 2026-12-15 的傳統內接硬碟報價", html)
        self.assertNotIn("{{DATE}}", html)
        self.assertNotIn("{{VERSION}}", html)
        self.assertIn(">v" + scraper.__version__ + "<", html)
        self.assertNotIn("/*DATA*/", html)
        self.assertNotIn("/*STYLE*/", html)
        self.assertNotIn("/*COMMON*/", html)

    def test_text_from_the_shop_cannot_break_out_of_the_script(self) -> None:
        # "<!--" 加 "<script" 會讓瀏覽器把後面整頁都當成程式碼，頁面變空白；"</script" 會提早結束程式碼
        nasty = "<!--<script></script><img src=x onerror=alert(1)>"
        offer = hdd.parse_line("3.5吋 SATA3 傳統碟", "Toshiba 2TB (128M/5400轉/3年保)｛DT02ABA200｝裝機版, $4000 ◆ ★")
        html = site.hdd_page([offer], {"DT02ABA200": {"recording": nasty}}, {}, "2026-12-15")
        payload = re.search(r"const DATA = (\[.*?\]);\n", html, re.S).group(1)
        self.assertNotIn("<", payload)
        self.assertEqual(json.loads(payload)[0]["rec"], nasty)  # 內容沒有被改掉，只是換一種寫法

    def test_price_history_is_embedded_per_offer(self) -> None:
        def offer(price: int, note: str = "") -> hdd.HddOffer:
            return hdd.parse_line("3.5吋 SATA3 傳統碟", "Toshiba 2TB (128M/5400轉/3年保)｛DT02ABA200｝裝機版%s, $%d ◆ ★" % (note, price))

        standard, bundle = offer(4000), offer(3500, "【搭機價】")
        series = {
            ("DT02ABA200", "standard"): [Point("2026-04-05", 3000), Point("2026-05-01", None), Point("2026-06-01", 4000, True)],
            ("DT02ABA200", "bundle"): [Point("2026-11-01", 3500)],
        }

        def embedded(offers, series):
            html = site.hdd_page(offers, {}, series, "2026-12-15")
            return [d["h"] for d in json.loads(re.search(r"const DATA = (\[.*?\]);\n", html, re.S).group(1))]

        self.assertEqual(embedded([standard, bundle], series), [
            [["2026-04-05", 3000], ["2026-05-01", None], ["2026-06-01", 4000, 1]],
            [["2026-11-01", 3500]],  # 同型號的搭機價是另一條
        ])
        self.assertEqual(embedded([offer(9999)], series), [None])  # 跟現在售價對不上就不畫，不會畫錯
        self.assertEqual(embedded([standard], {}), [None])

    def test_history_page_keeps_delisted_drives(self) -> None:
        offers = [hdd.parse_line(o.group, o.text) for o in extract.hdd_products(fetch.load_snapshot(FIXTURE))]
        gone = next(o for o in offers if o.model == "ST8000DM004")
        days = {"2026-12-15": offers, "2026-12-16": [o for o in offers if o is not gone]}
        html = site.history_page(changes(days), latest(days), "2026-12-16")

        rows = json.loads(re.search(r"const DATA = (\[.*?\]);\n", html, re.S).group(1))
        data = {(d["m"], "standard"): d for d in rows}
        self.assertIn(("DT02ABA200", "bundle"), changes(days))
        self.assertEqual(data.keys(), {key for key in changes(days) if key[1] != "bundle"})  # 不放搭機價
        self.assertEqual(len(rows), len(data))  # 每個型號只出現一次
        self.assertEqual(data["ST8000DM004", "standard"]["h"], [["2026-12-15", 10890], ["2026-12-16", None]])
        self.assertEqual(data["ST8000DM004", "standard"]["b"], "Seagate")  # 下架了還是有品牌、容量
        self.assertEqual(data["ST8000DM004", "standard"]["c"], 8)
        self.assertEqual(data["WD80EAAZ", "standard"]["h"][-1][1], next(o.price for o in offers if o.model == "WD80EAAZ"))
        for placeholder in ("{{DATE}}", "{{VERSION}}", "/*DATA*/", "/*STYLE*/", "/*COMMON*/", "/*TREND_STYLE*/", "/*TREND*/", "/*HDD*/"):
            self.assertNotIn(placeholder, html)

    def test_every_page_links_to_the_others(self) -> None:
        pages = {"./": site.hdd_page([], {}, {}, "2026-12-15"), "ssd.html": site.ssd_page([], {}, {}, "2026-12-15"),
                 "ram.html": site.ram_page([], {}, "2026-12-15"), "mb.html": site.mb_page([], {}, {}, "2026-12-15"),
                 "cpu.html": site.cpu_page([], {}, {}, [], "2026-12-15"), "history.html": site.history_page({}, {}, "2026-12-15")}
        for own, html in pages.items():
            tabs = re.search(r'<nav class="tabs".*?</nav>', html).group(0)
            self.assertEqual(re.findall(r'href="([^"]+)"', tabs), list(pages))
            self.assertIn('href="%s" aria-current="page"' % own, tabs)
            # 手機上收起篩選的按鈕；搜尋和排序留在外面，其他篩選都收在裡面
            outside, inside = re.search(r'class="panel filters"(.*?)id="fold" aria-expanded="false".*?id="folded">(.*?)</section>', html, re.S).groups()
            self.assertTrue('id="q"' in outside and 'id="sort"' in outside)
            self.assertNotIn('id="f-', outside)
            self.assertIn('id="f-brand"', inside)

    def test_every_sortable_column_is_in_the_sort_menu_both_ways(self) -> None:
        # 點標題會切換升冪、降冪；選單裡少了哪一個，點到時選單就變空白
        for page in ("hdd", "ssd", "ram", "mb", "cpu", "history"):
            html = (site.WEB / (page + ".html")).read_text(encoding="utf-8")
            columns = re.findall(r'<th [^>]*data-sort="(\w+)"', html)
            self.assertTrue(columns, page)
            for column in columns:
                for way in ("1", "-1"):
                    self.assertIn('<option value="%s:%s">' % (column, way), html, page)

    def test_ssd_spec_is_found_when_the_shop_changes_the_spelling(self) -> None:
        offer = ssd.parse_line("M.2 PCIe 5.0 (Gen5) SSD固態硬碟", "三星 Samsung｛9100PRO 1TB｝/Gen5/讀14700/寫13300/TLC【五年保】, $6369 ◆ ★")
        self.assertEqual(offer.key, "Samsung|9100PRO|1000")
        html = site.ssd_page([offer], {"Samsung|9100 PRO|1000": {"nand": "TLC", "tbw": 600}}, {}, "2026-12-15")
        data = json.loads(re.search(r"const DATA = (\[.*?\]);\n", html, re.S).group(1))
        self.assertEqual(data[0]["ai"]["tbw"], 600)

    def test_ssd_page(self) -> None:
        page = fetch.load_snapshot(FIXTURE)
        offers = [ssd.parse_line(o.group, o.text) for o in extract.ssd_products(page)]
        key = next(o.key for o in offers if o.name == "990 PRO")
        html = site.ssd_page(offers, {key: {"nand": "TLC", "dram": True, "tbw": 600, "sources": ["https://example.com"], "by": "test"}}, changes({"2026-12-15": offers}), "2026-12-15")

        data = json.loads(re.search(r"const DATA = (\[.*?\]);\n", html, re.S).group(1))
        self.assertEqual(len(data), 146)
        with_ai = [d for d in data if d["ai"]]
        self.assertTrue(with_ai)
        self.assertEqual(with_ai[0]["ai"]["tbw"], 600)
        self.assertIsNone(next(d for d in data if d["n"] == "NV3")["ai"])  # 還沒查的就是 None
        # 990 PRO 有無散熱片價格不同，各自的走勢要接到各自的售價
        self.assertEqual({(d["hs"], d["p"], d["h"][-1][1]) for d in data if d["n"] == "990 PRO" and d["c"] == 4000},
                         {(False, 30499, 30499), (True, 23999, 23999)})
        self.assertTrue(all(d["h"] for d in data))
        self.assertIn("function start(", html)  # 共用程式有內嵌進去
        for placeholder in ("{{DATE}}", "{{VERSION}}", "/*DATA*/", "/*STYLE*/", "/*COMMON*/", "/*TREND_STYLE*/", "/*TREND*/"):
            self.assertNotIn(placeholder, html)

    def test_ram_page(self) -> None:
        offers = [ram.parse_line(o.group, o.text) for o in extract.ram_products(fetch.load_snapshot(FIXTURE))]
        html = site.ram_page(offers, changes({"2026-12-15": offers}), "2026-12-15")

        data = json.loads(re.search(r"const DATA = (\[.*?\]);\n", html, re.S).group(1))
        self.assertEqual(len(data), 182)
        self.assertTrue(all(d["h"] and d["h"][-1][1] == d["p"] for d in data))
        lancer = {(d["v"], d["p"]) for d in data if d["pn"] == "AX5U6000C3032G-DCLARBK"}
        self.assertEqual({variant for variant, _ in lancer}, {"standard", "bundle"})  # 組裝價另外一列，走勢也分開
        for placeholder in ("{{DATE}}", "{{VERSION}}", "/*DATA*/", "/*STYLE*/", "/*COMMON*/", "/*TREND_STYLE*/", "/*TREND*/"):
            self.assertNotIn(placeholder, html)

    def test_mb_page(self) -> None:
        offers = mb.single_boards(mb.parse_line(o.group, o.text) for o in extract.mb_products(fetch.load_snapshot(FIXTURE)))
        spec = {"m2": ["4.0 x4", "3.0 x4"], "rear_usb": {"a_5g": 4}, "memory_max_gb": None,  # 沒查到的是 None，手動加的可能整項沒寫
                "sources": ["https://example.com/manual.PDF", "https://example.com/spec"]}
        full = json.loads((Path(__file__).parents[1] / catalog.MB_FULL_PATH).read_text(encoding="utf-8"))
        html = site.mb_page(offers, {"ASUS|PRIMEB760MFD4CSM": spec}, full, "2026-12-15")

        data = json.loads(re.search(r"const DATA = (\[.*?\]);\n", html, re.S).group(1))
        self.assertEqual([d["p"] for d in data], [o.price for o in offers])
        board = next(d for d in data if d["m"] == "PRIME B760M-F D4-CSM")
        self.assertEqual([board[k] for k in ("b", "pf", "so", "cs", "g", "ff", "lan", "wf", "ph", "di", "w", "wr")],
                         ["ASUS", "Intel", "1700", "B760", 4, "M-ATX", [1], None, "8", 2, 4, True])
        self.assertIn("華碩", board["x"])  # 用中文品牌名也搜尋得到
        self.assertEqual([board["ai"][k] for k in ("m2", "u", "mx", "sa", "src")],
                         [["4.0 x4", "3.0 x4"], {"a_5g": 4}, None, None, "https://example.com/spec"])  # 有網頁就不連 PDF
        self.assertEqual([d["m"] for d in data if d["ai"]], ["PRIME B760M-F D4-CSM"])  # 還沒查的就是 None
        self.assertEqual({d["b"] for d in data if d["fu"]}, {"ASUS", "ASRock"})
        # 整理出來的每一項，網頁上都要有名稱，不然不會顯示
        names = set(re.findall(r'\["[^"]+", "(\w+)"', html[html.index("const LINES"):html.index("const full")]))
        self.assertEqual({name for d in data for name in d["fu"] or {}} - names, set())
        for word in ("{{DATE}}", "{{VERSION}}", "/*DATA*/", "/*STYLE*/", "/*COMMON*/", "/*COMPARE", "走勢", "Trend(", "sparkHtml"):  # 這一頁沒有走勢圖
            self.assertNotIn(word, html)

    def test_no_ai_specs_for_brands_whose_site_blocks_robots(self) -> None:
        offers = mb.single_boards(mb.parse_line(o.group, o.text) for o in extract.mb_products(fetch.load_snapshot(FIXTURE)))
        root = Path(__file__).parents[1]
        specs, full = (json.loads((root / path).read_text(encoding="utf-8")) for path in (catalog.MB_PATH, catalog.MB_FULL_PATH))
        html = site.mb_page(offers, specs, full, "2026-12-15")
        data = json.loads(re.search(r"const DATA = (\[.*?\]);\n", html, re.S).group(1))
        self.assertEqual({d["b"] for d in data if d["cl"]}, {"GIGABYTE", "MSI"})
        self.assertFalse([d["m"] for d in data if d["cl"] and (d["ai"] or d["fu"])])
        self.assertGreater(sum(d["ai"] is not None for d in data if not d["cl"]), 100)  # 華碩、華擎照舊
        self.assertIn("官網不給 AI 查", html)

    def test_cpu_page(self) -> None:
        page = fetch.load_snapshot(FIXTURE)
        offers = cpu.single_cpus(cpu.parse_line(o.group, o.text) for o in extract.cpu_products(page))
        spec = {"cores": 6, "sata": 0, "igpu": "", "tjmax_c": None, "chipsets": ["B550"], "notes": "", "sources": ["https://example.com/spec"]}
        html = site.cpu_page(offers, {"AMD|R55600X": spec}, {
            "blender": {"scores": {"AMD|R55600X": {"name": "AMD Ryzen 5 5600X 6-Core Processor", "score": 151.2, "runs": 244}}},
            "cinebench": {"scores": {"AMD|R55600X": {"page": "https://www.cpu-monkey.com/en/cpu-amd_ryzen_5_5600x", "single": 94, "multi": 639}}},
        }, [], "2026-12-15")

        data = json.loads(re.search(r"const DATA = (\[.*?\]);\n", html, re.S).group(1))
        self.assertEqual([d["p"] for d in data], [o.price for o in offers])
        found = next(d for d in data if d["m"] == "R5 5600X")
        self.assertEqual([found[k] for k in ("b", "se", "so", "co", "th", "lo", "hi")], ["AMD", "Ryzen 5000", "AM4", 6, 12, 3.7, 4.6])
        # 0 和空字串是原廠寫沒有，要留著；None 是原廠沒寫，不放
        self.assertEqual(found["ai"], {"cores": 6, "sata": 0, "igpu": "", "chipsets": ["B550"], "no": "", "src": "https://example.com/spec"})
        self.assertEqual([d["m"] for d in data if d["ai"]], ["R5 5600X"])  # 還沒查的就是 None
        self.assertEqual({d["m"]: d["bn"] for d in data if d["bn"]}, {"R5 5600X": {"s": 151.2, "n": 244, "q": "AMD Ryzen 5 5600X 6-Core Processor"}})
        self.assertEqual({d["m"]: d["cb"] for d in data if d["cb"]}, {"R5 5600X": {"s": 94, "m": 639, "q": "https://www.cpu-monkey.com/en/cpu-amd_ryzen_5_5600x"}})
        self.assertIsNone(next(d for d in data if d["m"] == "R5 9600X")["mb"])  # 沒有支援名單，不能說可以搭哪些
        for word in ("{{DATE}}", "{{VERSION}}", "/*DATA*/", "/*STYLE*/", "/*COMMON*/", "/*COMPARE", "走勢", "Trend(", "sparkHtml"):
            self.assertNotIn(word, html)

    def test_first_batch_of_cpu_scores(self) -> None:
        root = Path(__file__).parents[1]
        bench = json.loads((root / catalog.CPU_BENCH_PATH).read_text(encoding="utf-8"))
        specs = json.loads((root / catalog.CPU_PATH).read_text(encoding="utf-8"))
        blender, cinebench = bench["blender"], bench["cinebench"]
        # 換版本的話，網頁上寫的「Blender 4.5」、「Cinebench 2024」和連結也要改
        self.assertEqual((blender["version"], cinebench["version"]), ("4.5.0", "2024"))
        self.assertGreaterEqual(len(blender["scores"]), 35)
        self.assertEqual(cinebench["scores"].keys(), blender["scores"].keys())
        for key, found in cinebench["scores"].items():
            self.assertIn(key, specs)
            self.assertRegex(found["page"], r"^https://(www\.cpu-monkey\.com/en/cpu-(amd|intel)_[a-z0-9_]+|nanoreview\.net/en/cpu/(amd|intel)-[a-z0-9-]+)$")
            self.assertTrue(50 < found["single"] < 300 and found["multi"] > found["single"] * 3, key)
        for key, found in blender["scores"].items():
            self.assertIn(key, specs)
            self.assertTrue(found["name"].startswith(key.split("|")[0]), key)
            self.assertTrue(30 < found["score"] < 5000 and found["runs"] > 0, key)

    def test_matching_boards_need_a_supported_chipset_not_just_the_socket(self) -> None:
        page = fetch.load_snapshot(FIXTURE)
        boards = mb.single_boards(mb.parse_line(o.group, o.text) for o in extract.mb_products(page))
        offers = cpu.single_cpus(cpu.parse_line(o.group, o.text) for o in extract.cpu_products(page))
        specs = json.loads((Path(__file__).parent.parent / "data" / "cpu_products.json").read_text(encoding="utf-8"))
        html = site.cpu_page(offers, specs, {}, boards, "2026-12-15")
        found = {d["m"]: d["mb"] for d in json.loads(re.search(r"const DATA = (\[.*?\]);\n", html, re.S).group(1))}

        # 3400G 是 AM4 腳位，但是 AMD 沒有把 A520、B550 列進支援名單，原價屋又只賣這兩種
        self.assertEqual(found["R5 3400G"], {"n": 0, "low": None, "cs": [], "no": ["A520", "B550"]})
        am4 = [b for b in boards if b.socket == "AM4"]
        self.assertEqual((found["R5 5600X"]["n"], found["R5 5600X"]["low"]), (len(am4), min(b.price for b in am4)))
        self.assertEqual(sum(count for _, count in found["R5 9600X"]["cs"]), sum(b.socket == "AM5" for b in boards))
        self.assertEqual({name for name, _ in found["Ryzen TR 9980X"]["cs"]}, {"TRX50"})  # 不是 PRO 的不能用 WRX90
        self.assertEqual({name for name, _ in found["Ryzen TR PRO 9955WX"]["cs"]}, {"TRX50", "WRX90"})


if __name__ == "__main__":
    unittest.main()
