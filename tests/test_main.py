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

from scraper import __main__, catalog, extract, fetch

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

    def save(self, page: str) -> None:
        fetch.save_snapshot(page.encode("cp950", "replace"), self.root / "snapshots", "2026-12-15")

    def shown(self, name: str) -> list:
        html = (self.site / name).read_text(encoding="utf-8")
        return json.loads(re.search(r"const DATA = (\[.*?\]);\n", html, re.S).group(1))

    def test_unreadable_rows_are_left_out_and_reported(self) -> None:
        # 三類各弄壞一筆：硬碟沒寫轉速，SSD 和記憶體的容量寫錯
        page = self.page
        for old, new in self.broken_rows():
            self.assertEqual(page.count(old), 1, old)
            page = page.replace(old, new)
        self.save(page)

        self.assertEqual(self.run_command("parse", "--strict"), 1)  # 每日排程靠這個顯示失敗、寄信
        self.assertEqual(self.output.getvalue().count("[失敗]"), 3)
        self.assertEqual(self.run_command("site", "-o", str(self.site)), 0)
        self.assertIn("看不懂而沒列出 3 筆", self.output.getvalue())
        counts = [len(f(self.page)) for f in (extract.hdd_products, extract.ssd_products, extract.ram_products)]
        self.assertEqual([len(self.shown(n)) for n in ("index.html", "ssd.html", "ram.html")], [n - 1 for n in counts])
        self.assertTrue(all(d["p"] for n in ("index.html", "ssd.html", "ram.html") for d in self.shown(n)))

    def broken_rows(self):
        for products, pattern, new in (
            (extract.hdd_products, r"/\d+轉", ""),
            (extract.ssd_products, r"\d+(TB|GB?)", "壞掉"),
            (extract.ram_products, r"\d+GB?", "壞掉"),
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

    def test_ssd_lookups_still_run_when_a_drive_lookup_fails(self) -> None:
        self.save(self.page)
        with mock.patch.dict("os.environ", OPENAI_API_KEY="test"), \
                mock.patch.object(catalog, "update", side_effect=catalog.CatalogError("1 筆查不到規格：X")), \
                mock.patch.object(catalog, "update_ssd", return_value=2) as update_ssd:
            self.assertEqual(self.run_command("catalog"), 1)
        self.assertEqual(update_ssd.call_count, 1)
        self.assertIn("新增 2 筆", self.output.getvalue())
        self.assertIn("1 筆查不到規格：X", self.output.getvalue())


if __name__ == "__main__":
    unittest.main()
