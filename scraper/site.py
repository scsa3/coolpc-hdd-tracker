"""把當天的報價和規格表合起來，產生單一檔案的比價網頁。

網頁的檔案在 scraper/web/：hdd.html、ssd.html、ram.html、mb.html、history.html 是各頁的版面與欄位，
style.css、common.js 是每一頁共用的樣式和篩選程式，trend.css、trend.js 是主機板頁以外共用的
走勢圖，hdd.js 是硬碟頁和歷史價格頁共用的硬碟規格顯示，產生時直接內嵌進每一頁。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Union

from . import __version__
from .hdd import HddOffer
from .history import Key, Point
from .mb import MbOffer
from .ram import RamOffer
from .ssd import SsdOffer, unified

WEB = Path(__file__).with_name("web")
BASE = {"/*STYLE*/": "style.css", "/*COMMON*/": "common.js"}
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


def mb_page(offers: Iterable[MbOffer], specs: dict, day: str) -> str:
    """主機板頁，沒有走勢圖。offers 不含合購組合（mb.single_boards）。specs 是 data/mb_products.json 的內容
    （AI 查到的規格），放在每筆的 "ai" 欄，跟原價屋條目解析出的欄位分開。"""
    data = [
        {
            "b": o.brand, "m": o.name, "pf": o.platform, "so": o.socket, "cs": o.chipset, "g": o.generation,
            "ff": o.form_factor, "lan": [int(s) if s == int(s) else s for s in o.lan], "wf": o.wifi,
            "ph": o.phases, "di": o.dimms, "w": o.warranty_years, "wr": o.warranty_register, "bd": o.bundle_discount,
            "p": o.price, "lp": o.list_price, "v": o.variant, "f": o.flags,
            "x": o.raw_text.rsplit(", $", 1)[0],  # 搜尋用：條目原文（含中文品牌名和「背插」「白」這類說明）
            "ai": _mb_ai(specs.get(o.model)),
        }
        for o in offers
    ]
    return _fill("mb.html", data, day, BASE)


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
