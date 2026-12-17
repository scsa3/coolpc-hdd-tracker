"""把當天的報價（和硬碟的產品規格表）合起來，產生單一檔案的比價網頁。

網頁的檔案在 scraper/web/：hdd.html、ssd.html 是各頁的版面與欄位，
style.css、common.js 是兩頁共用的樣式和篩選程式，產生時直接內嵌進每一頁。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

from . import __version__
from .hdd import HddOffer
from .ssd import SsdOffer

WEB = Path(__file__).with_name("web")


def hdd_page(offers: Iterable[HddOffer], products: dict, day: str) -> str:
    """硬碟頁。day 是報價日期（YYYY-MM-DD）；products 是 data/products.json 的內容。"""
    data = [
        {
            "b": o.brand, "m": o.model, "c": o.capacity_tb,
            "sr": o.series_raw, "s": o.series, "u": o.usage,
            "ca": o.cache_mb, "r": o.rpm, "w": o.warranty_years, "re": o.rescue_years,
            "p": o.price, "lp": o.list_price, "v": o.variant, "f": o.flags,
            "rec": products.get(o.model, {}).get("recording"),
        }
        for o in offers
    ]
    return _fill("hdd.html", data, day)


def ssd_page(offers: Iterable[SsdOffer], specs: dict, day: str) -> str:
    """SSD 頁。specs 是 data/ssd_products.json 的內容（AI 查到的規格），
    放在每筆的 "ai" 欄，跟原價屋條目解析出的欄位分開。"""
    data = [
        {
            "b": o.brand, "n": o.name, "c": o.capacity_gb, "i": o.interface, "ff": o.form_factor,
            "rd": o.read_mb, "wr": o.write_mb, "nd": o.nand, "dr": o.dram, "hs": o.heatsink,
            "w": o.warranty_years, "p": o.price, "lp": o.list_price, "v": o.variant, "f": o.flags,
            "x": o.raw_text.rsplit(", $", 1)[0],  # 搜尋用：條目原文（含中文品牌名）
            "ai": _ai(specs.get(o.key)),
        }
        for o in offers
    ]
    return _fill("ssd.html", data, day)


def _ai(spec):
    if spec is None:
        return None
    return {"nd": spec.get("nand"), "dr": spec.get("dram"), "tbw": spec.get("tbw"), "by": spec.get("by"), "src": (spec.get("sources") or [None])[0]}


def _fill(page: str, data: list, day: str) -> str:
    # "</" 換成 "<\/"，避免資料裡出現 </script> 時把網頁的 script 區塊截斷
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = (WEB / page).read_text(encoding="utf-8")
    parts = {
        "/*STYLE*/": (WEB / "style.css").read_text(encoding="utf-8"),
        "/*COMMON*/": (WEB / "common.js").read_text(encoding="utf-8"),
        "{{DATE}}": day,
        "{{VERSION}}": __version__,
        "/*DATA*/[]": payload,  # 最後換，資料裡就算有上面的佔位字串也不會被動到
    }
    for placeholder, value in parts.items():
        assert placeholder in html, "%s 的佔位字串 %s 不見了" % (page, placeholder)
        html = html.replace(placeholder, value)
    return html
