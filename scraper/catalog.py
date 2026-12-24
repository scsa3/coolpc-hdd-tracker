"""產品規格表：遇到沒見過的型號，當場請 GPT 上網找原廠規格。

硬碟存在 data/products.json（以型號為鍵）；SSD 存在 data/ssd_products.json
（以「品牌|產品名|容量GB」為鍵）；主機板存在 data/mb_products.json（以 MbOffer.model 為鍵）；
CPU 存在 data/cpu_products.json（以 CpuOffer.model 為鍵）。
SSD、主機板、CPU 的規格表只放 AI 查到的資料，跟原價屋條目上寫的分開；
查不到的產品可以手動加一筆（by 填 "manual"），之後就不會再查。
主機板第一批 329 張、CPU 第一批 35 顆由 Claude 查原廠資料建好（by 是 "claude"），之後新上架的才由這裡查。

某一筆失敗（API 出錯、找不到、值不合理、跟原價屋條目對不上）時，把模型回傳的完整內容印出來，
繼續查下一筆，全部查完才丟 CatalogError，讓每日排程顯示失敗。每查到一筆就寫進檔案，
重跑時只會再查失敗的那幾筆，不會重複花錢。
"""
from __future__ import annotations

import http.client
import json
import os
import re
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path
from typing import Iterable, Optional

from .cpu import CpuOffer
from .hdd import HddOffer
from .mb import MbOffer
from .ssd import SsdOffer, unified

PATH = Path("data/products.json")
SSD_PATH = Path("data/ssd_products.json")
MB_PATH = Path("data/mb_products.json")
MB_FULL_PATH = Path("data/mb_full_specs.json")  # 第一批主機板的完整規格，不會自動更新
CPU_PATH = Path("data/cpu_products.json")
CPU_BENCH_PATH = Path("data/cpu_bench.json")  # CPU 跑分，不會自動更新
MB_CLOSED = ("GIGABYTE", "MSI")  # 官網擋自動查詢的主機板品牌：不查規格，網頁上也不顯示
API_URL = "https://api.openai.com/v1/responses"
MODEL = "gpt-6-luna"

# 這三欄原價屋條目上也有，拿來確認 AI 找到的是同一顆硬碟
CHECKED_FIELDS = ("capacity_tb", "rpm", "cache_mb")

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["found", "official_series", "capacity_tb", "rpm", "cache_mb", "recording", "sources", "notes"],
    "properties": {
        "found": {"type": "boolean", "description": "是否找到這個型號（或它所屬的同容量機種）的原廠資料"},
        "official_series": {"type": ["string", "null"], "description": "原廠系列名，例如 IronWolf Pro"},
        "capacity_tb": {"type": ["number", "null"]},
        "rpm": {"type": ["integer", "null"]},
        "cache_mb": {"type": ["integer", "null"]},
        "recording": {"type": ["string", "null"], "enum": ["CMR", "SMR", None]},
        "sources": {"type": "array", "items": {"type": "string"}, "description": "實際用到的網址"},
        "notes": {"type": "string", "description": "不確定或有出入的地方；沒有就留空字串"},
    },
}

PROMPT = """Find the official manufacturer specifications for this internal hard drive.

Brand: {brand}
Model number: {model}
Retail listing text (from a Taiwanese retailer): {raw_text}

Use the manufacturer's own website or datasheet whenever possible. The model number may carry a
regional or packaging suffix, so match the drive family and capacity. Set a field to null when no
source states it. Do not guess. recording is the recording technology: CMR (conventional) or SMR (shingled)."""


SSD_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["found", "official_name", "nand", "dram", "tbw", "sources", "notes"],
    "properties": {
        "found": {"type": "boolean", "description": "是否找到這個產品（這個容量）的資料"},
        "official_name": {"type": ["string", "null"], "description": "原廠產品全名，例如 Samsung 990 PRO"},
        "nand": {"type": ["string", "null"], "enum": ["TLC", "QLC", "MLC", "SLC", None]},
        "dram": {"type": ["boolean", "null"], "description": "true 有 DRAM 快取；false 無 DRAM（例如用 HMB）；沒有來源寫就是 null"},
        "tbw": {"type": ["integer", "null"], "description": "這個容量的寫入壽命，單位 TB"},
        "sources": {"type": "array", "items": {"type": "string"}, "description": "實際用到的網址"},
        "notes": {"type": "string", "description": "不確定或有出入的地方；沒有就留空字串"},
    },
}

