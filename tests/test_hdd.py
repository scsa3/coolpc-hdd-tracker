"""硬碟解析器的測試。執行：python -m unittest discover -s tests"""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from scraper import extract, fetch, hdd

TESTS = Path(__file__).parent
FIXTURE = TESTS / "fixtures" / "coolpc-2026-12-15.html.gz"
GOLDEN = json.loads((TESTS / "golden_hdd.json").read_text(encoding="utf-8"))["cases"]

DESKTOP = "3.5吋 SATA3 傳統碟"

# golden_hdd.json 裡沒寫的欄位，預設值如下（list_price 預設等於 price，在測試裡處理）
DEFAULTS = {
    "series_raw": None,
    "series": None,
    "rescue_years": None,
    "thickness_mm": None,
    "variant": "standard",
    "flags": [],
    "tags": [],
}


def error_fields(offer: hdd.HddOffer) -> set:
    return {i["field"] for i in offer.issues if i["level"] == "error"}


def warning_codes(offer: hdd.HddOffer) -> set:
    return {i["code"] for i in offer.issues if i["level"] == "warning"}


class FixturePageTest(unittest.TestCase):
    """用 2026-12-15 的真實頁面測整條流程。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.page = fetch.load_snapshot(FIXTURE)
        cls.products = extract.hdd_products(cls.page)

    def test_extracts_all_hdd_products(self) -> None:
        self.assertEqual(len(self.products), 81)
        self.assertEqual(
            sorted({p.group for p in self.products}),
            sorted(
                [
                    "3.5吋 SATA3 傳統碟",
                    "3.5吋 SATA3 監控碟",
                    "3.5吋 SATA3 NAS碟",
                    "3.5吋 SATA3 企業碟",
                    "2.5吋 SATA3 筆記型",
                ]
            ),
        )

    def test_non_product_rows_are_skipped(self) -> None:
        options = extract.category_options(self.page, extract.HDD_CATEGORY_KEYWORD)
        skipped = [o.text for o in options if not o.is_product]
        self.assertTrue(any(text.startswith("共有商品") for text in skipped))
        self.assertFalse(any("$" in text for text in skipped))

    def test_every_product_parses_without_errors(self) -> None:
        failed = []
        for product in self.products:
            offer = hdd.parse_line(product.group, product.text)
            if not offer.ok:
                failed.append((product.text, offer.issues))
        self.assertEqual(failed, [])

    def test_golden_cases_come_from_the_real_page(self) -> None:
        on_page = {(p.group, p.text) for p in self.products}
        for case in GOLDEN:
            self.assertIn((case["group"], case["text"]), on_page)

    def test_missing_category_raises(self) -> None:
        with self.assertRaises(extract.PageStructureError):
            extract.category_options(self.page, "不存在的分類")


class GoldenTest(unittest.TestCase):
    """每一筆人工標註的品項，解析結果要跟標註完全一致。"""

    def test_golden_cases(self) -> None:
        self.assertGreaterEqual(len(GOLDEN), 30)
        for case in GOLDEN:
            with self.subTest(text=case["text"]):
                expected = dict(DEFAULTS, **case["expected"])
                expected.setdefault("list_price", expected["price"])
                actual = hdd.parse_line(case["group"], case["text"]).to_dict()
                self.assertTrue(actual["ok"], actual["issues"])
                self.assertEqual({key: actual[key] for key in expected}, expected)


class ValidationTest(unittest.TestCase):
    """格式跑掉的品項要被抓出來，而不是安靜地給出錯的資料。"""

    def test_missing_rpm_is_an_error(self) -> None:
        offer = hdd.parse_line(DESKTOP, "WD 4TB【藍標】(128M/3年保)｛WD40EZZX｝, $6890 ◆ ★")
        self.assertFalse(offer.ok)
        self.assertEqual(error_fields(offer), {"rpm"})

    def test_missing_model_is_an_error(self) -> None:
        offer = hdd.parse_line(DESKTOP, "WD 4TB【藍標】(128M/5400轉/3年保), $6890")
        self.assertEqual(error_fields(offer), {"model"})

    def test_free_text_line_fails_on_every_spec(self) -> None:
        offer = hdd.parse_line(DESKTOP, "Seagate 新款硬碟 歡迎洽詢, $100")
        self.assertFalse(offer.ok)
        self.assertTrue({"model", "capacity_tb", "cache_mb", "rpm", "price"} <= error_fields(offer))

    def test_addon_offer_is_an_advert_but_a_drive_mentioning_one_is_not(self) -> None:
        drive = "Toshiba 20TB【企業級】512M/7200轉/五年保(MG10ACA20TE)%s, $15990 ◆ ★"
        for text, product in (
            ("【加購價】買Toshiba 20TB【企業級】加購 華芸 AS5402T NAS主機 原價10800 !, $5999 ◆ ★ 熱賣", False),
            ("【加購價】買兩顆 Toshiba 10TB【NAS碟】加購 華芸 AS1102TL NAS主機 原價4999 !, $1999 ◆ 熱賣", False),
            (drive % "", True),
            (drive % "【可加購 NAS主機】", True),
        ):
            self.assertEqual(extract.Option("3.5吋 SATA3 企業碟", "1", "", text).is_product, product, text)

    def test_missing_warranty_is_only_a_warning(self) -> None:
        # WD Ultrastar 常常沒寫保固，型號、容量和價格都完整，照樣要列在網頁上
        offer = hdd.parse_line("3.5吋 SATA3 企業碟", "WD 8TB【Ultrastar DC HA340】256MB/7200轉(0B47078), $8690 ◆ ★")
        self.assertTrue(offer.ok)
        self.assertEqual((offer.model, offer.warranty_years, offer.price), ("0B47078", None, 8690))
        self.assertEqual(offer.issues, [{"level": "warning", "field": "warranty_years", "code": "missing"}])

    def test_unreasonable_values_are_errors(self) -> None:
        offer = hdd.parse_line(DESKTOP, "WD 400TB【藍標】(100M/1234轉/9年保)｛WD40EZZX｝, $6890")
        self.assertEqual(error_fields(offer), {"capacity_tb", "cache_mb", "rpm", "warranty_years"})

    def test_unknown_group_is_an_error(self) -> None:
        offer = hdd.parse_line("某個新分類", "WD 4TB【藍標】(128M/5400轉/3年保)｛WD40EZZX｝, $6890")
        self.assertEqual(error_fields(offer), {"usage", "form_factor"})

    def test_capacity_in_gb(self) -> None:
        offer = hdd.parse_line(DESKTOP, "WD 500GB【藍標】(64M/7200轉/3年保)｛WD5000AZLX｝, $1500")
        self.assertTrue(offer.ok, offer.issues)
        self.assertEqual(offer.capacity_tb, 0.5)

    def test_price_increase_arrow(self) -> None:
        offer = hdd.parse_line(DESKTOP, "WD 4TB【藍標】(128M/5400轉/3年保)｛WD40EZZX｝, $6890↗$7190 ◆")
        self.assertEqual((offer.list_price, offer.price), (6890, 7190))

    def test_comma_after_the_price_arrow(self) -> None:
        for price in ("$6890↘, $5990 ◆ ★", " $6890↘, $5990", ", $6890↘$5990 ◆ ★ ↓酷幣200↓"):
            with self.subTest(price=price):
                offer = hdd.parse_line(DESKTOP, "WD 4TB【藍標】(128M/5400轉/3年保)｛WD40EZZX｝" + price)
                self.assertEqual((offer.list_price, offer.price, offer.issues), (6890, 5990, []))

    def test_only_an_arrow_makes_the_comma_optional(self) -> None:
        offer = hdd.parse_line(DESKTOP, "WD 4TB【藍標】(128M/5400轉/3年保)｛WD40EZZX｝(價值$999)")
        self.assertEqual(error_fields(offer), {"price"})
        offer = hdd.parse_line(DESKTOP, "WD 4TB【藍標】(128M/5400轉/3年保)｛WD40EZZX｝省$900, $5990")
        self.assertEqual((offer.list_price, offer.price), (5990, 5990))

    def test_wording_used_in_2025(self) -> None:
        # 2025 年頁面上的原文：保固寫國字、型號中間有空格、搭機價寫在最前面
        offer = hdd.parse_line(DESKTOP, "Toshiba 2TB【P300系列】 (256M/7200轉/三年保)(HDW D320UZSVA), $1999↘$1990 ◆ ★")
        self.assertEqual((offer.model, offer.warranty_years, offer.price, offer.issues), ("HDWD320UZSVA", 3, 1990, []))
        offer = hdd.parse_line("3.5吋 SATA3 NAS碟", "Seagate 12TB【那嘶狼】256M/7200轉/三年保3年 Rescue(ST12000VN0008), $9890 ◆ ★ 熱賣")
        self.assertEqual((offer.model, offer.warranty_years, offer.rescue_years, offer.issues), ("ST12000VN0008", 3, 3, []))
        offer = hdd.parse_line(DESKTOP, "[組裝價] Seagate 2TB【新梭魚】(256M/7200轉/三年保)(ST2000DM008), $2049 ◆ ★ 熱賣")
        self.assertEqual((offer.brand, offer.model, offer.variant, offer.issues), ("Seagate", "ST2000DM008", "bundle", []))
        offer = hdd.parse_line(DESKTOP, "【限組裝】WD 1TB【藍標】(64M/7200轉/3年保) (WD10EZEX), $1990 ◆ ★")
        self.assertEqual((offer.brand, offer.series, offer.variant, offer.flags, offer.issues), ("WD", "WD Blue", "standard", ["bundle_only"], []))

    def test_bundle_price_written_after_the_model(self) -> None:
        # 第一個是 2025 年 1 月頁面上的原文
        text = "Seagate 1TB【新梭魚】(2.5吋/5400轉/128M/7mm/二年保)(ST1000LM048)%s, $1790 ◆ ★"
        for label in (" [裝機價]", " [組裝價]", "【搭機價】", "【搭購價】", "【少量到貨】【裝機價】"):
            offer = hdd.parse_line("2.5吋 SATA3 筆記型硬碟", text % label)
            self.assertEqual((offer.model, offer.variant, offer.issues), ("ST1000LM048", "bundle", []), label)
        for label in ("", "【限組裝】", " 裝機版"):  # 這些不是搭機價
            self.assertEqual(hdd.parse_line("2.5吋 SATA3 筆記型硬碟", text % label).variant, "standard", label)

    def test_series_names(self) -> None:
        offer = hdd.parse_line("3.5吋 SATA3 企業碟", "WD 20TB【Ultrastar DC HC560】512MB/7200轉(WUH722020BLE6L4), $17190 ◆ ★")
        self.assertEqual((offer.series, error_fields(offer)), ("Ultrastar DC HC560", set()))
        offer = hdd.parse_line(DESKTOP, "WD 2TB【黑標】(64M/7200轉/雙處理器/五年保)(WD2003FZEX), $4190 ◆ ★")
        self.assertEqual((offer.series, offer.issues), ("WD Black", []))

    def test_old_brackets_parse_the_same_as_new_ones(self) -> None:
        # 2026-07-11 頁面上的原文；8/21 起型號改用｛｝、「限組裝」改叫「限搭機」
        cases = [
            ("3.5吋 SATA3 NAS碟", "Seagate 16TB【那嘶狼 PRO】256M/7200轉/5年/3年 Rescue (ST16000NT001)【限組裝】, $22890 ◆ ★", "ST16000NT001"),
            ("3.5吋 SATA3 監控碟", "Toshiba 2TB【S300系列】【監控型】128MB/5400轉/3年保 (HDWT720UZSVA)【限組裝】, $4990 ◆ ★", "HDWT720UZSVA"),
            (DESKTOP, "WD 8TB【藍標】(256M/5640轉/3年保) (WD80EAAZ )【限組裝】, $11890 ◆ ★", "WD80EAAZ"),
        ]
        for group, old, model in cases:
            with self.subTest(text=old):
                new = re.sub(r" \(%s ?\)【限組裝】" % model, "｛%s｝【限搭機】" % model, old)
                self.assertNotEqual(new, old)
                actual, expected = hdd.parse_line(group, old).to_dict(), hdd.parse_line(group, new).to_dict()
                self.assertEqual((actual["model"], actual["issues"]), (model, []))
                self.assertEqual({**actual, "raw_text": None}, {**expected, "raw_text": None})

    def test_unknown_status_is_kept_with_a_warning(self) -> None:
        offer = hdd.parse_line(DESKTOP, "WD 4TB【藍標】(128M/5400轉/3年保)｛WD40EZZX｝【預購】, $6890")
        self.assertTrue(offer.ok)
        self.assertEqual(offer.flags, ["預購"])
        self.assertIn("unknown_status", warning_codes(offer))

    def test_unknown_series_nickname_is_a_warning(self) -> None:
        offer = hdd.parse_line(DESKTOP, "WD 4TB【綠標】(128M/5400轉/3年保)｛WD40EZZX｝, $6890")
        self.assertTrue(offer.ok)
        self.assertEqual((offer.series_raw, offer.series), ("綠標", None))
        self.assertIn("unknown_nickname", warning_codes(offer))


class FetchTest(unittest.TestCase):
    def test_error_page_is_rejected(self) -> None:
        with self.assertRaises(fetch.FetchError):
            fetch.check_page(b"<html>Service Unavailable</html>")

    def test_snapshot_path_uses_year_folder(self) -> None:
        self.assertEqual(
            fetch.snapshot_path("2026-12-15", Path("snapshots")),
            Path("snapshots/2026/2026-12-15.html.gz"),
        )


if __name__ == "__main__":
    unittest.main()
