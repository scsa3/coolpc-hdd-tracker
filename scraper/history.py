"""價格歷史：把匯入的舊報價和每日快照接起來，整理成每個型號的價格變化。

開始存快照（2026-12-15）以前的報價存在 data/history/，同一天兩邊都有時用自己的快照。舊報價有兩個來源：

- 網路檔案館（web.archive.org）存下的原價屋估價頁：2025 年 1 月起，平均四天一份，內容跟自己的快照
  一樣完整。
- coolpc-crawler（只用在硬碟）：2026-04-05 起幾乎每天都有，但只記品項的第一個價格，遇到「$5990↘$5700」記的是
  調價前的 5990，看不出真正的售價。

硬碟在 2026-04-05 以後以 coolpc-crawler 為主，再用估價頁上的售價修正，見 _with_sale_prices。SSD 和記憶體常常有
一成以上的品項標成兩個價格，修正不完，所以只用估價頁。主機板也只用估價頁。
"""
from __future__ import annotations

import csv
import gzip
import re
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Tuple, Union

from . import extract, fetch, mb, ram, ssd
from .hdd import HddOffer, parse_line
from .mb import MbOffer
from .ram import RamOffer
from .ssd import SsdOffer

IMPORTED = Path("data/history/coolpc-crawler-hdd.csv.gz")
ARCHIVED_HDD = Path("data/history/wayback-hdd.csv.gz")
ARCHIVED_SSD = Path("data/history/wayback-ssd.csv.gz")
ARCHIVED_RAM = Path("data/history/wayback-ram.csv.gz")
ARCHIVED_MB = Path("data/history/wayback-mb.csv.gz")
Offer = Union[HddOffer, SsdOffer, RamOffer, MbOffer]

# coolpc-crawler 的下殺條目，價格是下殺前的。原價屋頁面上只有一個價格的下殺條目不算，那個價格就是特價
SALE_UNKNOWN = "sale_unknown"


@dataclass(frozen=True)
class Point:
    """從 day 開始的狀態，持續到下一個 Point 為止。"""

    day: str  # YYYY-MM-DD（台灣時間）
    price: Optional[int]  # None 代表那天沒有上架
    sale_unknown: bool = False  # 下殺中，但只記到下殺前的價格，實際售價比 price 低


Key = Tuple[str, str]  # (型號, "standard" 或 "bundle")


def imported_offers(path: Path = IMPORTED) -> Dict[str, List[HddOffer]]:
    """匯入的舊報價：{日期: 當天的品項}。"""
    days: Dict[str, List[HddOffer]] = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            # coolpc-crawler 把「限組裝」和價格從品項文字拆出來，這裡接回去，才能用同一個解析器
            remark = "【%s】" % row["remark"] if row["remark"] else ""
            text = "%s%s, $%s" % (row["name"], remark, row["price"])
            offer = parse_line(row["subcategory"], text)
            if "下殺" in text:
                offer.flags.append(SALE_UNKNOWN)
            days.setdefault(row["scraped_at"][:10], []).append(offer)
    return days


def _archived_offers(path: Path, parse: Callable[[str, str], Offer]) -> Dict[str, List[Offer]]:
    """網路檔案館存下的估價頁：{日期: 當天的品項}。"""
    days: Dict[str, List[Offer]] = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            days.setdefault(row["day"], []).append(parse(row["group"], row["text"]))
    return days


def daily_offers(
    snapshot_dir: Path = fetch.SNAPSHOT_DIR, imported: Path = IMPORTED, archived: Path = ARCHIVED_HDD
) -> Dict[str, List[HddOffer]]:
    """匯入的舊報價加上自己的快照：{日期: 當天的品項}。"""
    pages = _archived_offers(archived, parse_line)
    days = _with_sale_prices({**pages, **imported_offers(imported)}, pages)
    return {**days, **_own_offers(snapshot_dir, extract.hdd_products, parse_line)}


def _own_offers(
    snapshot_dir: Path, products: Callable[[str], List[extract.Option]], parse: Callable[[str, str], Offer]
) -> Dict[str, List[Offer]]:
    """自己的快照：{日期: 當天的品項}。

    原價屋網頁壞掉的那天（少了這個分類，或大半看不懂）跳過，當作那天沒有資料；
    不然只要有一天壞掉，之後每天都產生不了網頁。解析規則修好後，那天會自己補回來。
    """
    days: Dict[str, List[Offer]] = {}
    for path in sorted(snapshot_dir.glob("*/*.html.gz")):
        try:
            offers = [parse(o.group, o.text) for o in products(fetch.load_snapshot(path))]
            extract.check_readable(offers)
        except extract.PageStructureError as error:
            print("提醒：走勢跳過 %s：%s" % (path.name[:10], error), file=sys.stderr)
            continue
        days[path.name[:10]] = offers
    return days