SSD_PROMPT = """Find the specifications of this SSD.

Brand: {brand}
Product: {name}
Capacity: {capacity} GB
Interface: {interface}, form factor {form_factor}
Retail listing text (from a Taiwanese retailer): {raw_text}

Use the manufacturer's own website or datasheet first. Manufacturers often do not state the NAND type
or whether there is a DRAM cache; for those two fields a well-known review or SSD database may be used.
nand is the flash type (TLC/QLC/MLC/SLC). dram is true if the drive has its own DRAM cache, false if it
is DRAM-less (for example uses HMB). tbw is the rated endurance in terabytes written for this capacity.
Set a field to null when no source states it. Do not guess, and do not copy the retail listing text.
List every URL you relied on in sources and mention conflicting sources in notes."""


# 插槽寫成「PCIe 版本 x 通道數」。「4.0 x16/x4」是長度 x16、實際只跑 x4。
_M2 = ["%d.0 x%d" % (gen, lanes) for gen in (6, 5, 4, 3) for lanes in (4, 2, 1)] + ["SATA"]
_PCIE = ["%d.0 %s" % (gen, lanes) for gen in (6, 5, 4, 3, 2)
         for lanes in ("x16", "x16/x8", "x16/x4", "x16/x2", "x16/x1", "x8", "x8/x4", "x4", "x1")]
_REAR_USB = {
    "c_80g": "Type-C 80Gbps（Thunderbolt 5、USB4 80Gbps）",
    "c_40g": "Type-C 40Gbps（USB4、Thunderbolt 4）",
    "c_20g": "Type-C 20Gbps",
    "c_10g": "Type-C 10Gbps",
    "c_5g": "Type-C 5Gbps",
    "a_10g": "Type-A 10Gbps（USB 3.2 Gen 2）",
    "a_5g": "Type-A 5Gbps（USB 3.2 Gen 1）",
    "a_480m": "Type-A USB 2.0",
}

MB_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["found", "official_name", "chipset", "m2", "sata", "memory_slots", "memory_max_gb", "memory_speed", "pcie",
                 "rear_usb", "front_usb_c", "hdmi", "displayport", "vga", "dvi", "usb_c_video", "bluetooth",
                 "bios_flashback", "sources", "notes"],
    "properties": {
        "found": {"type": "boolean", "description": "是否找到這張主機板的資料"},
        "official_name": {"type": ["string", "null"], "description": "原廠產品全名，例如 PRO B850M-G"},
        "chipset": {"type": ["string", "null"], "description": "晶片組代號，只寫代號，例如 B850、X870E"},
        "m2": {"anyOf": [{"type": "array", "items": {"type": "string", "enum": _M2}}, {"type": "null"}],
               "description": "每個裝 SSD 的 M.2 插槽各一項，快的在前；沒有插槽是空的，查不到是 null"},
        "sata": {"type": ["integer", "null"], "description": "SATA 接頭數"},
        "memory_slots": {"type": ["integer", "null"], "description": "記憶體插槽數"},
        "memory_max_gb": {"type": ["integer", "null"], "description": "記憶體總容量上限，單位 GB"},
        "memory_speed": {"type": ["integer", "null"], "description": "原廠標示的最高記憶體速度（含超頻），單位 MT/s"},
        "pcie": {"anyOf": [{"type": "array", "items": {"type": "string", "enum": _PCIE}}, {"type": "null"}],
                 "description": "每條 PCIe 插槽各一項，照板子上由快到慢；沒有插槽是空的，查不到是 null"},
        "rear_usb": {
            "anyOf": [
                {
                    "type": "object",
                    "additionalProperties": False,
                    "required": list(_REAR_USB),
                    "properties": {name: {"type": "integer", "description": text} for name, text in _REAR_USB.items()},
                },
                {"type": "null"},
            ],
            "description": "後方面板各種 USB 孔的數量，沒有的是 0",
        },
        "front_usb_c": {"type": ["integer", "null"], "description": "機殼前方 Type-C 接頭的速度，單位 Gbps：5、10、20；沒有這個接頭是 0"},
        "hdmi": {"type": ["integer", "null"], "description": "後方 HDMI 孔數，沒有是 0"},
        "displayport": {"type": ["integer", "null"], "description": "後方 DisplayPort 孔數，沒有是 0；不含 Type-C"},
        "vga": {"type": ["integer", "null"], "description": "後方 VGA（D-Sub）孔數，沒有是 0"},
        "dvi": {"type": ["integer", "null"], "description": "後方 DVI 孔數，沒有是 0"},
        "usb_c_video": {"type": ["boolean", "null"], "description": "後方有沒有能接螢幕的 Type-C"},
        "bluetooth": {"type": ["string", "null"], "description": "藍牙版本，只寫數字，例如 5.4；沒有藍牙或沒寫版本是 null"},
        "bios_flashback": {"type": ["boolean", "null"], "description": "能不能不裝 CPU 就用隨身碟更新 BIOS"},
        "sources": {"type": "array", "items": {"type": "string"}, "description": "實際用到的網址"},
        "notes": {"type": "string", "description": "不確定或有出入的地方；沒有就留空字串"},
    },
}

