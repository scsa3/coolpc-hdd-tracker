"""SSD 解析的測試：用 2026-12-15 的快照，抽查格式最亂的幾行。"""
from __future__ import annotations

import unittest
from pathlib import Path

from scraper import extract, fetch, ssd

FIXTURE = Path(__file__).parent / "fixtures" / "coolpc-2026-12-15.html.gz"


class SsdTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        page = fetch.load_snapshot(FIXTURE)
        cls.offers = [ssd.parse_line(o.group, o.text) for o in extract.ssd_products(page)]

    def find(self, text: str) -> ssd.SsdOffer:
        found = [o for o in self.offers if text in o.raw_text]
        self.assertTrue(found, text)
        return found[0]

    def test_every_offer_parses(self) -> None:
        self.assertEqual(len(self.offers), 146)
        self.assertEqual([o.raw_text for o in self.offers if not o.ok], [])

    def test_tricky_lines(self) -> None:
        # (條目裡的一段字, 品牌, 產品名, 容量 GB, 介面, 尺寸, 讀, 寫, 顆粒, 保固)
        cases = [
            ("T-Force GC PRO", "TeamGroup", "T-Force GC PRO", 4000, "gen5", "2280", 12500, 11000, None, 5),  # 沒有｛｝
            ("WD 黑標 SN8100", "WD", "SN8100", 2000, "gen5", "2280", 14900, 14000, "TLC", 5),  # 少了右括號
            ("Ti600s 2048G", "ZhiTai", "Ti600s", 2000, "gen4", "2280", 7400, 6800, "QLC", None),  # 2048G、沒寫保固
            ("NV3SM 500G", "Kingston", "NV3SM", 500, "gen4", "2230", 5000, 3000, None, 5),  # Cen4 錯字，尺寸看群組
            ("FA200 4TB", "Acer", "FA200", 4000, "gen4", "2280", 7100, 6100, "QLC", 5),  # 寫入沒寫「寫」
            ("｛E100 2TB｝", "Crucial", "E100", 2000, "gen4", "2280", 5000, 4500, "QLC", 5),
            ("870 QVO 8TB", "Samsung", "870 QVO", 8000, "sata", "2.5", 560, 530, "QLC", 3),  # 讀:560
        ]
        for text, brand, name, gb, iface, form, read, write, nand, warranty in cases:
            o = self.find(text)
            self.assertEqual(
                (o.brand, o.name, o.capacity_gb, o.interface, o.form_factor, o.read_mb, o.write_mb, o.nand, o.warranty_years),
                (brand, name, gb, iface, form, read, write, nand, warranty),
                text,
            )

    def test_flags(self) -> None:
        self.assertEqual(self.find("SKC600 1024G｝/2.5吋/讀550/寫520/SMI/3D TLC【五年保】~搭機價~").variant, "bundle")
        self.assertIn("bundle_only", self.find("BX500 1TB").flags)
        self.assertTrue(self.find("Crucial｛T500 1TB｝含散熱片").heatsink)
        self.assertTrue(self.find("FURY Renegade G5 1TB").dram)
        self.assertIn("gift", self.find("Ti600 1TB").flags)

    def test_old_lines_without_brackets_keep_the_same_key(self) -> None:
        # 2026-07-11 頁面上的原文，當時還沒有｛｝，容量後面直接接規格
        cases = [
            ("美光 Micron Crucial P510 1TB含散熱片 Gen5 PCIe 5.0 讀11000/寫9500/TLC【五年保】, $6179 ◆ ★", "Crucial|P510|1000"),
            ("鎧俠 KIOXIA EXCERIA BASIC 2TB PCIe 4.0 讀7300/寫6800/QLC【五年保】, $10300 ◆ ★", "Kioxia|EXCERIA BASIC|2000"),
            ("Biwin 佰維 NV3500 512G(石墨烯散熱片/Gen3/讀3500/寫2500/TLC【五年保】, $2699 ◆ ★ 熱賣", "Biwin|NV3500|512"),
            ("三星 Samsung 990 PRO 2TB含散熱片/Gen4/讀7450/寫6900/TLC【五年保】*加送玻璃杯, $20219↘$13999 ◆ ★", "Samsung|990 PRO|2000"),
        ]
        for text, key in cases:
            self.assertEqual(ssd.parse_line("M.2 2280 Gen4", text).key, key, text)

    def test_price_arrow(self) -> None:
        head = "三星 Samsung｛990 PRO 2TB｝/Gen4/讀7450/寫6900/TLC【五年保】"
        for price in (", $20219↘$13999 ◆ ★", "$20219↘, $13999 ◆ ★"):
            offer = ssd.parse_line("M.2 2280 Gen4", head + price)
            self.assertEqual((offer.list_price, offer.price), (20219, 13999), price)


if __name__ == "__main__":
    unittest.main()
