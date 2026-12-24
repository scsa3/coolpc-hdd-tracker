"""CPU 解析的測試：用 2026-12-15 的快照，和舊頁面上的原文。"""
from __future__ import annotations

import unittest
from pathlib import Path

from scraper import cpu, extract, fetch

FIXTURE = Path(__file__).parent / "fixtures" / "coolpc-2026-12-15.html.gz"
ULTRA = "Intel Core Ultra 200S系列1851 腳位【內建 NPU 支援 AI】"
RAPTOR = "Intel Raptor Lake-s 14代1700 腳位"
AM4 = "AMD AM4 腳位"
RYZEN7 = "AMD AM5 7000系列"
RYZEN9 = "AMD AM5 9000系列"
WRX90 = "AMD Ryzen Threadripper WRX90系列 (不含散熱器)"


class CpuTest(unittest.TestCase):
    def test_every_offer_parses(self) -> None:
        offers = [cpu.parse_line(o.group, o.text) for o in extract.cpu_products(fetch.load_snapshot(FIXTURE))]
        self.assertEqual(len(offers), 39)
        self.assertEqual([o.raw_text for o in offers if o.issues or o.variant == "other"], [])
        self.assertEqual({o.socket for o in offers}, {"1851", "1700", "AM4", "AM5", "sTR5"})
        for o in offers:
            self.assertTrue(o.brand and o.series and o.cores and o.package, o.raw_text)
            self.assertLess(o.base_ghz, o.boost_ghz, o.raw_text)
        self.assertEqual(sum(o.variant == "bundle" for o in offers), 5)
        self.assertEqual(len({o.model for o in offers}), 34)  # 任搭價和一般售價是同一顆

    def test_tricky_lines(self) -> None:
        # (群組, 原文, 鍵, 系列, 腳位, 核心, 執行緒, 基本, 最高, 快取, 功耗, 內顯, 散熱器, 包裝)
        cases = [
            (ULTRA, "｛Intel Core Ultra 5 250K Plus｝【18核】4.2G(↑5.3G) /30M /帶內顯.K版無扇【代理盒裝】, $7150 ★ 熱賣",
             "Intel|COREULTRA5250KPLUS", "Core Ultra 200", "1851", 18, None, 4.2, 5.3, 30, None, True, False, "box"),
            (RAPTOR, "Intel i5-14400F【10核/16緒】2.5GHz(↑4.7G)/20M/無內顯/65W 【代理盒裝】, $4600 ◆ ★",
             "Intel|I514400F", "Core 14 代", "1700", 10, 16, 2.5, 4.7, 20, 65, False, None, "box"),
            (AM4, "AMD R7 5700X 代理盒裝【8核/16緒】3.4G(↑4.6G)65W/32M/無風扇/7nm 原生PCIe4.0, $6970↘$6490 ◆ ★",
             "AMD|R75700X", "Ryzen 5000", "AM4", 8, 16, 3.4, 4.6, 32, 65, None, False, "box"),
            (RYZEN7, "AMD R7 7700 MPK(代理含風扇)【8核/16緒】3.8G(↑5.3G)65W /具內顯 /代理商三年保, $7190 ◆ ★ 熱賣",
             "AMD|R77700", "Ryzen 7000", "AM5", 8, 16, 3.8, 5.3, None, 65, True, True, "tray"),
            (WRX90, "｛AMD Ryzen TR PRO 9955WX｝代理盒裝【16核/32緒】4.5G(↑5.4G)350W/64M/4nm, $56750 ◆ ★",
             "AMD|RYZENTRPRO9955WX", "Threadripper PRO 9000", "sTR5", 16, 32, 4.5, 5.4, 64, 350, None, False, "box"),
        ]
        for group, text, *expected in cases:
            o = cpu.parse_line(group, text)
            self.assertEqual((o.issues, o.variant), ([], "standard"), text)
            self.assertEqual([o.model, o.series, o.socket, o.cores, o.threads, o.base_ghz, o.boost_ghz, o.cache_mb, o.tdp_w, o.igpu, o.fan, o.package], expected, text)

    def test_prices_that_need_a_motherboard_are_marked(self) -> None:
        for group, text in (
            (RYZEN9, "｛AMD R7 9800X3D｝代理盒裝【8核/16緒】4.7G(↑5.2G)120W /96M /帶內顯~任搭價~, $14950 ◆ ★ 熱賣"),
            (RYZEN9, "[任搭專案 ]｛AMD R5 9600X｝代理盒裝【6核/12緒】3.9G(↑5.4G)任搭主機板現省900, $7250 ◆ ★ 熱賣"),
            (RYZEN9, "任搭專案 ]｛AMD R7 9800X3D｝代理盒【8核/16緒】4.7G(↑5.2G)任搭主機板現省1200, $13800 ◆ ★ 熱賣"),  # 店家漏打 [
            (RYZEN7, "[組裝/升級] AMD R7 7800X3D Tray盤【8核/16緒】4.2G(↑5.0G)96M/120W/具內顯三年保, $9990 ◆ ★ 熱賣"),
            (ULTRA, "[降價！限定板] Intel Core Ultra 9 285K【24核/24緒】3.7G/內顯 須搭華碩ROG系列主板, $16950 ★ 熱賣"),
            (RAPTOR, "i5-14600KF 任搭Z790主機板 (需跟主板在同一張發票開立)現折$200元, $6600 ◆ ★ 熱賣"),
        ):
            o = cpu.parse_line(group, text)
            self.assertEqual((o.ok, o.variant), (True, "bundle"), text)
        o = cpu.parse_line("AMD AM5 7000/8000系列", "｛AMD R5 8400F｝代理盒裝【6核/12緒】4.2G(↑4.7G)65W/無內顯, $4450 ◆ ★ ↓酷幣200↓")
        self.assertEqual((o.variant, o.coin_discount, o.bundle_discount), ("standard", 200, None))

    def test_things_that_are_not_a_single_cpu_are_dropped(self) -> None:
        offers = [cpu.parse_line(RYZEN9, text) for text in (
            "【任搭AM4專案主板省$1200】技嘉 B550M DS3H AC(有線+無線+藍芽) 與CPU同發票, $1890 ★ 熱賣",
            "【神罰】Core Ultra 7 265KF+技嘉 Z890 GAMING X WIFI7+ACER GM7-2T+ 美光 32G*2 D5-6400, $22090 ★",
            "[精省錢]9800X3D+九州風神 AG620 ARGB雙風扇+純銅鍍鎳6管+銅底+ARGB=精省$700, $16290 ★ 熱賣",
        )]
        self.assertEqual([o.variant for o in offers], ["other"] * 3)
        self.assertEqual(cpu.single_cpus(offers), [])
        self.assertFalse(cpu.parse_line(RYZEN9, "AMD 看不懂的型號【6核/12緒】3.9G(↑5.4G)65W, $6450 ★").ok)  # 看不懂的要回報，不能默默丟掉


if __name__ == "__main__":
    unittest.main()
