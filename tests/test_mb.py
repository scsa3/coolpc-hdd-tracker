"""主機板解析的測試：用 2026-12-15 的快照，和舊頁面上的原文。"""
from __future__ import annotations

import unittest
from pathlib import Path

from scraper import extract, fetch, mb

FIXTURE = Path(__file__).parent / "fixtures" / "coolpc-2026-12-15.html.gz"
B850 = "AMD B850 / AM5腳位(DDR5)"
B760 = "Intel B760 / 1700腳位(DDR4)-12~14代皆支援"
X870 = "AMD X870E & X870 / AM5腳位(DDR5)"
Z890 = "Intel Z890 / 1851腳位(DDR5)"
TRX50 = "AMD TRX50 / Socket sTR5"


class MbTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.options = extract.mb_products(fetch.load_snapshot(FIXTURE))
        cls.offers = [mb.parse_line(o.group, o.text) for o in cls.options]

    def test_every_offer_parses(self) -> None:
        self.assertEqual(len(self.offers), 334)
        self.assertEqual([o.raw_text for o in self.offers if o.issues], [])
        boards = mb.single_boards(self.offers)
        self.assertEqual([o.raw_text for o in boards if not o.form_factor], [])
        self.assertEqual({o.brand for o in boards}, {"ASUS", "GIGABYTE", "MSI", "ASRock"})
        self.assertEqual({o.platform for o in boards}, {"Intel", "AMD"})

    def test_tricky_lines(self) -> None:
        # (群組, 原文, 品牌, 型號, 晶片組, 腳位, DDR, 尺寸, 有線, 無線, 供電, 保固)
        cases = [
            (B850, "｛華碩 TUF GAMING B850M-PLUS II｝M-ATX/2.5G/註五年/14+2+1相, $6290↘$5790 ◆ ★",
             "ASUS", "TUF GAMING B850M-PLUS II", "B850", "AM5", 5, "M-ATX", [2.5], None, "14+2+1", 5),
            (X870, "微星 MEG X870E GODLIKE(E-ATX/Marvell 10G+LAN 5G+Wi-Fi 7)24+2+1相*任搭優惠7/31止, $34900 ◆ ★",
             "MSI", "MEG X870E GODLIKE", "X870E", "AM5", 5, "E-ATX", [10, 5], "7", "24+2+1", None),  # 群組有兩種晶片組
            (Z890, "NZXT N9 Z890(白)(ATX/LAN 5Gb+Wi-Fi 7/五年換新)20+1+1相, $13990 ◆ ★",
             "NZXT", "N9 Z890(白)", "Z890", "1851", 5, "ATX", [5], "7", "20+1+1", 5),  # 第一個括號是顏色
            (Z890, "｛技嘉 Z890 AORUS XTREME AI TOP(E-ATX/2*10G+Wi-Fi7/22+1+2相 *優惠至12/31, $33990 ◆ ★",
             "GIGABYTE", "Z890 AORUS XTREME AI TOP", "Z890", "1851", 5, "E-ATX", [10, 10], "7", "22+1+2", None),  # 店家漏打｝
            (B760, "｛華碩 B760M-AYW WIFI D4｝M-ATX/2.5G+無線/註五年/2DIMM/8相 *保固升級, $3990↘$3840 ★",
             "ASUS", "B760M-AYW WIFI D4", "B760", "1700", 4, "M-ATX", [2.5], "yes", "8", 5),
            ("AMD B650E & B650 / AM5腳位(DDR5)", "華擎 B650M-H/M.2+ WiFi(M-ATX/LAN 1G+無線/註四年/2DIMM)6+1+1相, $3490↘$2990 ◆ ★",
             "ASRock", "B650M-H/M.2+ WiFi", "B650", "AM5", 5, "M-ATX", [1], "yes", "6+1+1", 4),  # 型號裡的加號不是合購
            ("AMD WRX90 / Socket sTR5", "｛華碩 PRO WS WRX90E-SAGE SE｝EEB/2*Intel 10G+LAN 1G/註四年/8DIMM/(16*2)+3+3+3, $44990 ★ ↓任搭500↓",
             "ASUS", "PRO WS WRX90E-SAGE SE", "WRX90", "sTR5", 5, "EEB", [10, 10, 1], None, "(16*2)+3+3+3", 4),
            (X870, "華碩 ROG CROSSHAIR 2006(ATX/LAN10+5Gb+Wi-Fi 7)20+2+2相 [二十周年紀念版], $24206",
             "ASUS", "ROG CROSSHAIR 2006", "X870E", "AM5", 5, "ATX", [5], "7", "20+2+2", None),  # 型號沒寫晶片組，看群組
        ]
        for group, text, *expected in cases:
            o = mb.parse_line(group, text)
            self.assertEqual(o.issues, [], text)
            self.assertEqual([o.brand, o.name, o.chipset, o.socket, o.generation, o.form_factor, o.lan, o.wifi, o.phases, o.warranty_years], expected, text)

    def test_registered_warranty_and_bundle_discount(self) -> None:
        o = mb.parse_line(TRX50, "客訂｛華碩 PRO WS TRX50-SAGE WIFI｝CEB/10G+2.5G+Wi-Fi7/註四年 36相, $31990 ◆ ★ 熱賣 ↓任搭290↓")
        self.assertEqual((o.warranty_years, o.warranty_register, o.bundle_discount, o.flags), (4, True, 290, ["hot", "to_order"]))
        o = mb.parse_line("Intel H81 / 1150腳位(DDR3)", "技嘉 H81M-DS2(M-ATX/1A/U3/LPT+COM埠/三年保), $1990 ◆ ★")
        self.assertEqual((o.generation, o.warranty_years, o.warranty_register, o.bundle_discount), (3, 3, False, None))

    def test_prices_that_need_a_cpu_are_separate(self) -> None:
        bundle = ["[任搭U]微星 PRO B650M-B(M-ATX/Realtek 2.5G/註四年)6+2+1相-3/31止", "裝機價｛華碩 PRIME B550M-K ARGB-CSM｝M-ATX/LAN 1G/2DIMM/註四年/4+2相",
                  "華碩 PRIME H610M-F D4 R2.0-CSM(M-ATX/Realtek 1Gb/註冊四年/2DIMM)5相-裝機價", "華擎 B760M-HDV/M.2(M-ATX/Realtek 2.5Gb/註冊四年)7+1+1相【搭機價】",
                  "[不零售! 需搭9800X3D] 微星 X670E GAMING PLUS WIFI(ATX/LAN2.5G+無線/註五年)", "【任搭CPU】華碩 PRIME Z790-P D4-CSM (專案！限與K版U同發票)"]
        # 「任搭優惠到…」說的是另外折的 ↓任搭N↓，標價本身單買就有
        standard = ["微星 PRO B650-S WIFI(ATX/LAN2.5G+AMD 無線/註五年)12+2+1相*任搭到11/30", "客訂｛華碩 Pro WS W790-ACE｝CEB/8*DDR5/10G+2.5G/註四年"]
        for text in bundle + standard:
            self.assertEqual(mb.parse_line(B850, text + ", $3990 ◆ ★").variant, "bundle" if text in bundle else "standard", text)

    def test_combos_are_not_boards(self) -> None:
        combos = [
            "[合購優惠] 華碩 PRIME B550M-K WIFI + AMD R5 5600X MPK【6核/12緒】12/31止, $6590 ★",
            "[合購優惠] 技嘉 X870E AERO X3D WOOD+AMD R7 9800X3D[8核/16緒]*優惠至12/26, $25990 ★",
            "[合購優惠] 華擎 B650M-H/M.2+ 加 華擎 RX9060XT Challenger 16GB OC *6/30止, $17990 ★",
            "華碩 TUF GAMING B850-BTF WIFI W背插(ATX)+華碩TUF GAMING LC III 360 ARGB LCD水冷, $12680 ◆ ★ 熱賣",
            "[搭技嘉B760折666]技嘉 GP-UD750GM PG5(750W) 雙8/金牌/全模組/ATX3.0/5年保, $2824 ★",
            "[搭技嘉X870] 加購 AORUS WATERFORCE X II 360 鷹神二代 水冷(原價8990) 11/29止, $6990 ★",
            "微星玩具總動員-大全配(Z890主機板/5070顯卡/850W電源/360水冷/主題機殼), $48990 ★ 熱賣",
            "AMD R7 7700 MPK(含風扇)+華碩 ROG B650-A GAMING WIFI+ RTX5060-O8G巨齒鯊, $24990 ◆ ★ 熱賣",
        ]
        offers = [mb.parse_line(B850, text) for text in combos]
        self.assertEqual([o.raw_text for o in offers if o.variant != "combo" or not o.ok], [])
        self.assertEqual(mb.single_boards(offers), [])
        self.assertEqual(len(self.offers) - len(mb.single_boards(self.offers)), sum("合購優惠" in o.text for o in self.options))

    def test_a_new_brand_is_listed_with_a_warning(self) -> None:
        o = mb.parse_line(B850, "｛映泰 B850MT-E PRO｝M-ATX/2.5G/註三年/8+2+1相, $3290 ◆ ★")
        self.assertEqual((o.ok, o.variant, o.brand, o.name), (True, "standard", "映泰", "B850MT-E PRO"))
        self.assertEqual(o.issues, [{"level": "warning", "field": "brand", "code": "unknown"}])
        o = mb.parse_line(B850, "ASUS PRO WS B850M-ACE SE(M-ATX/Realtek10Gb+Intel 2.5Gb/註四年), $12990 ◆ ★ ↓任搭290↓")
        self.assertEqual((o.issues, o.brand, o.lan), ([], "ASUS", [10, 2.5]))  # 出現過用英文品牌名的

    def test_unreadable_lines_are_errors(self) -> None:
        for group, text in [(B850, "華碩 TUF GAMING B850M-PLUS(M-ATX/LAN2.5G)14+2+1相"), (B850, "華碩 某個新東西, $3990 ◆ ★"),
                            ("新的群組", "｛華碩 TUF GAMING B850M-PLUS II｝M-ATX/2.5G/註五年/14+2+1相, $5790 ◆ ★")]:
            self.assertFalse(mb.parse_line(group, text).ok, text)

    def test_history_key_survives_the_shop_rewriting_names(self) -> None:
        same = [
            ("華碩 PRIME H610M-K-CSM(DDR5)(M-ATX/LAN 1Gb/註冊四年/2DIMM)", "｛華碩 PRIME H610M-K-CSM｝M-ATX/LAN 1G/註四年/8相電源/2DIMM [DDR5]"),
            ("技嘉 Z890 AORUS ELITE WIFI7 ICE 冰魄白(ATX/LAN2.5Gb+Wi-Fi 7)16+1+2相-獨家", "｛技嘉 Z890 AORUS ELITE WIFI7 ICE｝冰魄白/ATX/2.5G+Wi-Fi7/16+1+2相-獨家"),
            ("｛微星 X870I EDGE TI EVO WIFI｝Mini-ITX/5G+Wi-Fi7/註五年/8+2+1相", "｛微星 MPG X870I EDGE TI EVO WIFI｝Mini-ITX/5G+Wi-Fi7/註五年/8+2+1相"),
            ("華碩 B760M-AYW WIFI D4 阿唷喂(M-ATX/Realtek 2.5Gb+無線/2DIMM)8相", "｛華碩 B760M-AYW WIFI D4｝M-ATX/2.5G+無線/註五年/2DIMM/8相"),
        ]
        for old, new in same:
            self.assertEqual(*(mb.parse_line(B850, text + ", $3990 ◆ ★").model for text in (old, new)))

    def test_history_key_separates_different_boards(self) -> None:
        different = [
            ("｛華碩 TUF GAMING B850M-PLUS｝M-ATX/2.5G/14+2+1相", "｛華碩 TUF GAMING B850M-PLUS II｝M-ATX/2.5G/14+2+1相"),
            ("｛技嘉 H610M K｝M-ATX/LAN 1G/5相", "｛技嘉 H610M K DDR4｝M-ATX/LAN 1G/5相"),
            ("華擎 B650M-H/M.2(M-ATX/LAN 1G)6+1+1相", "華擎 B650M-H/M.2+(M-ATX/LAN 1G)6+1+1相"),
            ("NZXT N9 Z890(白)(ATX/LAN 5Gb+Wi-Fi 7)20+1+1相", "NZXT N9 Z890(黑)(ATX/LAN 5Gb+Wi-Fi 7)20+1+1相"),
        ]
        for one, other in different:
            self.assertNotEqual(*(mb.parse_line(B850, text + ", $3990 ◆ ★").model for text in (one, other)))


if __name__ == "__main__":
    unittest.main()
