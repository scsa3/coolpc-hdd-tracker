"""價格歷史的測試。"""
from __future__ import annotations

import csv
import gzip
import shutil
import tempfile
import unittest
from pathlib import Path

from scraper import hdd, history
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

    def test_sale_without_its_price_is_marked(self) -> None:
        series = history.changes({
            "2026-04-01": [offer("$6990")],
            "2026-04-02": [offer("$6990", "【少量到貨】▼下殺到 4/2 23:59")],
            "2026-04-03": [offer("$6990")],
        })
        self.assertEqual(series[STANDARD], [Point("2026-04-01", 6990), Point("2026-04-02", 6990, True), Point("2026-04-03", 6990)])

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

    def test_own_snapshot_wins_on_the_same_day(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            imported = Path(folder) / "old.csv.gz"
            with gzip.open(imported, "wt", encoding="utf-8", newline="") as file:
                rows = csv.writer(file)
                rows.writerow(["scraped_at", "subcategory", "name", "price", "remark"])
                for day in ("2026-12-14", "2026-12-15"):
                    rows.writerow([day + " 09:00:00", "3.5吋 SATA3 傳統碟", "WD 4TB【藍標】(128M/5400轉/3年保) (WD40EZZX)", "1000", "限組裝"])
            (Path(folder) / "2026").mkdir()
            shutil.copy(FIXTURE, Path(folder) / "2026" / "2026-12-15.html.gz")
            days = history.daily_offers(Path(folder), imported)
        self.assertEqual({day: len(offers) for day, offers in days.items()}, {"2026-12-14": 1, "2026-12-15": 81})
        self.assertEqual((days["2026-12-14"][0].price, days["2026-12-14"][0].flags), (1000, ["bundle_only"]))


if __name__ == "__main__":
    unittest.main()
