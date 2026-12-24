"""主機板完整規格整理成網頁文字的測試。"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from scraper import catalog, mb_detail

ROOT = Path(__file__).parents[1]


def slot(speed, mode=None, **more):
    return {"slot": "PCIe " + speed, "mode": mode, "count": 1, "from": "CPU", "name": None, **more}


def m2(name, pcie, **more):
    return {"name": name, "pcie": pcie, "sata": False, "from": "CPU", "lengths": [2280], **more}


class MbDetailTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.full = json.loads((ROOT / catalog.MB_FULL_PATH).read_text(encoding="utf-8"))
        cls.shown = {key: mb_detail.detail(spec) for key, spec in cls.full.items()}

    def test_every_board_of_the_first_batch_is_there(self) -> None:
        saved = json.loads((ROOT / catalog.MB_PATH).read_text(encoding="utf-8"))
        self.assertEqual({key for key, spec in saved.items() if spec["by"] == "claude"}, self.full.keys())
        self.assertIsNone(mb_detail.detail(None))  # 之後新上架的不在這個檔案裡

    def test_only_gigabyte_has_nothing_to_add(self) -> None:
        self.assertEqual({key.split("|")[0] for key, shown in self.shown.items() if shown is None}, {"GIGABYTE"})
        self.assertFalse([key for key, shown in self.shown.items() if shown and key.startswith("GIGABYTE")])

    def test_values_are_text_without_leftovers(self) -> None:
        for key, shown in self.shown.items():
            for name, value in (shown or {}).items():
                for text in value if isinstance(value, list) else [value]:
                    self.assertIsInstance(text, str, (key, name))
                    self.assertNotRegex(text, r"None|\bnull\b|not supported|[{}\n]", (key, name))
                    self.assertEqual(text, text.strip(), (key, name))
                    self.assertTrue(text or isinstance(value, str), (key, name))  # 清單裡不能有空的一項

    def test_a_known_board(self) -> None:
        shown = self.shown["ASRock|X870ETAICHI"]
        self.assertEqual([shown[name] for name in ("lan", "ac", "cp", "sf", "f2", "rs", "tpm")],
                         ["Realtek RTL8126 5G", "Realtek ALC4082", "8-pin ×2", "4 個", "4 孔（2 個接頭）", "0、1、10", ""])
        self.assertEqual(shown["m2"][0], "M2_1：PCIe 5.0 x4，裝 Ryzen 8000 是 PCIe 4.0 x4；接 CPU，可裝 2280")
        self.assertNotIn("sz", shown)  # 原廠沒寫的不會出現

    def test_same_slot_with_different_cpus_is_one_line(self) -> None:
        slots = [slot("5.0 x16", "x16", cpu="Ryzen 9000 & 7000"), slot("4.0 x16", "x8/x4", cpu="Ryzen 8000"),
                 {**slot("4.0 x16", "x4"), "from": "chipset", "count": 2}]
        self.assertEqual(mb_detail._slots(slots), [
            "裝 Ryzen 9000／7000 是 PCIe 5.0 x16，裝 Ryzen 8000 是 PCIe 4.0 x16（跑 x8/x4）；接 CPU",
            "2 條 PCIe 4.0 x16（跑 x4）；接晶片組"])
        # 其中一種 CPU 少一條；只有一種 CPU 時不用寫
        slots = [slot("5.0 x16", "x16 or x8/x8", cpu="Ryzen 9000 & 7000", count=2), slot("4.0 x16", "x8/x4", cpu="Ryzen 8000")]
        self.assertEqual(mb_detail._slots(slots), [
            "2 條：裝 Ryzen 9000／7000 是 PCIe 5.0 x16（跑 x16 或 x8/x8），裝 Ryzen 8000 只有 1 條 PCIe 4.0 x16（跑 x8/x4）；接 CPU"])
        self.assertEqual(mb_detail._slots([slot("4.0 x16", cpu="Core (14th & 13th & 12th Gen)")]), ["PCIe 4.0 x16；接 CPU"])

    def test_m2_speed_per_cpu(self) -> None:
        phoenix = {"Ryzen 8000 (Phoenix 1)": "4.0 x4", "Ryzen 8000 (Phoenix 2)": "not supported"}
        self.assertEqual(mb_detail._m2([m2("M2_1", "5.0 x4", other_cpu=phoenix), {**m2("M2_2", "4.0 x4", other_cpu=phoenix), "sata": True}]), [
            "M2_1：PCIe 5.0 x4，裝 Ryzen 8000 (Phoenix 1) 是 PCIe 4.0 x4，裝 Ryzen 8000 (Phoenix 2) 不能用；接 CPU，可裝 2280",
            "M2_2：PCIe 4.0 x4 或 SATA，裝 Ryzen 8000 (Phoenix 1) 是 PCIe 4.0 x4，裝 Ryzen 8000 (Phoenix 2) 不能用；接 CPU，可裝 2280"])
        self.assertIsNone(mb_detail._m2([{"name": None, "from": None, "lengths": None, "pcie": "4.0 x4", "sata": None}]))  # 跟上面的條數重複


if __name__ == "__main__":
    unittest.main()
