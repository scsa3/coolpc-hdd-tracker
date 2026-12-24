"""把當天的報價和規格表合起來，產生單一檔案的比價網頁。

網頁的檔案在 scraper/web/：hdd.html、ssd.html、ram.html、mb.html、cpu.html、history.html 是各頁的版面與欄位，
style.css、common.js 是每一頁共用的樣式和篩選程式，trend.css、trend.js 是主機板頁、CPU 頁以外共用的
走勢圖，compare.css、compare.js 是主機板頁和 CPU 頁共用的詳細規格和勾選比較，
hdd.js 是硬碟頁和歷史價格頁共用的硬碟規格顯示，產生時直接內嵌進每一頁。
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Union

from . import __version__
from .catalog import CPU_SPECS, MB_CLOSED
from .cpu import CpuOffer
from .hdd import HddOffer
from .history import Key, Point
from .mb import MbOffer
from .mb_detail import detail
from .ram import RamOffer
from .ssd import SsdOffer, unified

WEB = Path(__file__).with_name("web")
BASE = {"/*STYLE*/": "style.css", "/*COMMON*/": "common.js"}
COMPARE = {**BASE, "/*COMPARE_STYLE*/": "compare.css", "/*COMPARE*/": "compare.js"}
SHARED = {**BASE, "/*TREND_STYLE*/": "trend.css", "/*TREND*/": "trend.js"}
HDD = {**SHARED, "/*HDD*/": "hdd.js"}


def hdd_page(offers: Iterable[HddOffer], products: dict, series: Dict[Key, List[Point]], day: str) -> str:
    """硬碟頁。day 是報價日期（YYYY-MM-DD）；products 是 data/products.json 的內容；
    series 是到 day 為止的價格變化（history.changes 的結果），用來畫走勢圖。"""
    data = [
        {
            "b": o.brand, "m": o.model, "c": o.capacity_tb,
            "sr": o.series_raw, "s": o.series, "u": o.usage,
            "ca": o.cache_mb, "r": o.rpm, "w": o.warranty_years, "re": o.rescue_years,
            "p": o.price, "lp": o.list_price, "v": o.variant, "f": o.flags,
            "rec": products.get(o.model, {}).get("recording"),
            "h": _points(series, o),
        }
        for o in offers
    ]
    return _fill("hdd.html", data, day, HDD)


def history_page(series: Dict[Key, List[Point]], latest: Dict[Key, HddOffer], day: str) -> str:
    """歷史價格頁：到 day 為止出現過的每個型號，包含已經下架的。latest 是 history.latest 的結果。

    只放一般售價，不放搭機價：這一頁是看一顆硬碟漲還是跌，兩個價格都放會讓同一顆出現兩次。
    """
    data = [
        {
            "b": o.brand, "m": model, "c": o.capacity_tb,
            "sr": o.series_raw, "s": o.series, "u": o.usage,
            "h": _rows(series[model, variant]),
        }
        for (model, variant), o in sorted(latest.items())
        if variant != "bundle"
    ]
    return _fill("history.html", data, day, HDD)


def _rows(points: List[Point]) -> list:
    return [[p.day, p.price, 1] if p.sale_unknown else [p.day, p.price] for p in points]


def _points(series: Dict[Key, List[Point]], offer: Union[HddOffer, SsdOffer, RamOffer]) -> Optional[list]:
    """這個品項的價格變化。同一型號同時掛兩個價格時，選最後價格等於現在售價的那一條；都對不上就不畫。"""
    for variant in (offer.variant, "bundle"):
        points = series.get((offer.model, variant))
        if points and points[-1].price == offer.price:
            return _rows(points)
    return None


def ssd_page(offers: Iterable[SsdOffer], specs: dict, series: Dict[Key, List[Point]], day: str) -> str:
    """SSD 頁。specs 是 data/ssd_products.json 的內容（AI 查到的規格），
    放在每筆的 "ai" 欄，跟原價屋條目解析出的欄位分開。"""
    specs = {unified(key): spec for key, spec in specs.items()}  # 店家換了寫法也找得到
    data = [
        {
            "b": o.brand, "n": o.name, "c": o.capacity_gb, "i": o.interface, "ff": o.form_factor,
            "rd": o.read_mb, "wr": o.write_mb, "nd": o.nand, "dr": o.dram, "hs": o.heatsink,
            "w": o.warranty_years, "p": o.price, "lp": o.list_price, "v": o.variant, "f": o.flags,
            "x": o.raw_text.rsplit(", $", 1)[0],  # 搜尋用：條目原文（含中文品牌名）
            "ai": _ai(specs.get(unified(o.key))),
            "h": _points(series, o),
        }
        for o in offers
    ]
    return _fill("ssd.html", data, day)


def ram_page(offers: Iterable[RamOffer], series: Dict[Key, List[Point]], day: str) -> str:
    """記憶體頁。規格全部來自原價屋條目，沒有上網查的資料。"""
    data = [
        {
            "b": o.brand, "s": o.series, "pn": o.part, "u": o.use, "g": o.generation, "e": o.ecc,
            "c": o.capacity_gb, "k": o.sticks, "sp": o.speed, "cl": o.cl, "co": o.color, "rgb": o.rgb, "ch": o.chips,
            "p": o.price, "lp": o.list_price, "v": o.variant, "f": o.flags,
            "x": o.raw_text.rsplit(", $", 1)[0],  # 搜尋用：條目原文（含中文品牌名和系列名）
            "h": _points(series, o),
        }
        for o in offers
    ]
    return _fill("ram.html", data, day)


def mb_page(offers: Iterable[MbOffer], specs: dict, full: dict, day: str) -> str:
    """主機板頁，沒有走勢圖。offers 不含合購組合（mb.single_boards）。specs 是 data/mb_products.json 的內容
    （AI 查到的規格），放在每筆的 "ai" 欄，跟原價屋條目解析出的欄位分開。full 是 data/mb_full_specs.json 的內容
    （第一批主機板的完整規格），整理過放在 "fu" 欄，只有點開詳細規格和比較時才看得到。

    官網擋自動查詢的品牌（catalog.MB_CLOSED）兩份都不放，"cl" 是 True，網頁上只說明原因。"""
    data = [
        {
            "b": o.brand, "m": o.name, "pf": o.platform, "so": o.socket, "cs": o.chipset, "g": o.generation,
            "ff": o.form_factor, "lan": [int(s) if s == int(s) else s for s in o.lan], "wf": o.wifi,
            "ph": o.phases, "di": o.dimms, "w": o.warranty_years, "wr": o.warranty_register, "bd": o.bundle_discount,
            "p": o.price, "lp": o.list_price, "v": o.variant, "f": o.flags,
            "x": o.raw_text.rsplit(", $", 1)[0],  # 搜尋用：條目原文（含中文品牌名和「背插」「白」這類說明）
            "cl": o.brand in MB_CLOSED,
            "ai": None if o.brand in MB_CLOSED else _mb_ai(specs.get(o.model)),
            "fu": None if o.brand in MB_CLOSED else detail(full.get(o.model)),
        }
        for o in offers
    ]
    return _fill("mb.html", data, day, COMPARE)


def cpu_page(offers: Iterable[CpuOffer], specs: dict, bench: dict, boards: Iterable[MbOffer], day: str) -> str:
    """CPU 頁，沒有走勢圖。offers 不含主機板、套餐（cpu.single_cpus）。specs 是 data/cpu_products.json 的內容
    （AI 查到的規格），放在每筆的 "ai" 欄。bench 是 data/cpu_bench.json 的跑分："cb" 欄是 Cinebench（s 單核、m 多核、q 來源網址），
    "bn" 欄是 Blender（s 分數、n 測試次數、q Blender 用的名稱）。
    boards 是當天的主機板，用來列出可以搭的（"mb" 欄）。"""
    boards = list(boards)
    data = [
        {
            "b": o.brand, "m": o.name, "se": o.series, "so": o.socket, "co": o.cores, "th": o.threads,
            "lo": o.base_ghz, "hi": o.boost_ghz, "ca": o.cache_mb, "td": o.tdp_w, "ig": o.igpu, "np": o.npu,
            "fan": o.fan, "pk": o.package, "cd": o.coin_discount, "bd": o.bundle_discount,
            "p": o.price, "lp": o.list_price, "v": o.variant, "f": o.flags,
            "x": o.raw_text.rsplit(", $", 1)[0],  # 搜尋用：條目原文
            "ai": _cpu_ai(specs.get(o.model)),
            "cb": _score(bench, "cinebench", o.model, s="single", m="multi", q="page"),
            "bn": _score(bench, "blender", o.model, s="score", n="runs", q="name"),
            "mb": _matching_boards(o, specs.get(o.model), boards),
        }
        for o in offers
    ]
    return _fill("cpu.html", data, day, COMPARE)


def _score(bench: dict, test: str, model: str, **fields: str) -> Optional[dict]:
    found = bench.get(test, {}).get("scores", {}).get(model)
    return found and {short: found[name] for short, name in fields.items()}


def _matching_boards(offer: CpuOffer, spec: Optional[dict], boards: List[MbOffer]) -> Optional[dict]:
    """這顆 CPU 可以搭、原價屋當天有賣的主機板。腳位一樣還不夠，晶片組也要在原廠列的支援名單裡：
    R5 3400G 和 A520、B550 主機板都是 AM4 腳位，但是 AMD 沒有列這兩種。沒有支援名單時回傳 None。

    n 是張數，low 是最低價，cs 是每種晶片組各幾張（多的在前），no 是腳位一樣但不在名單裡的晶片組。"""
    if spec is None or not spec.get("chipsets"):
        return None
    same_socket = [board for board in boards if board.socket == offer.socket]
    fitting = [board for board in same_socket if board.chipset in spec["chipsets"]]
    counts = Counter(board.chipset for board in fitting)
    return {
        "n": len(fitting),
        "low": min((board.price for board in fitting), default=None),
        "cs": sorted(counts.items(), key=lambda item: (-item[1], item[0])),
        "no": sorted({board.chipset for board in same_socket} - set(spec["chipsets"])),
    }


def _ai(spec):
    if spec is None:
        return None
    return {"nd": spec.get("nand"), "dr": spec.get("dram"), "tbw": spec.get("tbw"), "by": spec.get("by"), "src": (spec.get("sources") or [None])[0]}


def _mb_ai(spec):
    if spec is None:
        return None
    names = {
        "m2": "m2", "sa": "sata", "pc": "pcie", "sl": "memory_slots", "mx": "memory_max_gb", "sp": "memory_speed",
        "u": "rear_usb", "fc": "front_usb_c", "hd": "hdmi", "dp": "displayport", "vg": "vga", "dv": "dvi",
        "cv": "usb_c_video", "bt": "bluetooth", "fb": "bios_flashback", "no": "notes",
    }
    # 有網頁就連網頁，只有 PDF 時才連 PDF
    sources = sorted(spec.get("sources") or [], key=lambda url: url.lower().endswith(".pdf"))
    return {**{short: spec.get(name) for short, name in names.items()}, "src": (sources or [None])[0]}


def _cpu_ai(spec):
    if spec is None:
        return None
    # 沒查到（null）的不放，網頁上看不到這一欄就當作原廠沒寫
    found = {name: spec[name] for name in CPU_SPECS if spec.get(name) is not None}
    return {**found, "no": spec.get("notes"), "src": (spec.get("sources") or [None])[0]}


def _fill(page: str, data: list, day: str, files: Dict[str, str] = SHARED) -> str:
    # "<" 換成 "\u003c"（JavaScript 讀起來一樣），避免資料裡出現 </script>、<!-- 時弄壞網頁的 script 區塊
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    html = (WEB / page).read_text(encoding="utf-8")
    parts = {
        **{placeholder: (WEB / name).read_text(encoding="utf-8") for placeholder, name in files.items()},
        "{{DATE}}": day,
        "{{VERSION}}": __version__,
        "/*DATA*/[]": payload,  # 最後換，資料裡就算有上面的佔位字串也不會被動到
    }
    for placeholder, value in parts.items():
        assert placeholder in html, "%s 的佔位字串 %s 不見了" % (page, placeholder)
        html = html.replace(placeholder, value)
    return html
