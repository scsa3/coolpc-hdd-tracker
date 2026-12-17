"""產生網頁的測試。"""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

import scraper
from scraper import extract, fetch, hdd, site, ssd

FIXTURE = Path(__file__).parent / "fixtures" / "coolpc-2026-12-15.html.gz"


class SiteTest(unittest.TestCase):
    def test_page_embeds_every_offer_with_its_recording_type(self) -> None:
        offers = [hdd.parse_line(o.group, o.text) for o in extract.hdd_products(fetch.load_snapshot(FIXTURE))]
        html = site.hdd_page(offers, {"ST8000DM004": {"recording": "SMR"}}, "2026-12-15")

        data = json.loads(re.search(r"const DATA = (\[.*?\]);\n", html, re.S).group(1))
        self.assertEqual(len(data), 81)
        by_model = {d["m"]: d for d in data}
        self.assertEqual(by_model["ST8000DM004"]["rec"], "SMR")
        self.assertIsNone(by_model["WD80EAAZ"]["rec"])  # 規格表裡沒有的型號不會當掉
        self.assertEqual(by_model["ST8000DM004"]["p"], 10890)
        self.assertIn("原價屋 2026-12-15 的傳統內接硬碟報價", html)
        self.assertNotIn("{{DATE}}", html)
        self.assertNotIn("{{VERSION}}", html)
        self.assertIn(">v" + scraper.__version__ + "<", html)
        self.assertNotIn("/*DATA*/", html)
        self.assertNotIn("/*STYLE*/", html)
        self.assertNotIn("/*COMMON*/", html)

    def test_ssd_page(self) -> None:
        page = fetch.load_snapshot(FIXTURE)
        offers = [ssd.parse_line(o.group, o.text) for o in extract.ssd_products(page)]
        key = next(o.key for o in offers if o.name == "990 PRO")
        html = site.ssd_page(offers, {key: {"nand": "TLC", "dram": True, "tbw": 600, "sources": ["https://example.com"], "by": "test"}}, "2026-12-15")

        data = json.loads(re.search(r"const DATA = (\[.*?\]);\n", html, re.S).group(1))
        self.assertEqual(len(data), 146)
        with_ai = [d for d in data if d["ai"]]
        self.assertTrue(with_ai)
        self.assertEqual(with_ai[0]["ai"]["tbw"], 600)
        self.assertIsNone(next(d for d in data if d["n"] == "NV3")["ai"])  # 還沒查的就是 None
        self.assertIn("function start()", html)  # 共用程式有內嵌進去
        for placeholder in ("{{DATE}}", "{{VERSION}}", "/*DATA*/", "/*STYLE*/", "/*COMMON*/"):
            self.assertNotIn(placeholder, html)


if __name__ == "__main__":
    unittest.main()