MB_PROMPT = """Find the specifications of this desktop motherboard.

Brand: {brand}
Model: {name}
Chipset: {chipset}, socket {socket}, DDR{generation}
Retail listing text (from a Taiwanese retailer): {raw_text}

Use the manufacturer's own specification page, datasheet or manual first. Model names differ by a single
suffix (WIFI, II, MAX, D4, -CSM, ICE), and those are different boards: make sure the page is for exactly
this model. For an ASUS -CSM board use the -CSM page; if there is none, the page of the same name without
-CSM may be used, and say so in notes.

m2 lists the M.2 slots for SSDs only, one entry each; leave out the Key E slot for a Wi-Fi card.
pcie lists the expansion slots, one entry each. "4.0 x16/x4" is a slot of x16 length that runs at x4.
When speeds depend on the CPU, use the newest CPU generation the board supports.
rear_usb counts the physical ports on the rear I/O panel only. Manufacturers often list one total that also
includes internal headers for front-panel ports: never use such a total. Count from the rear panel / back
panel section. If you only have a mixed total, use null.
front_usb_c is the internal header for a Type-C port on the PC case: its speed in Gbps, 0 if there is none.
hdmi, displayport, vga and dvi are the numbers of output ports on the rear panel, 0 if there is none. An HDMI
connector inside the case for a small panel, or a DisplayPort input, does not count.
usb_c_video is true if a rear Type-C port can output video.
bios_flashback is true if the BIOS can be updated from a USB drive without a CPU installed (USB BIOS
FlashBack, Flash BIOS Button, Q-Flash Plus, BIOS Flashback).
Set a field to null when no source states it. Do not guess, and do not copy the retail listing text.
List every URL you relied on in sources and mention conflicting sources in notes."""


def _maybe(kind: str, description: str) -> dict:
    return {"type": [kind, "null"], "description": description}


def _texts(description: str) -> dict:
    return {"anyOf": [{"type": "array", "items": {"type": "string"}}, {"type": "null"}], "description": description}


def _table(value: dict, names, description: str) -> dict:
    """幾個固定名稱、各有一個值的小表。沒有的那一項是 null，存檔時拿掉。"""
    table = {"type": "object", "additionalProperties": False, "required": list(names), "properties": {name: value for name in names}}
    return {"anyOf": [table, {"type": "null"}], "description": description}


_STICKS = ("2x1R", "2x2R", "4x1R", "4x2R")
_CPU_USB = ("c_40g", "10g", "5g", "480m")
_CPU_TABLES = {  # 每個小表可以有哪些項目
    "memory": ("DDR5", "DDR4"),
    "memory_by_sticks": _STICKS,
    "usb": _CPU_USB,
    "codecs": ("encode", "decode"),
    "graphics_api": ("DirectX", "OpenGL", "OpenCL", "Vulkan"),
    "product_ids": ("box", "tray", "mpk"),
}
_INTEGER, _TEXT, _TEXTS = _maybe("integer", ""), _maybe("string", ""), _texts("")

