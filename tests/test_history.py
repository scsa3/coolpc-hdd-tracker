"""價格歷史的測試。"""
from __future__ import annotations

import csv
import gzip
import shutil
import tempfile
import unittest
from pathlib import Path

from scraper import hdd, history, ssd
from scraper.history import Point

ROOT = Path(__file__).parent.parent
IMPORTED = ROOT / history.IMPORTED
FIXTURE = Path(__file__).parent / "fixtures" / "coolpc-2026-12-15.html.gz"
STANDARD = ("WD40EZZX", "standard")
BUNDLE = ("WD40EZZX", "bundle")


def offer(price: str, status: str = "") -> hdd.HddOffer:
    text = "WD 4TB【藍標】(128M/5400轉/3年保)｛WD40EZZX｝%s, %s" % (status, price)
    return hdd.parse_line("3.5吋 SATA3 傳統碟", text)


class ChangesTest(unittest.TestCase):
    def test_only_changes_are_kept(self) -> None:
        series = history.changes({
            "2026-04-03": [offer("$6990")],
            "2026-04-01": [offer("$6890")],
            "2026-04-02": [offer("$6890")],
            "2026-04-05": [],
            "2026-04-06": [offer("$6990")],
        })
        self.assertEqual(series, {STANDARD: [
            Point("2026-04-01", 6890), Point("2026-04-03", 6990), Point("2026-04-05", None), Point("2026-04-06", 6990),
        ]})

    def test_current_price_is_used_when_the_page_shows_both(self) -> None:
        series = history.changes({"2026-04-01": [offer("$6990↘$5990", "▼下殺到 4/2 23:59")]})
        self.assertEqual(series[STANDARD], [Point("2026-04-01", 5990)])

    def test_single_price_of_a_sale_on_the_page_is_the_sale_price(self) -> None:
        # 2025-05-07 的頁面：HDWG51GAZSTA 從 13490 降到 11788，條目上只有 11788
        series = history.changes({
            "2025-04-30": [offer("$13490")],
            "2025-05-07": [offer("$11788", "▼下殺到 5/21 10:00")],
        })
        self.assertEqual(series[STANDARD], [Point("2025-04-30", 13490), Point("2025-05-07", 11788)])

    def test_sale_recorded_without_its_price_is_marked(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "old.csv.gz"
            with gzip.open(path, "wt", encoding="utf-8", newline="") as file:
                rows = csv.writer(file)
                rows.writerow(["scraped_at", "subcategory", "name", "price", "remark"])
                for day, sale in (("2026-04-06", ""), ("2026-04-07", "▼下殺到 4/7 23:59"), ("2026-04-08", "")):
                    rows.writerow([day + " 09:00:00", "3.5吋 SATA3 傳統碟", "WD 4TB【藍標】(128M/5400轉/3年保) (WD40EZZX)" + sale, "6990", ""])
            series = history.changes(history.imported_offers(path))
        self.assertEqual(series[STANDARD], [Point("2026-04-06", 6990), Point("2026-04-07", 6990, True), Point("2026-04-08", 6990)])

    def test_bundle_only_row_next_to_a_normal_one_is_the_bundle_price(self) -> None:
        series = history.changes({
            "2026-04-01": [offer("$4990", "【限搭機】")],  # 只有一個價格：就是這個型號的價格
            "2026-04-02": [offer("$5490"), offer("$4990", "【限搭機】")],
        })
        self.assertEqual(series[STANDARD], [Point("2026-04-01", 4990), Point("2026-04-02", 5490)])
        self.assertEqual(series[BUNDLE], [Point("2026-04-02", 4990)])

    def test_unparsable_rows_are_ignored(self) -> None:
        advert = hdd.parse_line("3.5吋 SATA3 NAS碟", "購買指定硬碟，登錄即可獲得電子即享券。, $1")
        self.assertEqual(history.changes({"2026-04-01": [advert]}), {})


    def test_missing_warranty_still_counts_as_a_price(self) -> None:
        # 2025 年的 WD Ultrastar 都沒寫保固；少了其他欄位的還是不算
        group = "3.5吋 SATA3 企業碟"
        drive = hdd.parse_line(group, "WD 20TB【Ultrastar DC HC560】512MB/7200轉(WUH722020BLE6L4), $17190 ◆ ★")
        gift = hdd.parse_line(group, "【加購價】買Toshiba 20TB【企業級】加購 華芸 AS5402T NAS主機 原價10800 !, $5999 ◆ ★ 熱賣")
        self.assertEqual(history.changes({"2025-10-07": [drive, gift]}), {("WUH722020BLE6L4", "standard"): [Point("2025-10-07", 17190)]})


class SalePricesTest(unittest.TestCase):
    """coolpc-crawler 只記到調價前的價格，用原始估價頁上的售價修正。"""

    def prices(self, days, pages):
        fixed = history._with_sale_prices({day: [o] for day, o in days.items()}, {day: [o] for day, o in pages.items()})
        return [offers[0].price for _, offers in sorted(fixed.items())]

    def test_markdown_lasts_until_the_listed_price_changes(self) -> None:
        days = {"2026-11-22": offer("$5990"), "2026-11-23": offer("$5990"), "2026-11-24": offer("$5990"),
                "2026-11-25": offer("$5490"), "2026-11-26": offer("$5990")}
        self.assertEqual(self.prices(days, {"2026-11-23": offer("$5990↘$5700")}), [5990, 5700, 5700, 5490, 5990])

    def test_markdown_ends_at_the_next_page_without_it(self) -> None:
        days = {"2026-11-23": offer("$5990"), "2026-11-24": offer("$5990"), "2026-11-25": offer("$5990")}
        pages = {"2026-11-23": offer("$5990↘$5700"), "2026-11-25": offer("$5990")}
        self.assertEqual(self.prices(days, pages), [5700, 5700, 5990])

    def test_dated_sale_is_filled_in_both_directions(self) -> None:
        sale, other = "▼下殺到 11/12 23:59", "▼下殺到 12/14 23:59"
        days = {"2026-11-05": offer("$5990"), "2026-11-06": offer("$5990", sale), "2026-11-11": offer("$5990", sale),
                "2026-11-12": offer("$5990", sale), "2026-11-13": offer("$5990"), "2026-12-07": offer("$5990", other)}
        pages = {"2026-11-11": offer("$5990↘$4990", sale)}
        self.assertEqual(self.prices(days, pages), [5990, 4990, 4990, 4990, 5990, 5990])  # 期限不同是另一次特價

    def test_real_history(self) -> None:
        with tempfile.TemporaryDirectory() as empty:
            series = history.changes(history.daily_offers(Path(empty), IMPORTED, ROOT / history.ARCHIVED_HDD))
        self.assertEqual(series["HDWT720UZSVA", "standard"][-1], Point("2026-11-23", 5700))  # 12/16 沒有假的起伏
        self.assertEqual(series["ST20000DM001", "standard"][2:4], [Point("2026-11-06", 16050), Point("2026-11-13", 23390)])
        unknown = {key[0] for key, points in series.items() if any(p.sale_unknown for p in points)}
        self.assertEqual(unknown, {"ST24000DM001"})  # 11/27–12/6 沒有估價頁，查不到


class ImportedDataTest(unittest.TestCase):
    """data/history/ 裡真正的匯入資料。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.days = history.imported_offers(IMPORTED)

    def test_every_row_parses_except_the_advert(self) -> None:
        self.assertEqual((len(self.days), min(self.days), max(self.days)), (250, "2026-04-05", "2026-12-16"))
        self.assertEqual(sum(map(len, self.days.values())), 21010)
        failed = {o.raw_text for offers in self.days.values() for o in offers if not o.ok}
        self.assertEqual([text[:4] + text[-4:] for text in failed], ["購買指定, $1"])

    def test_known_prices(self) -> None:
        points = history.changes(self.days)["ST16000NT001", "standard"]
        self.assertEqual(points[0], Point("2026-04-05", 15890))
        self.assertEqual(points[-1].price, 24390)

    def test_every_archived_row_parses_except_adverts(self) -> None:
        days = history._archived_offers(ROOT / history.ARCHIVED_HDD, hdd.parse_line)
        self.assertEqual((len(days), min(days), max(days)), (169, "2025-01-07", "2026-12-16"))
        self.assertEqual(sum(map(len, days.values())), 13368)
        offers = [o for found in days.values() for o in found]
        failed = {o.raw_text for o in offers if not o.ok}
        self.assertEqual({text for text in failed if not any(word in text for word in ("登錄", "加購", "送"))}, set())
        self.assertEqual({o.brand for o in offers if o.ok}, hdd.KNOWN_BRANDS)

    def test_own_snapshot_wins_on_the_same_day(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            imported = Path(folder) / "old.csv.gz"
            with gzip.open(imported, "wt", encoding="utf-8", newline="") as file:
                rows = csv.writer(file)
                rows.writerow(["scraped_at", "subcategory", "name", "price", "remark"])
                for day in ("2026-12-14", "2026-12-15"):
                    rows.writerow([day + " 09:00:00", "3.5吋 SATA3 傳統碟", "WD 4TB【藍標】(128M/5400轉/3年保) (WD40EZZX)", "1000", "限組裝"])
            archived = Path(folder) / "pages.csv.gz"
            with gzip.open(archived, "wt", encoding="utf-8", newline="") as file:
                csv.writer(file).writerow(["day", "group", "text"])
            (Path(folder) / "2026").mkdir()
            shutil.copy(FIXTURE, Path(folder) / "2026" / "2026-12-15.html.gz")
            days = history.daily_offers(Path(folder), imported, archived)
        self.assertEqual({day: len(offers) for day, offers in days.items()}, {"2026-12-14": 1, "2026-12-15": 81})
        self.assertEqual((days["2026-12-14"][0].price, days["2026-12-14"][0].flags), (1000, ["bundle_only"]))


class ImportedSsdTest(unittest.TestCase):
    """data/history/ 裡真正的 SSD 舊報價。"""

    @classmethod
    def setUpClass(cls) -> None:
        with tempfile.TemporaryDirectory() as empty:
            cls.days = history.daily_ssd_offers(Path(empty), ROOT / history.ARCHIVED_SSD)

    def test_every_row_parses_except_adverts_and_the_typo(self) -> None:
        self.assertEqual((len(self.days), min(self.days), max(self.days)), (169, "2025-01-07", "2026-12-16"))
        self.assertEqual(sum(map(len, self.days.values())), 31896)
        failed = {o.raw_text for offers in self.days.values() for o in offers if not o.ok}
        failed = {text[:9] for text in failed if "登錄" not in text and "活動" not in text}
        self.assertEqual(failed, {"致態小翼e7 50"})  # 店家把 500G 打成 500B

    def test_marked_down_price_is_the_current_one(self) -> None:
        points = history.changes(self.days)["kingston|furyrenegadeg5|1000|2280", "standard"]
        self.assertEqual(points[-1], Point("2026-12-12", 7200))  # 條目寫 $13000↘$7200

    def test_spaces_and_case_in_the_name_do_not_split_the_history(self) -> None:
        gen5 = "M.2 PCIe 5.0 (Gen5) SSD固態硬碟"
        series = history.changes({
            "2025-04-26": [ssd.parse_line(gen5, "三星 Samsung 9100PRO 2TB/PCIe 5.0 x4/讀:14700/寫:13400/TLC【五年保】, $9789 ◆ ★")],
            "2025-06-13": [ssd.parse_line(gen5, "三星 Samsung 9100 PRO 2TB/PCIe 5.0 x4/讀:14700/寫:13400/TLC【五年保】, $8999 ◆ ★")],
        })
        self.assertEqual(list(series.values()), [[Point("2025-04-26", 9789), Point("2025-06-13", 8999)]])

    def test_heatsink_and_build_prices_are_separate(self) -> None:
        def offer(text: str) -> ssd.SsdOffer:
            return ssd.parse_line("M.2 PCIe 4.0 (Gen4) SSD固態硬碟", text)

        series = history.changes({"2026-08-19": [
            offer("WD 藍標 SN5100 1TB/Gen4 PCIe 4.0/讀7100/寫6700/QLC【五年保】, $6780"),
            offer("WD 藍標 SN5100 1TB/Gen4 PCIe 4.0/讀7100/寫6700/QLC【五年保】~組裝價~, $4990"),
            offer("WD 藍標 SN5100 1TB含散熱片/Gen4 PCIe 4.0/讀7100/寫6700/QLC【五年保】, $7280"),
        ]})
        self.assertEqual({key: points[0].price for key, points in series.items()}, {
            ("wd|sn5100|1000|2280", "standard"): 6780,
            ("wd|sn5100|1000|2280", "bundle"): 4990,
            ("wd|sn5100|1000|2280|散熱片", "standard"): 7280,
        })


class ImportedRamTest(unittest.TestCase):
    """data/history/ 裡真正的記憶體舊報價。"""

    @classmethod
    def setUpClass(cls) -> None:
        with tempfile.TemporaryDirectory() as empty:
            cls.days = history.daily_ram_offers(Path(empty), ROOT / history.ARCHIVED_RAM)
        cls.series = history.changes(cls.days)

    def test_every_row_parses_except_the_misplaced_heading(self) -> None:
        self.assertEqual((len(self.days), min(self.days), max(self.days)), (169, "2025-01-07", "2026-12-16"))
        self.assertEqual(sum(map(len, self.days.values())), 52635)
        failed = {o.raw_text for offers in self.days.values() for o in offers if not o.ok}
        self.assertEqual(failed, {"桌上型記憶體 DDR5 四通道, $21500"})  # 店家把群組標題標了價

    def test_one_price_per_product_and_day(self) -> None:
        # 同一天同一個鍵有兩個價格，代表兩個不同的產品被當成同一個
        for day, offers in self.days.items():
            prices = {}
            for o in offers:
                if o.ok:
                    prices.setdefault((o.model, o.variant, "bundle_only" in o.flags), set()).add(o.price)
            self.assertEqual([key for key, found in prices.items() if len(found) > 1], [], day)

    def test_history_continues_across_renames(self) -> None:
        points = self.series["ADATA|Lancer Blade|desktop|DDR5|32/2|6000|30||黑|RGB|||", "standard"]
        self.assertEqual((points[0], points[-1].price), (Point("2025-01-07", 3299), 19099))
        self.assertGreater(len(points), 10)


class ImportedMbTest(unittest.TestCase):
    """data/history/ 裡真正的主機板舊報價。"""

    @classmethod
    def setUpClass(cls) -> None:
        with tempfile.TemporaryDirectory() as empty:
            cls.days = history.daily_mb_offers(Path(empty), ROOT / history.ARCHIVED_MB)
        cls.series = history.changes(cls.days)

    def test_every_board_parses(self) -> None:
        self.assertEqual((len(self.days), min(self.days), max(self.days)), (169, "2025-01-07", "2026-12-16"))
        self.assertEqual({o.raw_text for offers in self.days.values() for o in offers if not o.ok}, set())
        self.assertEqual({o.raw_text for offers in self.days.values() for o in offers if o.variant == "combo"}, set())

    def test_one_price_per_board_and_day(self) -> None:
        twice = set()
        for offers in self.days.values():
            prices = {}
            for o in offers:
                prices.setdefault((o.model, o.variant), set()).add(o.price)
            twice |= {key for key, found in prices.items() if len(found) > 1}
        # 這兩張是店家自己把同一個名稱列了兩次、價格不同，各只有一兩天
        self.assertEqual(twice, {("MSI|PROZ890SWIFIWHITE", "standard"), ("ASUS|TUFGAMINGX870PROWIFI7WNEO", "standard")})

    def test_history_continues_across_the_new_format(self) -> None:
        # 2026 年 8 月店家把「型號(規格)」改寫成「｛型號｝規格」，同一張板子要接得起來
        before, after = (next(d for d in sorted(self.days, reverse=way) if (d < "2026-08-20") == way) for way in (True, False))
        old, new = ({o.model for o in self.days[day]} for day in (before, after))
        self.assertGreater(len(old & new) / len(new), 0.95)


if __name__ == "__main__":
    unittest.main()
