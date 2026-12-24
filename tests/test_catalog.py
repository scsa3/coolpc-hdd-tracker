"""規格查詢的測試。不連網路、不需要 API key：把 catalog._post 換成假的回應。"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scraper import catalog, cpu, extract, fetch, hdd, mb, ssd

ROOT = Path(__file__).parent.parent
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

    def test_only_known_values_are_accepted(self) -> None:
        # 會顯示在網頁上的欄位，值不在清單裡就不收
        for bad in ({"recording": "<img src=x onerror=alert(1)>"}, {"recording": "cmr"}, {"sources": ["javascript:alert(1)"]},
                    {"sources": ["https://a.example/", "原廠規格書"]}, {"sources": "https://a.example/"}):
            with mock.patch.object(catalog, "_post", return_value=response(**bad)):
                with self.assertRaises(catalog.CatalogError, msg=bad) as caught:
                    catalog.lookup(IRONWOLF)
            self.assertIn("不是合理的值", str(caught.exception))

    def test_answer_with_missing_fields_fails(self) -> None:
        for text in ('{"found": true}', "[]", "null"):
            answer = response()
            answer["output"][1]["content"][0]["text"] = text
            with mock.patch.object(catalog, "_post", return_value=answer):
                with self.assertRaises(catalog.CatalogError, msg=text):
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

    def test_same_product_written_differently_is_looked_up_once(self) -> None:
        def offer(name: str) -> ssd.SsdOffer:
            return ssd.parse_line(GEN4, "三星 Samsung｛%s 2TB｝/Gen4 PCIe 4.0/讀7100/寫6000/TLC【五年保】, $8250 ◆ ★" % name)

        spaced, joined, lower, other = offer("9100 PRO"), offer("9100PRO"), offer("9100 Pro"), offer("990 PRO")
        self.assertNotEqual(spaced.key, joined.key)
        with mock.patch.object(catalog, "_post", return_value=ssd_response()) as post:
            self.assertEqual(catalog.update_ssd([spaced, joined], self.path), 1)  # 同一天兩種寫法
            self.assertEqual(catalog.update_ssd([joined, lower], self.path), 0)  # 之後換了寫法
            self.assertEqual(post.call_count, 1)
            self.assertEqual(catalog.update_ssd([other], self.path), 1)  # 不同產品還是要查

    def test_saved_ssd_specs_have_one_entry_per_product(self) -> None:
        keys = json.loads((ROOT / catalog.SSD_PATH).read_text(encoding="utf-8"))
        self.assertEqual(len({ssd.unified(key) for key in keys}), len(keys))

    def test_manual_entry_is_not_looked_up(self) -> None:
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps({"Crucial|P310|2000": {"by": "manual", "nand": None}}), encoding="utf-8")
        with mock.patch.object(catalog, "_post") as post:
            self.assertEqual(catalog.update_ssd([P310], self.path), 0)
        self.assertEqual(post.call_count, 0)

    def test_only_known_values_are_accepted(self) -> None:
        good = [{"nand": None}, {"nand": "SLC"}, {"dram": None}, {"dram": True}, {"tbw": None}, {"tbw": 10}, {"tbw": 100000}]
        bad = [{"nand": "3D TLC"}, {"nand": ["TLC"]}, {"dram": "<b>"}, {"dram": 1}, {"tbw": "440"}, {"tbw": True}, {"tbw": 0},
               {"tbw": 9}, {"tbw": 100001}, {"tbw": 440.5}, {"sources": ['https://a.example/" onclick="alert(1)']}]
        for changes in good:
            with mock.patch.object(catalog, "_post", return_value=ssd_response(**changes)):
                self.assertEqual(dict(catalog.lookup_ssd(P310), **changes), catalog.lookup_ssd(P310))
        for changes in bad:
            with mock.patch.object(catalog, "_post", return_value=ssd_response(**changes)):
                with self.assertRaises(catalog.CatalogError, msg=changes):
                    catalog.update_ssd([P310], self.path)
        self.assertFalse(self.path.exists())  # 不合理的一筆都沒有存下來

    def test_saved_specs_would_all_be_accepted(self) -> None:
        for path in (catalog.PATH, catalog.SSD_PATH, catalog.MB_PATH, catalog.CPU_PATH):
            for key, spec in json.loads((ROOT / path).read_text(encoding="utf-8")).items():
                for name, accepted in catalog.ACCEPTED.items():
                    if name in spec and spec.get("by") != "manual":  # 手動加的由人負責
                        self.assertTrue(accepted(spec[name]), (key, name, spec[name]))

    def test_not_found_or_no_sources_fails(self) -> None:
        for bad in (ssd_response(found=False), ssd_response(sources=[])):
            with mock.patch.object(catalog, "_post", return_value=bad):
                with self.assertRaises(catalog.CatalogError) as caught:
                    catalog.update_ssd([P310], self.path)
            self.assertIn("Crucial|P310|2000", str(caught.exception))
        self.assertFalse(self.path.exists())


AM5 = "AMD B850 ( AM5腳位 / DDR5 )"
B850M_X = mb.parse_line(AM5, "｛華擎 B850M-X｝M-ATX/5G/註四年/2DIMM/7+2+1相, $3790 ◆ ★")
B850M_X_BUNDLE = mb.parse_line(AM5, "【搭機價】｛華擎 B850M-X｝M-ATX/5G/註四年/2DIMM/7+2+1相, $3590 ◆ ★")

# 模擬 AI 查到的規格
MB_GOOD = {
    "found": True, "official_name": "B850M-X", "chipset": "B850", "m2": ["5.0 x4", "4.0 x4"], "sata": 4,
    "memory_slots": 2, "memory_max_gb": 128, "memory_speed": 8200, "pcie": ["5.0 x16", "3.0 x1"],
    "rear_usb": {"c_80g": 0, "c_40g": 0, "c_20g": 0, "c_10g": 1, "c_5g": 0, "a_10g": 1, "a_5g": 0, "a_480m": 4},
    "front_usb_c": 5, "hdmi": 1, "displayport": 1, "vga": 0, "dvi": 0, "usb_c_video": False,
    "bluetooth": None, "bios_flashback": True,
    "sources": ["https://www.msi.com/Motherboard/PRO-B850M-G/Specification"], "notes": "",
}


def mb_response(**changes) -> dict:
    good = response()
    good["output"][1]["content"][0]["text"] = json.dumps(dict(MB_GOOD, **changes))
    return good


class MbCatalogTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "data" / "mb_products.json"

    def test_same_board_is_looked_up_once(self) -> None:
        self.assertEqual((B850M_X.chipset, B850M_X.dimms, B850M_X_BUNDLE.variant), ("B850", 2, "bundle"))
        with mock.patch.object(catalog, "_post", return_value=mb_response()) as post:
            self.assertEqual(catalog.update_mb([B850M_X, B850M_X_BUNDLE], self.path), 1)
            self.assertEqual(catalog.update_mb([B850M_X], self.path), 0)
        self.assertEqual(post.call_count, 1)
        self.assertIn("B850M-X", post.call_args[0][0]["input"])
        saved = json.loads(self.path.read_text(encoding="utf-8"))["ASRock|B850MX"]
        self.assertEqual((saved["m2"], saved["usb_c_video"]), (["5.0 x4", "4.0 x4"], False))
        self.assertEqual(saved["rear_usb"], {"c_10g": 1, "a_10g": 1, "a_480m": 4})  # 沒有的種類不存

    def test_brands_whose_site_blocks_robots_are_not_looked_up(self) -> None:
        boards = [mb.parse_line(AM5, "｛%s B850M-X｝M-ATX/5G/註四年/2DIMM/7+2+1相, $3790 ◆ ★" % brand) for brand in ("技嘉", "微星")]
        with mock.patch.object(catalog, "_post") as post:
            self.assertEqual(catalog.update_mb(boards, self.path), 0)
        post.assert_not_called()

    def test_wrong_board_is_rejected(self) -> None:
        for changes in ({"chipset": "B850E"}, {"chipset": "AMD X870"}, {"memory_slots": 4}, {"found": False}, {"sources": []},
                        {"m2": None, "memory_slots": None, "rear_usb": None, "hdmi": None}):
            with mock.patch.object(catalog, "_post", return_value=mb_response(**changes)):
                with self.assertRaises(catalog.CatalogError, msg=changes):
                    catalog.update_mb([B850M_X], self.path)
        self.assertFalse(self.path.exists())
        with mock.patch.object(catalog, "_post", return_value=mb_response(chipset="AMD B850", rear_usb=None)):
            self.assertEqual(catalog.update_mb([B850M_X], self.path), 1)  # 只有一項沒查到，其他照收

    def test_first_batch_matches_the_shop_listings(self) -> None:
        saved = json.loads((ROOT / catalog.MB_PATH).read_text(encoding="utf-8"))
        fields = set(catalog.MB_SCHEMA["required"]) - {"found", "chipset"}
        for key, spec in saved.items():
            self.assertEqual(fields - spec.keys(), set(), key)
        page = fetch.load_snapshot(ROOT / "snapshots/2026/2026-12-22.html.gz")
        offers = mb.single_boards(mb.parse_line(o.group, o.text) for o in extract.mb_products(page))
        self.assertGreater(len(offers), 300)
        for offer in offers:
            self.assertIn(offer.model, saved)  # 少一張，每日排程就會花錢再查
            if offer.dimms:
                self.assertEqual(saved[offer.model]["memory_slots"], offer.dimms, offer.raw_text)

    def test_only_sensible_counts_are_accepted(self) -> None:
        for changes in ({"m2": ["PCIe 5.0"]}, {"m2": 2}, {"m2": ["5.0 x4"] * 11}, {"pcie": ["<b>"]}, {"sata": True}, {"sata": -1},
                        {"rear_usb": {"a_10g": 13}}, {"rear_usb": {"a_10g": 0}}, {"rear_usb": {"<b>": 1}}, {"rear_usb": 5},
                        {"front_usb_c": 3}, {"front_usb_c": True}, {"hdmi": 1.0}, {"displayport": "<b>"}, {"vga": 3},
                        {"memory_speed": 82}, {"memory_max_gb": "128"}, {"bluetooth": "<b>"}, {"usb_c_video": 1}, {"bios_flashback": "yes"}):
            with mock.patch.object(catalog, "_post", return_value=mb_response(**changes)):
                with self.assertRaises(catalog.CatalogError, msg=changes):
                    catalog.lookup_mb(B850M_X)


RYZEN9 = "AMD Ryzen 9000 / AM5腳位"
R9600X = cpu.parse_line(RYZEN9, "AMD R5 9600X代理盒裝【6核/12緒】3.9G(↑5.4G)65W/具RDNA內顯, $6450 ★ 熱賣")
R9600X_BUNDLE = cpu.parse_line(RYZEN9, "｛AMD R5 9600X｝代理盒裝【6核/12緒】3.9G(↑5.4G)65W /帶內顯~任搭價~, $6250 ◆ ★")

# 原廠規格頁的內容（AMD Ryzen 5 9600X），沒列出來的欄位是 None
CPU_GOOD = {
    **dict.fromkeys(catalog.CPU_SPECS), "found": True, "official_name": "AMD Ryzen 5 9600X", "cores": 6, "threads": 12,
    "base_ghz": 3.9, "boost_ghz": 5.4, "l3_mb": 32, "tdp_w": 65, "socket": "AM5", "chipsets": ["B850", "X870E"], "cooler": "",
    "memory": {"DDR5": 5600, "DDR4": None}, "usb": {"c_40g": None, "10g": 4, "5g": 0, "480m": 1},
    "product_ids": {"box": ["100-100001405WOF"], "tray": [], "mpk": None}, "graphics_api": dict.fromkeys(("DirectX", "OpenGL", "OpenCL", "Vulkan")),
    "sources": ["https://www.amd.com/en/products/processors/desktops/ryzen/9000-series/amd-ryzen-5-9600x.html"], "notes": "",
}


def cpu_response(**changes) -> dict:
    good = response()
    good["output"][1]["content"][0]["text"] = json.dumps(dict(CPU_GOOD, **changes))
    return good


class CpuCatalogTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "data" / "cpu_products.json"

    def test_same_cpu_is_looked_up_once(self) -> None:
        self.assertEqual((R9600X.socket, R9600X.cores, R9600X_BUNDLE.variant), ("AM5", 6, "bundle"))
        with mock.patch.object(catalog, "_post", return_value=cpu_response()) as post:
            self.assertEqual(catalog.update_cpu([R9600X, R9600X_BUNDLE], self.path), 1)
            self.assertEqual(catalog.update_cpu([R9600X], self.path), 0)
        self.assertEqual(post.call_count, 1)
        saved = json.loads(self.path.read_text(encoding="utf-8"))["AMD|R59600X"]
        self.assertEqual((saved["memory"], saved["usb"], saved["graphics_api"]), ({"DDR5": 5600}, {"10g": 4, "5g": 0, "480m": 1}, None))
        self.assertEqual((saved["product_ids"], saved["cooler"], saved["igpu"]), ({"box": ["100-100001405WOF"]}, "", None))
        self.assertNotIn("found", saved)

    def test_wrong_cpu_is_rejected(self) -> None:
        for changes in ({"cores": 8}, {"threads": 6}, {"socket": "AM4"}, {"chipsets": None}, {"chipsets": []}, {"found": False}, {"sources": []},
                        {"cores": None, "l3_mb": None, "tdp_w": None}):
            with mock.patch.object(catalog, "_post", return_value=cpu_response(**changes)):
                with self.assertRaises(catalog.CatalogError, msg=changes):
                    catalog.update_cpu([R9600X], self.path)
        self.assertFalse(self.path.exists())
        with mock.patch.object(catalog, "_post", return_value=cpu_response(boost_ghz=5.5)):
            self.assertEqual(catalog.lookup_cpu(R9600X)["boost_ghz"], 5.5)  # 時脈照原廠的，原價屋有時寫得不一樣

    def test_intel_socket_prefix_is_accepted(self) -> None:
        offer = cpu.parse_line("Intel Core Ultra 200S / 1851腳位", "Intel Core Ultra 5 225【10核】3.3G(↑4.9G) /20M /帶內顯【代理盒裝】, $5600 ★")
        with mock.patch.object(catalog, "_post", return_value=cpu_response(socket="FCLGA1851", cores=10, threads=10, chipsets=["Z890"])):
            self.assertEqual(catalog.lookup_cpu(offer)["socket"], "1851")

    def test_first_batch_matches_the_shop_listings(self) -> None:
        saved = json.loads((ROOT / catalog.CPU_PATH).read_text(encoding="utf-8"))
        for key, spec in saved.items():
            self.assertEqual(set(catalog.CPU_SPECS) - spec.keys(), set(), key)
            self.assertTrue(spec["chipsets"], key)
        for day in ("2026-12-15", "2026-12-23"):
            page = fetch.load_snapshot(ROOT / "snapshots/2026" / (day + ".html.gz"))
            offers = cpu.single_cpus(cpu.parse_line(o.group, o.text) for o in extract.cpu_products(page))
            self.assertGreater(len(offers), 30)
            for offer in offers:
                self.assertIn(offer.model, saved)  # 少一顆，每日排程就會花錢再查
                spec = saved[offer.model]
                for shop, name in ((offer.cores, "cores"), (offer.threads, "threads"), (offer.base_ghz, "base_ghz"), (offer.cache_mb, "l3_mb"),
                                   (offer.tdp_w, "tdp_w"), (offer.socket, "socket")):
                    if shop is not None:
                        self.assertEqual(spec[name], shop, offer.raw_text)
                if offer.boost_ghz and offer.name != "Core Ultra 7 270K Plus":  # 這顆原價屋寫 5.4，Intel 寫 5.5
                    self.assertEqual(spec["boost_ghz"], offer.boost_ghz, offer.raw_text)

    def test_every_saved_row_has_its_original_text(self) -> None:
        saved = json.loads((ROOT / catalog.CPU_PATH).read_text(encoding="utf-8"))
        full = json.loads((ROOT / "data/cpu_full_specs.json").read_text(encoding="utf-8"))
        first = {key for key, spec in saved.items() if spec["by"] == "claude"}
        self.assertEqual(first, full.keys())
        self.assertTrue(all(len(entry["rows"]) >= 27 for entry in full.values()))

    def test_only_sensible_values_are_accepted(self) -> None:
        for changes in ({"cores": 0}, {"cores": True}, {"boost_ghz": 54}, {"boost_ghz": "5.4"}, {"l3_mb": 0}, {"tdp_w": 5000}, {"price_usd": [1]},
                        {"price_usd": 279}, {"unlocked": "yes"}, {"cooler": "<b>"}, {"memory": {"DDR6": 9000}}, {"memory": {"DDR5": 56}},
                        {"usb": {"10g": 99}}, {"pcie_version": "PCIe 5.0"}, {"chipsets": ["AMD B850"]}, {"chipsets": "B850"}, {"chipsets": ["<b>"]},
                        {"features": ["<img src=x>"]}, {"features": "SMT"}, {"codecs": {"encode": "AV1"}}, {"socket": "Socket AM5"},
                        {"official_name": "x" * 200}, {"igpu_mhz": 2.2}, {"product_ids": {"box": [""]}}):
            with mock.patch.object(catalog, "_post", return_value=cpu_response(**changes)):
                with self.assertRaises(catalog.CatalogError, msg=changes):
                    catalog.lookup_cpu(R9600X)


if __name__ == "__main__":
    unittest.main()