CPU_SPECS = {
    "official_name": _maybe("string", "原廠產品全名，例如 AMD Ryzen 5 9600X"),
    "codename": _maybe("string", "開發代號，例如 Granite Ridge、Arrow Lake"),
    "architecture": _maybe("string", "核心架構，例如 Zen 5"),
    "process": _maybe("string", "製程，例如 TSMC 4nm、Intel 7"),
    "launch": _maybe("string", "上市日期，寫成 2024-08-08 或 2024 Q1"),
    "price_usd": {"anyOf": [{"type": "array", "items": {"type": "integer"}}, {"type": "null"}],
                  "description": "原廠建議售價（美元）：一個數字，或範圍的低、高兩個數字"},
    "cores": _maybe("integer", "總核心數"),
    "p_cores": _maybe("integer", "效能核心數；不分效能核心和效率核心的，跟總核心數一樣"),
    "e_cores": _maybe("integer", "效率核心數；不分的是 0"),
    "threads": _maybe("integer", "執行緒數"),
    "base_ghz": _maybe("number", "基本時脈（效能核心）"),
    "boost_ghz": _maybe("number", "最高時脈"),
    "p_boost_ghz": _maybe("number", "效能核心一般的最高時脈；跟最高時脈一樣，或原廠沒有分開寫，就是 null"),
    "e_base_ghz": _maybe("number", "效率核心基本時脈"),
    "e_boost_ghz": _maybe("number", "效率核心最高時脈"),
    "l1_kb": _maybe("integer", "L1 快取總量，單位 KB"),
    "l2_mb": _maybe("number", "L2 快取總量，單位 MB"),
    "l3_mb": _maybe("number", "L3 快取，單位 MB；Intel 寫的 Smart Cache 就是這個"),
    "tdp_w": _maybe("integer", "預設 TDP；Intel 是 Processor Base Power"),
    "max_power_w": _maybe("integer", "Intel 的 Maximum Turbo Power"),
    "ctdp_w": _maybe("string", "可調整的 TDP 範圍，例如 45-65"),
    "tjmax_c": _maybe("integer", "最高工作溫度，單位攝氏度"),
    "unlocked": _maybe("boolean", "能不能超頻（倍頻不鎖）"),
    "cooler": _maybe("string", "盒裝附的散熱器名稱；原廠寫沒有附就填空字串；原廠沒寫是 null"),
    "cooler_advice": _maybe("string", "原廠建議用哪種散熱器"),
    "thermal_spec": _maybe("string", "Intel 的散熱規格代號，例如 PCG 2020A"),
    "memory": _table(_INTEGER, _CPU_TABLES["memory"], "每種記憶體支援的最高速度，單位 MT/s"),
    "memory_by_sticks": _table(_INTEGER, _STICKS, "插幾條、單面或雙面時的最高速度，單位 MT/s"),
    "memory_max_gb": _maybe("integer", "記憶體總容量上限，單位 GB"),
    "memory_channels": _maybe("integer", "記憶體通道數"),
    "memory_module": _maybe("string", "記憶體種類，例如 UDIMM、RDIMM"),
    "memory_bandwidth": _maybe("number", "記憶體最大頻寬，單位 GB/s"),
    "ecc": _maybe("boolean", "支不支援 ECC 記憶體（要主機板也支援的也算 true）"),
    "pcie_version": _maybe("string", "最高的 PCIe 版本，例如 5.0"),
    "pcie_lanes": _maybe("integer", "PCIe 通道數；AMD 用可用的（usable）數字"),
    "pcie_config": _maybe("string", "通道的分法，例如 1x16+2x4, 2x8+2x4"),
    "usb": _table(_INTEGER, _CPU_USB, "CPU 直接提供的 USB 數量：USB4 40Gbps、10Gbps、5Gbps、USB 2.0"),
    "sata": _maybe("integer", "CPU 直接提供的 SATA 數量"),
    "thunderbolt": _maybe("boolean", "支不支援 Thunderbolt 4"),
    "igpu": _maybe("string", "內顯名稱；沒有內顯就填空字串"),
    "igpu_cores": _maybe("string", "內顯核心數，連單位一起寫，例如 2 CU、4 Xe 核心、24 EU"),
    "igpu_mhz": _maybe("integer", "內顯最高時脈，單位 MHz"),
    "display_outputs": _maybe("string", "支援的螢幕接頭，例如 DP 2.1, HDMI 2.1"),
    "displays": _maybe("integer", "最多接幾台螢幕"),
    "max_resolution": _maybe("string", "最高解析度，例如 7680 x 4320 @ 60Hz"),
    "codecs": _table(_TEXTS, _CPU_TABLES["codecs"], "硬體編碼、解碼支援的影片格式，例如 AV1、H.265"),
    "graphics_api": _table(_TEXT, _CPU_TABLES["graphics_api"], "支援的版本，只寫數字"),
    "npu_tops": _maybe("integer", "NPU 的運算能力，單位 TOPS"),
    "total_tops": _maybe("integer", "整顆 CPU 合計的 AI 運算能力，單位 TOPS"),
    "socket": _maybe("string", "腳位，例如 AM5、1851、1700、sTR5"),
    "chipsets": _texts("原廠列出的支援晶片組，每個只寫代號，例如 B850"),
    "size_mm": _maybe("string", "封裝尺寸，單位 mm，例如 45 x 37.5"),
    "features": _texts("原廠列出、這顆有的技術"),
    "missing_features": _texts("原廠明白寫 No 的技術"),
    "extensions": _texts("支援的指令集"),
    "os": _texts("原廠列出的作業系統"),
    "product_ids": _table(_TEXTS, _CPU_TABLES["product_ids"], "各種包裝的產品編號：box 盒裝、tray 散裝、mpk（Multipack，散裝含風扇）"),
}
CPU_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["found", *CPU_SPECS, "sources", "notes"],
    "properties": {
        "found": {"type": "boolean", "description": "是否找到這顆 CPU 的原廠資料"},
        **CPU_SPECS,
        "sources": {"type": "array", "items": {"type": "string"}, "description": "實際用到的網址"},
        "notes": {"type": "string", "description": "不確定或有出入的地方；沒有就留空字串"},
    },
}

