"""硬碟價格歷史：把匯入的舊報價和每日快照接起來，整理成每個型號的價格變化。

開始存快照（2026-12-15）以前的報價，取自 coolpc-crawler，每天一份，存在 data/history/。
同一天兩邊都有時，用自己的快照。

匯入的價格有個限制：coolpc-crawler 只記品項的第一個價格，遇到「$5990↘$5700」記的是調價前的
5990，而且不留痕跡，所以可能比當時實際售價高。
"""
from __future__ import annotations

import csv
import gzip
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from . import extract, fetch
from .hdd import HddOffer, parse_line

IMPORTED = Path("data/history/coolpc-crawler-hdd.csv.gz")


@dataclass(frozen=True)
class Point:
    """從 day 開始的狀態，持續到下一個 Point 為止。"""

    day: str  # YYYY-MM-DD（台灣時間）
    price: Optional[int]  # None 代表那天沒有上架
    sale_unknown: bool = False  # 條目寫「下殺到 …」卻沒有特價價格，實際售價比 price 低


Key = Tuple[str, str]  # (型號, "standard" 或 "bundle")


def imported_offers(path: Path = IMPORTED) -> Dict[str, List[HddOffer]]:
    """匯入的舊報價：{日期: 當天的品項}。"""
    days: Dict[str, List[HddOffer]] = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            # coolpc-crawler 把「限組裝」和價格從品項文字拆出來，這裡接回去，才能用同一個解析器
            remark = "【%s】" % row["remark"] if row["remark"] else ""
            text = "%s%s, $%s" % (row["name"], remark, row["price"])
            days.setdefault(row["scraped_at"][:10], []).append(parse_line(row["subcategory"], text))
    return days


def daily_offers(snapshot_dir: Path = fetch.SNAPSHOT_DIR, imported: Path = IMPORTED) -> Dict[str, List[HddOffer]]:
    """匯入的舊報價加上自己的快照：{日期: 當天的品項}。"""
    days = imported_offers(imported)
    for path in snapshot_dir.glob("*/*.html.gz"):
        products = extract.hdd_products(fetch.load_snapshot(path))
        days[path.name[:10]] = [parse_line(o.group, o.text) for o in products]
    return days


def changes(days: Dict[str, List[HddOffer]]) -> Dict[Key, List[Point]]:
    """每個型號的價格變化，只留有變動的日子。整天沒有資料的日子當作沒有變動。"""
    series: Dict[Key, List[Point]] = {}
    for day in sorted(days):
        today = _prices(day, days[day])
        for key in series.keys() | today.keys():
            point = today.get(key) or Point(day, None)
            points = series.setdefault(key, [])
            if not points or (points[-1].price, points[-1].sale_unknown) != (point.price, point.sale_unknown):
                points.append(point)
    return series


def _prices(day: str, offers: Iterable[HddOffer]) -> Dict[Key, Point]:
    by_key: Dict[Key, List[HddOffer]] = {}
    for offer in offers:
        if offer.ok:  # 解析失敗的多半是廣告列，例如「登錄送電子即享券, $1」
            by_key.setdefault((offer.model, offer.variant), []).append(offer)

    # 同一型號同時掛兩個價格時，限搭機的那個其實是搭機價（例如 DT02ABA200）
    for (model, variant), found in list(by_key.items()):
        bundled = [o for o in found if "bundle_only" in o.flags]
        if variant == "standard" and 0 < len(bundled) < len(found):
            by_key[model, "standard"] = [o for o in found if o not in bundled]
            by_key.setdefault((model, "bundle"), []).extend(bundled)

    points = {}
    for key, found in by_key.items():
        cheapest = min(found, key=lambda o: o.price)
        sale_unknown = "下殺" in cheapest.raw_text and cheapest.price == cheapest.list_price
        points[key] = Point(day, cheapest.price, sale_unknown)
    return points
