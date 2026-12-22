"""店家叫法 → 原廠系列名的對照表。

只收「店家叫法本身就明確對應到某個系列」的項目。
頁面上只寫用途、沒寫系列的（例如 Toshiba【NAS碟】、【企業級】）不在這裡猜，
留給之後的型號規格表處理。
"""
from __future__ import annotations

import re
from typing import Dict, Optional, Tuple

_SERIES: Dict[Tuple[str, str], str] = {
    ("Toshiba", "P300系列"): "P300",
    ("Toshiba", "X300系列"): "X300",
    ("Toshiba", "S300系列"): "S300",
    ("Toshiba", "S300 PRO系列"): "S300 Pro",
    ("Toshiba", "S300 AI系列"): "S300 AI",
    ("Seagate", "新梭魚"): "BarraCuda",
    ("Seagate", "新梭魚 PRO"): "BarraCuda Pro",
    ("Seagate", "火梭魚"): "FireCuda",
    ("Seagate", "監控鷹"): "SkyHawk",
    ("Seagate", "監控鷹AI"): "SkyHawk AI",
    ("Seagate", "那嘶狼"): "IronWolf",
    ("Seagate", "那嘶狼 PRO"): "IronWolf Pro",
    ("Seagate", "EXOS企業碟"): "Exos",
    ("WD", "藍標"): "WD Blue",
    ("WD", "黑標"): "WD Black",
    ("WD", "紫標"): "WD Purple",
    ("WD", "紫標PRO"): "WD Purple Pro",
    ("WD", "紅標PLUS"): "WD Red Plus",
    ("WD", "紅標PRO"): "WD Red Pro",
    ("WD", "金標"): "WD Gold",
}

# 店家直接寫原廠系列名的，例如「Ultrastar DC HC590」
_OFFICIAL_RE = re.compile(r"Ultrastar DC H[AC]\d{3}", re.I)

# 頁面上放在系列位置、但其實只是用途說明的字樣；查不到對照時不算異常
GENERIC_LABELS = {"NAS碟", "企業級", "監控型"}


def _normalize(name: str) -> str:
    return re.sub(r"\s+", " ", name).strip().upper()


def official_series(brand: Optional[str], nickname: Optional[str]) -> Optional[str]:
    if not brand or not nickname:
        return None
    name = _normalize(nickname)
    if brand == "WD" and _OFFICIAL_RE.fullmatch(name):
        return name.replace("ULTRASTAR", "Ultrastar")
    return _SERIES.get((brand, name))