CPU_PROMPT = """Find the official specifications of this desktop processor.

Brand: {brand}
Model: {name} (series: {series}, socket {socket})
Retail listing text (from a Taiwanese retailer): {raw_text}

Use the specification page on the manufacturer's own website (amd.com or intel.com). Model names differ by a
single suffix (F, K, X, X3D, G, Plus), and those are different processors: make sure the page is for exactly
this model. Record everything the page states, not a selection.

chipsets lists the chipsets the manufacturer says this processor works with. Do not infer them from the socket:
some processors do not work with every chipset of their socket. If the processor page has no such list, use the
manufacturer's own chipset compatibility table and say so in notes.
features holds the technologies the page says the processor has, missing_features those it explicitly answers
with No. cooler and igpu are an empty string only if the manufacturer says there is none.
Set a field to null when the manufacturer does not state it. Do not guess, and do not copy the retail listing
text. List every URL you relied on in sources and mention conflicting sources in notes."""


def _count(low: int, high: int):
    return lambda value: value is None or (type(value) is int and low <= value <= high)


def _each_in(allowed, most: int):
    return lambda value: value is None or (isinstance(value, list) and len(value) <= most and all(item in allowed for item in value))


def _rear_usb(value) -> bool:
    if value is None:
        return True
    return (isinstance(value, dict) and set(value) <= set(_REAR_USB)
            and all(type(count) is int and 0 <= count <= 12 for count in value.values()) and 1 <= sum(value.values()) <= 20)


def _number(low: float, high: float):
    return lambda value: value is None or (type(value) in (int, float) and low <= value <= high)


def _text(value) -> bool:
    return value is None or (isinstance(value, str) and len(value) <= 120 and not re.search(r"[<>\n]", value))


def _text_list(value) -> bool:
    return value is None or (isinstance(value, list) and len(value) <= 80 and all(item and _text(item) for item in value))


def _yes_no(value) -> bool:
    return value is None or isinstance(value, bool)


def _named(names, accepted):
    """小表：只能有列出的項目，每個值都要合理。"""
    return lambda value: value is None or (isinstance(value, dict) and set(value) <= set(names) and all(map(accepted, value.values())))


# 存檔前的檢查：這幾欄會顯示在公開的網頁上，只收這裡列的值；None 代表沒查到，也收。
# API 雖然已經要求照 SCHEMA 回答，這裡不靠它，自己再確認一次。
_URL_RE = re.compile(r'https?://[^\s<>"]+')
_CHIPSET_RE = re.compile(r"[A-Z]{1,3}\d{2,3}E?|PRO \d{3}")
ACCEPTED = {
    "recording": lambda value: value in SCHEMA["properties"]["recording"]["enum"],
    "nand": lambda value: value in SSD_SCHEMA["properties"]["nand"]["enum"],
    "dram": lambda value: value is None or isinstance(value, bool),
    "tbw": lambda value: value is None or (type(value) is int and 10 <= value <= 100_000),
    "m2": _each_in(_M2, 10),
    "sata": _count(0, 16),
    "memory_slots": _count(1, 16),
    "memory_max_gb": _count(8, 8192),
    "memory_speed": _count(1066, 20000),
    "pcie": _each_in(_PCIE, 10),
    "rear_usb": _rear_usb,
    "front_usb_c": lambda value: value is None or (type(value) is int and value in (0, 5, 10, 20, 40)),
    "hdmi": _count(0, 4),
    "displayport": _count(0, 4),
    "vga": _count(0, 2),
    "dvi": _count(0, 2),
    "usb_c_video": lambda value: value is None or isinstance(value, bool),
    "bluetooth": lambda value: value is None or (isinstance(value, str) and bool(re.fullmatch(r"\d\.\d", value))),
    "bios_flashback": lambda value: value is None or isinstance(value, bool),
    # CPU。「盒裝附的散熱器」和「內顯」是空字串代表原廠寫沒有
    **{name: _text for name in (
        "official_name", "codename", "architecture", "process", "launch", "ctdp_w", "cooler", "cooler_advice", "thermal_spec",
        "memory_module", "pcie_config", "igpu", "igpu_cores", "display_outputs", "max_resolution", "size_mm")},
    **{name: _yes_no for name in ("unlocked", "ecc", "thunderbolt")},
    **{name: _text_list for name in ("features", "missing_features", "extensions", "os")},
    "price_usd": lambda value: value is None or (
        isinstance(value, list) and 1 <= len(value) <= 2 and all(type(usd) is int and 20 <= usd <= 20000 for usd in value)),
    "cores": _count(1, 256),
    "p_cores": _count(0, 256),
    "e_cores": _count(0, 256),
    "threads": _count(1, 512),
    **{name: _number(0.5, 8) for name in ("base_ghz", "boost_ghz", "p_boost_ghz", "e_base_ghz", "e_boost_ghz")},
    "l1_kb": _count(32, 40000),
    "l2_mb": _number(0.5, 1024),
    "l3_mb": _number(1, 4096),
    "tdp_w": _count(5, 1000),
    "max_power_w": _count(5, 2000),
    "tjmax_c": _count(50, 150),
    "memory": _named(_CPU_TABLES["memory"], _count(1066, 20000)),
    "memory_by_sticks": _named(_STICKS, _count(1066, 20000)),
    "memory_channels": _count(1, 16),
    "memory_bandwidth": _number(10, 5000),
    "pcie_version": lambda value: value is None or (isinstance(value, str) and bool(re.fullmatch(r"[3-7]\.0", value))),
    "pcie_lanes": _count(1, 256),
    "usb": _named(_CPU_USB, _count(0, 16)),
    "igpu_mhz": _count(300, 5000),
    "displays": _count(1, 16),
    "codecs": _named(_CPU_TABLES["codecs"], _text_list),
    "graphics_api": _named(_CPU_TABLES["graphics_api"], _text),
    "npu_tops": _count(1, 1000),
    "total_tops": _count(1, 5000),
    "socket": lambda value: value is None or (isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z]*\d{1,4}", value))),
    "chipsets": lambda value: value is None or (
        isinstance(value, list) and len(value) <= 20 and all(isinstance(name, str) and _CHIPSET_RE.fullmatch(name) for name in value)),
    "product_ids": _named(_CPU_TABLES["product_ids"], _text_list),
    "sources": lambda value: isinstance(value, list) and all(isinstance(url, str) and _URL_RE.fullmatch(url) for url in value),
}


