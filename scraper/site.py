"""把當天的報價和產品規格表合起來，產生單一檔案的比價網頁。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

from . import __version__
from .hdd import HddOffer

TEMPLATE = Path(__file__).with_name("template.html")


def build(offers: Iterable[HddOffer], products: dict, day: str) -> str:
    """回傳網頁內容。day 是報價日期（YYYY-MM-DD）；products 是 data/products.json 的內容。"""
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
    # "</" 換成 "<\/"，避免資料裡出現 </script> 時把網頁的 script 區塊截斷
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = TEMPLATE.read_text(encoding="utf-8")
    assert html.count("/*DATA*/[]") == 1 and "{{DATE}}" in html and "{{VERSION}}" in html, "template.html 的佔位字串不見了"
    return html.replace("/*DATA*/[]", payload).replace("{{DATE}}", day).replace("{{VERSION}}", __version__)
