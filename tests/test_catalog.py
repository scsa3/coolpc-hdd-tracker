"""規格查詢的測試。不連網路、不需要 API key：把 catalog._post 換成假的回應。"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scraper import catalog, hdd, ssd

NAS = "3.5吋 SATA3 NAS碟"
IRONWOLF = hdd.parse_line(NAS, "Seagate 4TB【那嘶狼 PRO】256M/7200轉/5年保/3年 Rescue｛ST4000NT001｝, $8950 ◆ ★")
RED = hdd.parse_line(NAS, "WD 8TB【紅標Plus】256M/5640轉/3年保｛WD80EFPX｝, $14390 ◆ ★")
DESKTOP = "3.5吋 SATA3 傳統碟"
DT02 = hdd.parse_line(DESKTOP, "Toshiba 2TB (128M/5400轉/3年保)｛DT02ABA200｝裝機版, $5890 ◆ ★")
DT02_BUNDLE = hdd.parse_line(DESKTOP, "Toshiba 2TB (128M/5400轉/3年保)｛DT02ABA200｝裝機版【搭機價】, $4990 ◆ ★")

GOOD = {
    "found": True,
    "official_series": "IronWolf Pro",
    "capacity_tb": 4,
    "rpm": 7200,
    "cache_mb": 256,
    "recording": "CMR",
    "sources": ["https://www.seagate.com/products/nas-drives/ironwolf-pro-hard-drive/"],
    "notes": "",
}


def response(**changes) -> dict:
    """假的 Responses API 回應；changes 用來覆蓋 GOOD 裡的欄位。"""
    return {
        "status": "completed",
        "output": [
            {"type": "web_search_call", "status": "completed", "action": {"type": "search", "query": "ST4000NT001"}},
            {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": json.dumps(dict(GOOD, **changes))}]},
        ],
        "usage": {"input_tokens": 1000, "output_tokens": 100},
    }


class LookupTest(unittest.TestCase):
    def test_good_answer_is_returned_without_the_found_flag(self) -> None:
        with mock.patch.object(catalog, "_post", return_value=response()):
            spec = catalog.lookup(IRONWOLF)
        self.assertEqual((spec["model"], spec["brand"], spec["recording"]), ("ST4000NT001", "Seagate", "CMR"))
        self.assertEqual(spec["official_series"], "IronWolf Pro")
        self.assertNotIn("found", spec)

    def test_capacity_mismatch_fails_and_logs_the_response(self) -> None:
        with mock.patch.object(catalog, "_post", return_value=response(capacity_tb=8)):
            with self.assertRaises(catalog.CatalogError) as caught:
                catalog.lookup(IRONWOLF)
        message = str(caught.exception)
        self.assertIn("capacity_tb", message)
        self.assertIn("web_search_call", message)  # 完整回應有印出來

    def test_field_the_source_does_not_state_is_allowed(self) -> None:
        with mock.patch.object(catalog, "_post", return_value=response(cache_mb=None, recording=None)):
            spec = catalog.lookup(IRONWOLF)
        self.assertIsNone(spec["cache_mb"])

    def test_not_found_fails(self) -> None:
        with mock.patch.object(catalog, "_post", return_value=response(found=False)):
            with self.assertRaises(catalog.CatalogError):
                catalog.lookup(IRONWOLF)

    def test_no_sources_fails(self) -> None:
        with mock.patch.object(catalog, "_post", return_value=response(sources=[])):
            with self.assertRaises(catalog.CatalogError):
                catalog.lookup(IRONWOLF)

    def test_response_without_result_text_fails(self) -> None:
        with mock.patch.object(catalog, "_post", return_value={"status": "incomplete", "output": []}):
            with self.assertRaises(catalog.CatalogError):
                catalog.lookup(IRONWOLF)


class UpdateTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "data" / "products.json"

    def saved(self) -> dict:
        return json.loads(self.path.read_text(encoding="utf-8"))

    def test_new_model_is_written_to_the_file(self) -> None:
        with mock.patch.object(catalog, "_post", return_value=response()) as post:
            self.assertEqual(catalog.update([IRONWOLF], self.path), 1)
        self.assertEqual(post.call_count, 1)
        self.assertEqual(self.saved()["ST4000NT001"]["recording"], "CMR")

    def test_known_model_is_not_looked_up_again(self) -> None:
        with mock.patch.object(catalog, "_post", return_value=response()) as post:
            catalog.update([IRONWOLF], self.path)
            self.assertEqual(catalog.update([IRONWOLF], self.path), 0)
        self.assertEqual(post.call_count, 1)

    def test_bundle_price_variant_is_looked_up_once(self) -> None:
        answer = response(official_series="DT02", capacity_tb=2, rpm=5400, cache_mb=128)
        with mock.patch.object(catalog, "_post", return_value=answer) as post:
            self.assertEqual(catalog.update([DT02, DT02_BUNDLE], self.path), 1)
        self.assertEqual(post.call_count, 1)

    def test_limit_caps_the_number_of_lookups(self) -> None:
        with mock.patch.object(catalog, "_post", return_value=response()) as post:
            self.assertEqual(catalog.update([IRONWOLF, RED], self.path, limit=1), 1)
        self.assertEqual(post.call_count, 1)
        self.assertEqual(list(self.saved()), ["ST4000NT001"])

    def test_earlier_results_are_saved_when_a_later_lookup_fails(self) -> None:
        # 第二筆（WD 8TB）拿到的答案是 4TB，容量對不上
        with mock.patch.object(catalog, "_post", return_value=response()):
            with self.assertRaises(catalog.CatalogError):
                catalog.update([IRONWOLF, RED], self.path)
        self.assertEqual(list(self.saved()), ["ST4000NT001"])

    def test_failed_lookup_does_not_stop_the_next_one(self) -> None:
        # 第一筆（WD 8TB）容量對不上，第二筆照樣要查、要存
        with mock.patch.object(catalog, "_post", return_value=response()) as post:
            with self.assertRaises(catalog.CatalogError) as caught:
                catalog.update([RED, IRONWOLF], self.path)
        self.assertEqual(post.call_count, 2)
        self.assertEqual(list(self.saved()), ["ST4000NT001"])
        self.assertIn("WD80EFPX", str(caught.exception))
        self.assertNotIn("ST4000NT001", str(caught.exception))

    def test_offer_that_failed_parsing_is_skipped(self) -> None:
        broken = hdd.parse_line(NAS, "WD 4TB【紅標Plus】(128M/3年保)｛WD40EFPX｝, $6890")
        self.assertFalse(broken.ok)
        with mock.patch.object(catalog, "_post", return_value=response()) as post:
            self.assertEqual(catalog.update([broken, IRONWOLF], self.path), 1)
        self.assertEqual(post.call_count, 1)
        self.assertEqual(list(self.saved()), ["ST4000NT001"])

    def test_dropped_connection_counts_as_a_failed_lookup(self) -> None:
        with mock.patch.dict("os.environ", OPENAI_API_KEY="test"):
            for error in (TimeoutError("timed out"), ConnectionResetError()):
                with mock.patch("urllib.request.urlopen", side_effect=error):
                    with self.assertRaises(catalog.CatalogError):
                        catalog.update([IRONWOLF], self.path)


GEN4 = "M.2 PCIe 4.0 (Gen4) SSD固態硬碟"
P310 = ssd.parse_line(GEN4, "美光 Micron Crucial｛P310 2TB｝/Gen4 PCIe 4.0/讀7100/寫6000/3D QLC【五年保】, $8250 ◆ ★")
P310_HEATSINK = ssd.parse_line(GEN4, "美光 Micron Crucial｛P310 2TB｝含散熱片/Gen4/讀7100/寫6000/3D QLC【五年保】, $8550 ◆ ★")
SSD_GOOD = {"found": True, "official_name": "Crucial P310", "nand": "TLC", "dram": False, "tbw": 440,
            "sources": ["https://www.crucial.com/ssd/p310/ct2000p310ssd8"], "notes": ""}


def ssd_response(**changes) -> dict:
    answer = response()
    answer["output"][1]["content"][0]["text"] = json.dumps(dict(SSD_GOOD, **changes))
    return answer


class SsdCatalogTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "data" / "ssd_products.json"

    def test_heatsink_variant_is_looked_up_once_and_listing_is_left_alone(self) -> None:
        # AI 說 TLC、原價屋寫 QLC：照樣收下，原價屋解析出的欄位不被改動
        with mock.patch.object(catalog, "_post", return_value=ssd_response()) as post:
            self.assertEqual(catalog.update_ssd([P310, P310_HEATSINK], self.path), 1)
        self.assertEqual(post.call_count, 1)
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(saved["Crucial|P310|2000"]["nand"], "TLC")
        self.assertEqual(saved["Crucial|P310|2000"]["tbw"], 440)
        self.assertEqual(P310.nand, "QLC")

    def test_manual_entry_is_not_looked_up(self) -> None:
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps({"Crucial|P310|2000": {"by": "manual", "nand": None}}), encoding="utf-8")
        with mock.patch.object(catalog, "_post") as post:
            self.assertEqual(catalog.update_ssd([P310], self.path), 0)
        self.assertEqual(post.call_count, 0)

    def test_not_found_or_no_sources_fails(self) -> None:
        for bad in (ssd_response(found=False), ssd_response(sources=[])):
            with mock.patch.object(catalog, "_post", return_value=bad):
                with self.assertRaises(catalog.CatalogError) as caught:
                    catalog.update_ssd([P310], self.path)
            self.assertIn("Crucial|P310|2000", str(caught.exception))
        self.assertFalse(self.path.exists())


if __name__ == "__main__":
    unittest.main()