class CatalogError(RuntimeError):
    pass


def _post(body: dict) -> dict:
    request = urllib.request.Request(
        API_URL,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": "Bearer " + os.environ["OPENAI_API_KEY"],
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=300) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise CatalogError("OpenAI API 回傳 %d：%s" % (error.code, error.read().decode("utf-8", "replace")))
    except (OSError, http.client.HTTPException, ValueError) as error:  # 斷線、逾時、回應不完整
        raise CatalogError("連線 OpenAI API 失敗：%r" % error)


def lookup(offer: HddOffer) -> dict:
    """查一個型號的規格。回傳通過比對的規格；任何不對勁都丟 CatalogError。"""
    response = _post(
        {
            "model": MODEL,
            "reasoning": {"effort": "low"},
            "tools": [{"type": "web_search"}],
            "tool_choice": "required",
            "input": PROMPT.format(brand=offer.brand, model=offer.model, raw_text=offer.raw_text),
            "text": {"format": {"type": "json_schema", "name": "hdd_spec", "strict": True, "schema": SCHEMA}},
        }
    )

    spec, fail = _answer(response, SCHEMA, offer.model, offer.raw_text)
    for name in CHECKED_FIELDS:
        found, listed = spec[name], getattr(offer, name)
        if found is not None and found != listed:
            raise fail("%s 對不上：AI 找到 %s，原價屋條目是 %s" % (name, found, listed))

    print("  %s：%s／%s／%s" % (offer.model, spec["official_series"], spec["recording"], _usage(response)))
    del spec["found"]
    return dict(spec, brand=offer.brand, model=offer.model, checked=date.today().isoformat(), by=MODEL)


def lookup_ssd(offer: SsdOffer) -> dict:
    """查一個 SSD 產品（某個容量）的規格。AI 查到的顆粒跟原價屋寫的不同時照樣收下，網頁上兩個都顯示。"""
    response = _post(
        {
            "model": MODEL,
            "reasoning": {"effort": "low"},
            "tools": [{"type": "web_search"}],
            "tool_choice": "required",
            "input": SSD_PROMPT.format(
                brand=offer.brand, name=offer.name, capacity=offer.capacity_gb,
                interface=offer.interface, form_factor=offer.form_factor, raw_text=offer.raw_text,
            ),
            "text": {"format": {"type": "json_schema", "name": "ssd_spec", "strict": True, "schema": SSD_SCHEMA}},
        }
    )
    spec, _ = _answer(response, SSD_SCHEMA, offer.key, offer.raw_text)
    print("  %s：%s／DRAM %s／%s TBW／%s" % (offer.key, spec["nand"], spec["dram"], spec["tbw"], _usage(response)))
    del spec["found"]
    return dict(spec, checked=date.today().isoformat(), by=MODEL)


