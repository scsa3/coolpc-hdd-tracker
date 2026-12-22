"""記憶體解析的測試：用 2026-12-15 的快照，和舊頁面上的原文。"""
from __future__ import annotations

import unittest
from pathlib import Path

from scraper import extract, fetch, ram

FIXTURE = Path(__file__).parent / "fixtures" / "coolpc-2026-12-15.html.gz"
DUAL = "桌上型記憶體 DDR5 雙通道"


class RamTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        page = fetch.load_snapshot(FIXTURE)
        cls.offers = [ram.parse_line(o.group, o.text) for o in extract.ram_products(page)]

    def test_every_offer_parses(self) -> None:
        self.assertEqual(len(self.offers), 182)
        self.assertEqual([o.raw_text for o in self.offers if o.issues], [])

    def test_tricky_lines(self) -> None:
        # (群組, 原文, 品牌, 系列, 總容量, 條數, 時脈, CL, 顏色, RGB)
        cases = [
            (DUAL, "芝奇 皇家戟RGB(雙通16GB*2)D5-6000 C28金(F5-6000J2836G16GX2-TR5NG)EXPO, $5990↘$5790 ◆ ★",
             "G.Skill", "Trident Z5 Royal Neo", 32, 2, 6000, 28, "金", True),  # 沒寫總容量
            (DUAL, "芝奇G.SKILL 幻鋒戟RGB 32GB(雙通16G*2) D5-6000黑( F5-6000J3636F16GX2-TZ5RK)XMP, $3490 ◆ ★",
             "G.Skill", "Trident Z5", 32, 2, 6000, 36, "黑", True),  # CL 只寫在料號裡
            (DUAL, '芝奇Flare X5 烈焰槍256GB("雙通"四根64G*4)D5-6000 CL34黑｛F5-6000J3444F64GX4-FX5｝, $189000↗$193500 ◆ ★',
             "G.Skill", "Flare X5", 256, 4, 6000, 34, "黑", False),
            (DUAL, "威剛 16GB(雙通16GB*2) D5 6000 XPG Lancer Blade(矮版)/CL28黑【AMD首選】【雙參數】, $3899 ◆ ★ 熱賣",
             "ADATA", "Lancer Blade", 32, 2, 6000, 28, "黑", False),  # 店家把總容量打錯
            ("桌上型記憶體 DDR5 單條", "海盜船 VENGEANCE 單條16G DDR5-6000/CL36 (CMK16GX5M1E6000Z36), $7300 ◆",
             "Corsair", "Vengeance", 16, 1, 6000, 36, None, False),  # 料號裡的 16GX5 不是「16G 五條」
            ("桌上型記憶體 DDR4", "金士頓 8GB DDR4-3200 FURY Beast(獸獵者)｛KF432C16BB/8｝(1024*8), $3450 ◆ ★",
             "Kingston", "FURY Beast", 8, 1, 3200, 16, None, False),  # 「金士頓」不是金色
            ("筆記型記憶體 DDR3", "｛UMAX NB 8GB DDR3L-1600｝低電壓(512*8), $780 ◆ ★ 熱賣",
             "UMAX", None, 8, 1, 1600, None, None, False),
            ("伺服器專用記憶體 DDR5 ECC DIMM", "芝奇G.SKILL ZETA R5128G(32G*4)D5-6000 C30 ECC(F5-6000R3036G32GQ4-ZR5K, $28000↘$27500 ◆ ★",
             "G.Skill", "Zeta R5", 128, 4, 6000, 30, None, False),  # R5 和 128G 黏在一起
        ]
        for group, text, *expected in cases:
            o = ram.parse_line(group, text)
            self.assertTrue(o.ok, o.issues)
            self.assertEqual([o.brand, o.series, o.capacity_gb, o.sticks, o.speed, o.cl, o.color, o.rgb], expected, text)

    def test_use_and_generation_come_from_the_group(self) -> None:
        found = {(o.use, o.generation, o.ecc) for o in self.offers}
        self.assertEqual({kind for kind in found if kind[0] != "server"}, {
            ("desktop", 5, None), ("desktop", 4, None), ("desktop", 3, None), ("laptop", 5, None), ("laptop", 4, None), ("laptop", 3, None)})
        self.assertEqual({kind for kind in found if kind[0] == "server"}, {("server", 5, "ecc"), ("server", 5, "reg"), ("server", 4, "reg")})

    def test_build_price_and_flags(self) -> None:
        def line(note: str) -> ram.RamOffer:
            return ram.parse_line("桌上型記憶體 DDR4", "UMAX 16GB DDR4-3200(1024*8)CL22%s, $3388 ◆ ★" % note)

        self.assertEqual([line(n).variant for n in ("", "~組裝價~", "~搭機價~", "~限搭NB價~", "~限組裝~")], ["standard", "bundle", "bundle", "bundle", "standard"])
        self.assertEqual(line("~限組裝~").flags, ["bundle_only"])
        self.assertEqual(line("【客訂】").flags, ["to_order"])

    def test_history_key_survives_the_shop_rewriting_names(self) -> None:
        same = [
            (DUAL, "威剛 32GB(雙通16GB*2) DDR5 6000 XPG Lancer Blade RGB(矮版)/CL30黑【雙參數】, $3299 ◆ ★ 熱賣",
             "威剛 32G(雙通16G*2)D5-6000/CL30 LancerBlade矮RGB黑｛AX5U6000C3016G-DTLABRBK｝, $19099 ◆ ★"),
            (DUAL, "金士頓 64GB(雙通32GB*2) DDR5-6000/CL30 FURY Beast 白 (獸獵者)【具雙參數】, $6650↘$6088 ◆ ★",
             "｛金士頓 64GB(雙通32GB*2) DDR5-6000/CL30 FURY Beast｝白 (獸獵者), $38500↗$41500 ◆ ★"),
            (DUAL, "KLEVV(科賦)64GB(雙通道32GB*2)DDR5 6000 CRAS V RGB/CL30 晶燦白【雙參數】, $6359 ◆ ★ 熱賣",
             "｛KLEVV(科賦)64GB(雙通道32GB*2)DDR5 6000/CL30 CRAS V RGB｝晶燦白, $34388 ◆ ★"),
            (DUAL, "海盜船 VENGEANCE 128G(64G*2) D5-6000/CL40 灰(CMK128GX5M2D6000C40)~by order~, $48000 ◆ ★",
             "海盜船 VENGEANCE 128G(64G*2)DDR5-6000/CL40 黑｛CMK128GX5M2D6000C40｝, $88888 ◆ ★"),
            ("桌上型記憶體 DDR4", "UMAX 16GB DDR4-2666原生顆粒製(1024*8), $3900 ◆ ★", "｛UMAX 16GB DDR4-2666｝(1024*8)CL19, $3750↘$3590 ◆ ★"),
        ]
        for group, old, new in same:
            self.assertEqual(ram.parse_line(group, old).model, ram.parse_line(group, new).model, new)

    def test_history_key_separates_different_products(self) -> None:
        rdimm = "伺服器專用記憶體 DDR5 RDIMM"
        different = [
            (DUAL, "芝奇 RipjawsM5 RGB焰刃32GB(16G*2)D5-6000/CL36黑(F5-6000J3636F16GX2-RM5RK雙參, $3200 ◆ ★",
             "芝奇 RipjawsM5 RGB焰刃32GB(16G*2)D5-6000/CL36黑(F5-6000J3648D16GX2-RM5RK)XMP, $2890 ◆ ★"),
            (rdimm, "金士頓64G 6400MT/s D5 ECC Reg CL52 DIMM 2R*4 Micron H｛KSM64R52BD4/64MH｝, $93000 ◆ ★",
             "金士頓64G 6400MT/s D5 ECC Reg CL52 DIMM 2R*4 Hynix A Rambus｛KSM64R52BD4/64HA｝, $89800 ◆ ★"),
            (rdimm, "金士頓16GB 5600MT/s D5 ECC CL46 DIMM 1Rx8 Hynix A(KSM56E46BS8KM/16HA), $2850 ◆ ★",
             "金士頓16GB 5600MT/s D5 ECC Reg CL46 DIMM 1R*8 Hynix A Rambus (KSM56R46BS8/16HA), $3500 ◆ ★"),
            (DUAL, "威剛 64GB(雙通32GB*2) DDR5 6000 XPG Lancer RGB/CL30 白【雙參數】, $7019 ◆ ★",
             "威剛 64GB(雙通32GB*2) DDR5 6000 XPG Lancer RGB/CL30(吹雪)白【雙參數】, $6199 ◆ ★"),
        ]
        for group, one, other in different:
            self.assertNotEqual(ram.parse_line(group, one).model, ram.parse_line(group, other).model, one)

    def test_adverts_are_not_products(self) -> None:
        adverts = ["❤ [官網活動] 買威剛/XPG商品可參加【APPLE Macbook Air、旅遊金$12,000】抽獎活動",
                   "↪ 買HT200 32GB(雙通16GB*2) DDR5 6000加購 Acer/Predator 全系列 SSD 再折 $100",
                   "活動 12/26-1/26 期間，上網登記送 7-11 商品禮券 300 元*1(1/27由廠商統一寄出贈品), $1 ◆"]
        for text in adverts + ["UMAX 16GB, $1500 ◆"]:
            self.assertEqual(extract.Option(DUAL, "1", "", text).is_product, text not in adverts, text)


if __name__ == "__main__":
    unittest.main()
