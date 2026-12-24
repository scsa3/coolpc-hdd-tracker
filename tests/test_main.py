"""命令列的測試：有品項看不懂、查不到規格或原價屋改版時，網頁該不該更新。"""
from __future__ import annotations

import contextlib
import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scraper import __main__, catalog, cpu, extract, fetch, mb

FIXTURE = Path(__file__).parent / "fixtures" / "coolpc-2026-12-15.html.gz"


class DailyRunTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.site = self.root / "site"
        self.page = fetch.load_snapshot(FIXTURE)

    def run_command(self, *words: str) -> int:
        self.output = io.StringIO()
        with mock.patch("sys.argv", ["scraper", "--dir", str(self.root / "snapshots"), *words]):
            with contextlib.redirect_stdout(self.output), contextlib.redirect_stderr(self.output):
                return __main__.main()

    def save(self, page: str, day: str = "2026-12-15") -> None:
        fetch.save_snapshot(page.encode("cp950", "replace"), self.root / "snapshots", day)

    def shown(self, name: str) -> list:
        html = (self.site / name).read_text(encoding="utf-8")
        return json.loads(re.search(r"const DATA = (\[.*?\]);\n", html, re.S).group(1))

    def test_unreadable_rows_are_left_out_and_reported(self) -> None:
        # 五類各弄壞一筆：硬碟沒寫轉速，SSD 和記憶體的容量寫錯，主機板和 CPU 的型號不見了
        page = self.page
        for old, new in self.broken_rows():
            self.assertEqual(page.count(old), 1, old)
            page = page.replace(old, new)
        self.save(page)

        self.assertEqual(self.run_command("parse", "--strict"), 1)  # 每日排程靠這個顯示失敗、寄信
        self.assertEqual(self.output.getvalue().count("[失敗]"), 5)
        self.assertEqual(self.run_command("site", "-o", str(self.site)), 0)
        self.assertIn("看不懂而沒列出 5 筆", self.output.getvalue())
        counts = [len(f(self.page)) for f in (extract.hdd_products, extract.ssd_products, extract.ram_products)]
        counts.append(len(mb.single_boards(mb.parse_line(o.group, o.text) for o in extract.mb_products(self.page))))
        counts.append(len(cpu.single_cpus(cpu.parse_line(o.group, o.text) for o in extract.cpu_products(self.page))))
        names = ("index.html", "ssd.html", "ram.html", "mb.html", "cpu.html")
        self.assertEqual([len(self.shown(n)) for n in names], [n - 1 for n in counts])
        self.assertTrue(all(d["p"] for n in names for d in self.shown(n)))

    def broken_rows(self):
        for products, pattern, new in (
            (extract.hdd_products, r"/\d+轉", ""),
            (extract.ssd_products, r"\d+(TB|GB?)", "壞掉"),
            (extract.ram_products, r"\d+GB?", "壞掉"),
            (extract.mb_products, r"｛(華碩) [^｝]*｝[^,]*", r"\1 壞掉"),
            (extract.cpu_products, r"R[579] \d{4}\w*", "壞掉"),
        ):
            for option in products(self.page):
                broken = re.sub(pattern, new, option.text)
                if broken != option.text and self.page.count(option.text) == 1:
                    yield option.text, broken
                    break

    def test_pages_are_untouched_when_most_rows_are_unreadable(self) -> None:
        self.save(self.page.replace("轉", "圈"))
        self.site.mkdir()
        (self.site / "ram.html").write_text("昨天的", encoding="utf-8")
        self.assertEqual(self.run_command("site", "-o", str(self.site)), 2)
        self.assertEqual([p.name for p in self.site.iterdir()], ["ram.html"])
        self.assertEqual((self.site / "ram.html").read_text(encoding="utf-8"), "昨天的")

    def test_pages_are_untouched_when_a_category_is_gone(self) -> None:
        self.save(self.page.replace("記憶體 RAM", "記憶模組"))
        self.assertEqual(self.run_command("site", "-o", str(self.site)), 2)
        self.assertFalse(self.site.exists())

    def test_site_recovers_the_day_after_a_broken_page(self) -> None:
        # 12-18 少了記憶體分類，12-19 硬碟全部看不懂，12-20 恢復正常
        self.save(self.page, "2026-12-17")
        self.save(self.page.replace("記憶體 RAM", "記憶模組"), "2026-12-18")
        self.save(self.page.replace("轉", "圈"), "2026-12-19")
        self.save(self.page, "2026-12-20")
        self.assertEqual(self.run_command("site", "-o", str(self.site)), 0)
        self.assertIn("走勢跳過 2026-12-18", self.output.getvalue())
        self.assertIn("走勢跳過 2026-12-19", self.output.getvalue())
        self.assertEqual(self.output.getvalue().count("走勢跳過"), 2)  # 那兩天沒壞的分類照樣用
        for name in ("index.html", "ssd.html", "ram.html"):
            days = {point[0] for d in self.shown(name) for point in d["h"]}
            self.assertFalse(days & {"2026-12-18", "2026-12-19", "2026-12-20"}, name)  # 價格沒變，走勢不能斷掉

    def test_other_lookups_still_run_when_a_drive_lookup_fails(self) -> None:
        self.save(self.page)
        with mock.patch.dict("os.environ", OPENAI_API_KEY="test"), \
                mock.patch.object(catalog, "update", side_effect=catalog.CatalogError("1 筆查不到規格：X")), \
                mock.patch.object(catalog, "update_ssd", return_value=2) as update_ssd, \
                mock.patch.object(catalog, "update_mb", return_value=1) as update_mb, \
                mock.patch.object(catalog, "update_cpu", return_value=1) as update_cpu:
            self.assertEqual(self.run_command("catalog"), 1)
        self.assertEqual((update_ssd.call_count, update_mb.call_count, update_cpu.call_count), (1, 1, 1))
        self.assertIn("新增 2 筆", self.output.getvalue())
        self.assertIn("1 筆查不到規格：X", self.output.getvalue())


if __name__ == "__main__":
    unittest.main()