def lookup_mb(offer: MbOffer) -> dict:
    """查一張主機板的規格。晶片組和記憶體插槽數（原價屋有寫的話）要跟條目一樣，不一樣就是找錯張。"""
    response = _post(
        {
            "model": MODEL,
            "reasoning": {"effort": "low"},
            "tools": [{"type": "web_search"}],
            "tool_choice": "required",
            "input": MB_PROMPT.format(
                brand=offer.brand, name=offer.name, chipset=offer.chipset, socket=offer.socket,
                generation=offer.generation, raw_text=offer.raw_text,
            ),
            "text": {"format": {"type": "json_schema", "name": "motherboard_spec", "strict": True, "schema": MB_SCHEMA}},
        }
    )
    spec, fail = _answer(response, MB_SCHEMA, offer.model, offer.raw_text)
    chipset = spec["chipset"] and str(spec["chipset"]).upper().split()[-1]  # 有時會寫成「AMD B850」
    for name, found, listed in (("chipset", chipset, offer.chipset), ("memory_slots", spec["memory_slots"], offer.dimms)):
        if found is not None and listed is not None and found != listed:
            raise fail("%s 對不上：AI 找到 %s，原價屋條目是 %s" % (name, found, listed))
    if all(spec[name] is None for name in ("m2", "memory_slots", "rear_usb", "hdmi")):
        raise fail("要查的規格一項都沒有")  # 存下來的話，以後就不會再查了

    if spec["rear_usb"]:
        spec["rear_usb"] = {name: count for name, count in spec["rear_usb"].items() if count}
    print("  %s：M.2 %s／記憶體 %s 條／後方 USB %s／%s" % (
        offer.model, spec["m2"], spec["memory_slots"], spec["rear_usb"], _usage(response)))
    del spec["found"], spec["chipset"]
    return dict(spec, checked=date.today().isoformat(), by=MODEL)


def lookup_cpu(offer: CpuOffer) -> dict:
    """查一顆 CPU 的規格。核心數、執行緒數、腳位要跟條目一樣，不一樣就是找錯顆。時脈不比，原價屋寫的有時跟原廠不同。"""
    response = _post(
        {
            "model": MODEL,
            "reasoning": {"effort": "low"},
            "tools": [{"type": "web_search"}],
            "tool_choice": "required",
            "input": CPU_PROMPT.format(brand=offer.brand, name=offer.name, series=offer.series, socket=offer.socket, raw_text=offer.raw_text),
            "text": {"format": {"type": "json_schema", "name": "cpu_spec", "strict": True, "schema": CPU_SCHEMA}},
        }
    )
    spec, fail = _answer(response, CPU_SCHEMA, offer.model, offer.raw_text)
    socket = spec["socket"] and re.sub(r"^(?:FC)?LGA", "", spec["socket"])  # 有時會寫成「FCLGA1851」
    for name, found, listed in (("cores", spec["cores"], offer.cores), ("threads", spec["threads"], offer.threads), ("socket", socket, offer.socket)):
        if found is not None and listed is not None and found != listed:
            raise fail("%s 對不上：AI 找到 %s，原價屋條目是 %s" % (name, found, listed))
    if not spec["chipsets"] or all(spec[name] is None for name in ("cores", "l3_mb", "tdp_w")):
        raise fail("沒有支援的晶片組，或主要規格一項都沒有")  # 存下來的話，以後就不會再查了

    spec["socket"] = socket
    for name in _CPU_TABLES:
        if spec[name] is not None:
            # 小表裡沒查到的項目不存；0 留著，那是原廠寫沒有
            spec[name] = {item: value for item, value in spec[name].items() if value not in (None, "", [])} or None
    print("  %s：%s 核／L3 %s MB／%s W／晶片組 %s／%s" % (
        offer.model, spec["cores"], spec["l3_mb"], spec["tdp_w"], "、".join(spec["chipsets"]), _usage(response)))
    del spec["found"]
    return dict(spec, checked=date.today().isoformat(), by=MODEL)