def _with_sale_prices(days: Dict[str, List[HddOffer]], pages: Dict[str, List[HddOffer]]) -> Dict[str, List[HddOffer]]:
    """days 裡只記到調價前價格的品項，換成 pages（原始估價頁）上的售價。

    沒有估價頁的日子，延用前一份頁面上的售價，直到那個品項的標價變了，或遇到下一份頁面。
    下殺會寫期限，期限相同就是同一次特價，所以也往前補到那次特價的第一天。
    """
    fixed = dict(days)
    for backwards in (False, True):
        known: Dict[tuple, int] = {}
        for day in sorted(fixed, reverse=backwards):
            if day in pages:
                marked = [o for o in pages[day] if o.ok and o.price != o.list_price]
                known = {_listing(o): o.price for o in marked if not backwards or "下殺" in o.raw_text}
            today = {_listing(o) for o in fixed[day]}
            known = {listing: price for listing, price in known.items() if listing in today}
            fixed[day] = [
                replace(o, price=known[_listing(o)]) if o.price == o.list_price and _listing(o) in known else o
                for o in fixed[day]
            ]
    return fixed


def _listing(offer: HddOffer) -> tuple:
    """同一個品項、同一個標價、同一次下殺。"""
    sale = re.search(r"下殺[^,$【】]*", offer.raw_text)
    return offer.model, offer.variant, offer.list_price, sale.group(0).strip() if sale else ""


def daily_ssd_offers(snapshot_dir: Path = fetch.SNAPSHOT_DIR, archived: Path = ARCHIVED_SSD) -> Dict[str, List[SsdOffer]]:
    """SSD 版的 daily_offers。"""
    days = _archived_offers(archived, ssd.parse_line)
    return {**days, **_own_offers(snapshot_dir, extract.ssd_products, ssd.parse_line)}


def daily_ram_offers(snapshot_dir: Path = fetch.SNAPSHOT_DIR, archived: Path = ARCHIVED_RAM) -> Dict[str, List[RamOffer]]:
    """記憶體版的 daily_offers。"""
    days = _archived_offers(archived, ram.parse_line)
    return {**days, **_own_offers(snapshot_dir, extract.ram_products, ram.parse_line)}


def daily_mb_offers(snapshot_dir: Path = fetch.SNAPSHOT_DIR, archived: Path = ARCHIVED_MB) -> Dict[str, List[MbOffer]]:
    """主機板版的 daily_offers，不含「主機板加 CPU」這類合購組合。主機板頁現在沒有走勢圖，要加回來時用這個。"""
    days = _archived_offers(archived, mb.parse_line)
    days.update(_own_offers(snapshot_dir, extract.mb_products, mb.parse_line))
    return {day: mb.single_boards(offers) for day, offers in days.items()}


def changes(days: Dict[str, List[Offer]]) -> Dict[Key, List[Point]]:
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


def latest(days: Dict[str, List[Offer]]) -> Dict[Key, Offer]:
    """每個型號最後一次上架時的品項，包含現在已經下架的。"""
    found: Dict[Key, Offer] = {}
    for day in sorted(days):
        found.update(_cheapest(days[day]))
    return found


def _prices(day: str, offers: Iterable[Offer]) -> Dict[Key, Point]:
    points = {}
    for key, offer in _cheapest(offers).items():
        sale_unknown = SALE_UNKNOWN in offer.flags and offer.price == offer.list_price
        points[key] = Point(day, offer.price, sale_unknown)
    return points


def _cheapest(offers: Iterable[Offer]) -> Dict[Key, Offer]:
    """同一天同一型號有好幾列時，取最便宜的那一列。"""
    by_key: Dict[Key, List[Offer]] = {}
    for offer in offers:
        if offer.ok:  # 解析失敗的多半是廣告列，例如「登錄送電子即享券, $1」，不能當成報價
            by_key.setdefault((offer.model, offer.variant), []).append(offer)

    # 同一型號同時掛兩個價格時，限搭機的那個其實是搭機價（例如 DT02ABA200）
    for (model, variant), found in list(by_key.items()):
        bundled = [o for o in found if "bundle_only" in o.flags]
        if variant == "standard" and 0 < len(bundled) < len(found):
            by_key[model, "standard"] = [o for o in found if o not in bundled]
            by_key.setdefault((model, "bundle"), []).extend(bundled)

    return {key: min(found, key=lambda o: o.price) for key, found in by_key.items()}