def _answer(response: dict, schema: dict, label: str, raw_text: str):
    """從 API 回應取出結構化結果，確認每一欄都是合理的值；不對勁就丟出附上完整回應的 CatalogError。"""

    def fail(reason: str) -> CatalogError:
        return CatalogError(
            "%s 查詢失敗：%s\n原價屋條目：%s\nAPI 完整回應：\n%s"
            % (label, reason, raw_text, json.dumps(response, ensure_ascii=False, indent=2))
        )

    texts = [
        part["text"]
        for item in response.get("output", [])
        if item.get("type") == "message"
        for part in item.get("content", [])
        if part.get("type") == "output_text"
    ]
    if len(texts) != 1:
        raise fail("回應裡沒有恰好一段結果文字（status=%s）" % response.get("status"))
    try:
        spec = json.loads(texts[0])
    except ValueError:
        raise fail("結果不是合法的 JSON")
    if not isinstance(spec, dict) or not set(schema["required"]) <= spec.keys():
        raise fail("結果缺少欄位")
    if not spec["found"]:
        raise fail("AI 表示找不到")
    for name, accepted in ACCEPTED.items():
        if name in spec and not accepted(spec[name]):
            raise fail("%s 不是合理的值：%r" % (name, spec[name]))
    if not spec["sources"]:
        raise fail("沒有附來源網址")
    return spec, fail


def _usage(response: dict) -> str:
    usage = response.get("usage", {})
    searches = sum(1 for item in response.get("output", []) if item.get("type") == "web_search_call")
    return "搜尋 %d 次，輸入 %s、輸出 %s tokens" % (searches, usage.get("input_tokens"), usage.get("output_tokens"))


def update(offers: Iterable[HddOffer], path: Path = PATH, limit: Optional[int] = None) -> int:
    """幫還不在規格表裡的型號查規格。回傳這次新增了幾個型號。"""
    products = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    new = {}
    for offer in offers:
        if not offer.ok:
            continue  # 看不懂的品項由 parse --strict 回報
        if offer.model not in products:
            new.setdefault(offer.model, offer)  # 同型號的搭機價只查一次

    todo = list(new.values())[:limit]
    print("規格表已有 %d 個型號，新型號 %d 個，這次查 %d 個" % (len(products), len(new), len(todo)))
    return _run(todo, products, path, lambda offer: offer.model, lookup)


def update_ssd(offers: Iterable[SsdOffer], path: Path = SSD_PATH, limit: Optional[int] = None) -> int:
    """幫還不在 SSD 規格表裡的產品（品牌|產品名|容量）查規格。回傳這次新增了幾筆。"""
    products = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    known = {unified(key) for key in products}
    new = {}
    for offer in offers:
        if not offer.ok:
            continue  # 看不懂的品項由 parse --strict 回報
        if unified(offer.key) not in known:
            new.setdefault(unified(offer.key), offer)  # 有無散熱片、搭機價、寫法不同都算同一筆，只查一次

    todo = list(new.values())[:limit]
    print("SSD 規格表已有 %d 筆，新產品 %d 筆，這次查 %d 筆" % (len(products), len(new), len(todo)))
    return _run(todo, products, path, lambda offer: offer.key, lookup_ssd)


def update_mb(offers: Iterable[MbOffer], path: Path = MB_PATH, limit: Optional[int] = None) -> int:
    """幫還不在主機板規格表裡的型號查規格，MB_CLOSED 的品牌不查。回傳這次新增了幾筆。"""
    products = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    new = {}
    for offer in offers:
        if not offer.ok:
            continue  # 看不懂的品項由 parse --strict 回報
        if offer.model not in products and offer.brand not in MB_CLOSED:
            new.setdefault(offer.model, offer)  # 同型號的搭購價只查一次

    todo = list(new.values())[:limit]
    print("主機板規格表已有 %d 筆，新型號 %d 個，這次查 %d 個" % (len(products), len(new), len(todo)))
    return _run(todo, products, path, lambda offer: offer.model, lookup_mb)


def update_cpu(offers: Iterable[CpuOffer], path: Path = CPU_PATH, limit: Optional[int] = None) -> int:
    """幫還不在 CPU 規格表裡的型號查規格。回傳這次新增了幾筆。"""
    products = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    new = {}
    for offer in offers:
        if not offer.ok:
            continue  # 看不懂的品項由 parse --strict 回報
        if offer.model not in products:
            new.setdefault(offer.model, offer)  # 盒裝、散裝、任搭價是同一顆，只查一次

    todo = list(new.values())[:limit]
    print("CPU 規格表已有 %d 筆，新型號 %d 個，這次查 %d 個" % (len(products), len(new), len(todo)))
    return _run(todo, products, path, lambda offer: offer.model, lookup_cpu)


def _run(todo, products: dict, path: Path, key, find) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    failed = []
    for offer in todo:
        try:
            products[key(offer)] = find(offer)
        except CatalogError as error:
            print("  [失敗] %s\n%s" % (key(offer), error))
            failed.append(key(offer))
            continue
        # 每查到一筆就存檔：後面的失敗時，前面花錢查到的不會白費
        path.write_text(json.dumps(products, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if failed:
        raise CatalogError("%d 筆查不到規格：%s" % (len(failed), "、".join(failed)))
    return len(todo)
