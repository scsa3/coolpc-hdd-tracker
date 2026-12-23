"""把一行 SSD 品項文字拆成結構化欄位。

SSD 的條目比硬碟亂：｛｝裡不是原廠料號，而是「品牌 產品名 容量」混在一起，
品牌有時寫在括號外、有時寫在裡面，偶爾少了右括號或整個沒有括號：

    美光 Micron Crucial｛T500 1TB｝含散熱片/Gen4/讀7300/寫6800/3D TLC【五年保】, $7229 ◆ ★
    └品牌（括號外）     └產品名 容量  └附散熱片    └讀寫 MB/s  └顆粒 └保固    └價格

介面（Gen3/4/5、SATA）和尺寸（2280/2230/2242/2.5 吋）從群組標題判斷，比條目本身可靠。
顆粒（TLC/QLC）、DRAM 只有部分條目有寫，沒寫的就是 None，不算錯誤。
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional

from .extract import PRICE_RE

# 正式品牌名 → 條目裡可能出現的寫法（會從產品名裡拿掉）。
BRANDS = [
    ("Samsung", ["三星", "Samsung"]),
    ("WD", ["WD Blue", "WD", "藍標", "黑標"]),
    # Crucial 是美光（Micron）的消費性品牌；原價屋有時只寫「美光 Micron」（例如 E100），一律算 Crucial。
    # ponytail: 之後若出現美光的企業級 SSD（沒有 Crucial 品牌），要再分開。
    ("Crucial", ["美光", "Micron", "Crucial"]),
    ("Kingston", ["金士頓", "Kingston"]),
    ("ADATA", ["威剛", "ADATA"]),
    ("Kioxia", ["鎧俠", "KIOXIA"]),
    ("Acer", ["宏碁", "Acer"]),
    ("Biwin", ["佰維", "Biwin", "BIWIN"]),
    ("ZhiTai", ["致態", "ZhiTai"]),
    ("TeamGroup", ["十銓"]),
    ("MSI", ["微星", "MSI"]),
    ("Corsair", ["海盜船", "Corsair"]),
    ("KLEVV", ["KLEVV"]),
    ("UMAX", ["UMAX"]),
]
_KEYWORD = {"WD": "WD"}  # WD 要看到英文名才算，避免「藍標」「黑標」誤判成其他品牌

_CAPACITY_RE = re.compile(r"(?<![A-Za-z0-9.])(\d+(?:\.\d+)?)\s*(TB|T|GB|G)(?![A-Za-z])")
_SPEED_RE = re.compile(r"讀[:：]?\s*(\d{3,5})\s*M?\s*/?\s*(?:寫[:：]?\s*)?(\d{3,5})")
_NAND_RE = re.compile(r"(TLC|QLC|MLC)")
_WARRANTY_RE = re.compile(r"([一二三四五六七八九十]|\d+)\s*年")
_PAREN_RE = re.compile(r"[(（][^)）]*[)）]")
_DIGITS = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def unified(key: str) -> str:
    """同一個產品的不同寫法變成同一個值，比對時用。

    不看空格和大小寫：同一個產品有時寫「9100PRO」，有時寫「9100 PRO」。
    FURY Renegade G5 在 2025 年 5 月以前寫成 Gen5。
    """
    return key.replace(" ", "").lower().replace("renegadegen5", "renegadeg5")


@dataclass
class SsdOffer:
    raw_text: str
    group: str
    brand: Optional[str] = None
    name: Optional[str] = None  # 產品名，例如「990 PRO」
    capacity_gb: Optional[int] = None  # 1024G 這類寫法換算成 1000
    interface: Optional[str] = None  # gen3 / gen4 / gen5 / sata
    form_factor: Optional[str] = None  # 2280 / 2230 / 2242 / 2.5
    read_mb: Optional[int] = None
    write_mb: Optional[int] = None
    nand: Optional[str] = None  # TLC / QLC / MLC；條目沒寫就是 None
    dram: bool = False  # 條目有寫 DRAM 才是 True；False 代表「沒寫」，不代表沒有
    heatsink: bool = False
    warranty_years: Optional[int] = None
    price: Optional[int] = None
    list_price: Optional[int] = None
    variant: str = "standard"  # standard / bundle（搭機價）
    flags: List[str] = field(default_factory=list)  # bundle_only / gift / low_stock / hot
    issues: List[Dict[str, str]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(issue["level"] == "error" for issue in self.issues)

    @property
    def key(self) -> str:
        """SSD 規格表的鍵。有無散熱片、搭機價都是同一個產品，共用一筆。比對時要先經過 unified()。"""
        return "%s|%s|%s" % (self.brand, self.name, self.capacity_gb)

    @property
    def model(self) -> str:
        """價格歷史的鍵。有無散熱片、不同尺寸的價格不一樣，要分開記。"""
        return "|".join([unified(self.key), str(self.form_factor)] + (["散熱片"] if self.heatsink else []))

    def to_dict(self) -> dict:
        data = asdict(self)
        data["ok"] = self.ok
        return data

    def _issue(self, level: str, field_name: str, code: str) -> None:
        self.issues.append({"level": level, "field": field_name, "code": code})


def parse_line(group: str, text: str) -> SsdOffer:
    offer = SsdOffer(raw_text=text, group=group)

    if "SATA" in group:
        offer.interface, offer.form_factor = "sata", "2.5"
    else:
        gen = re.search(r"Gen(\d)", group)
        offer.interface = "gen" + gen.group(1) if gen else None
        size = re.search(r"M\.2\s+(22\d\d)", group)
        offer.form_factor = size.group(1) if size else "2280"

    match = PRICE_RE.match(text)
    if match:
        head = match.group("head")
        offer.list_price = int(match.group("first"))
        offer.price = int(match.group("second") or match.group("first"))
        if "熱賣" in match.group("tail"):
            offer.flags.append("hot")
    else:
        head = text
        offer._issue("error", "price", "missing")

    _parse_name(offer, head)

    speed = _SPEED_RE.search(head)
    if speed:
        offer.read_mb, offer.write_mb = int(speed.group(1)), int(speed.group(2))
    nand = _NAND_RE.search(head)
    offer.nand = nand.group(1) if nand else None
    offer.dram = "DRAM" in head
    offer.heatsink = "散熱片" in head
    warranty = _WARRANTY_RE.search(head)
    if warranty:
        value = warranty.group(1)
        offer.warranty_years = _DIGITS.get(value) or int(value)

    if "搭機價" in head or "組裝價" in head:  # 組裝價是 2026 年 12 月以前的另一種叫法
        offer.variant = "bundle"
    if "限組裝" in head or "限整機" in head:
        offer.flags.append("bundle_only")
    if "送" in head:
        offer.flags.append("gift")
    if "少量到貨" in head:
        offer.flags.append("low_stock")

    _validate(offer)
    offer.flags.sort()
    return offer


def _parse_name(offer: SsdOffer, head: str) -> None:
    """品牌從整段名稱判斷；產品名取｛｝裡面，沒有右括號或沒有括號時取到容量為止。

    2026 年 8 月以前的頁面都沒有｛｝，容量後面常直接接規格：
    「美光 Micron Crucial P510 1TB含散熱片 Gen5 PCIe 5.0 讀11000/寫9500」。
    """
    bracketed = "｛" in head and "｝" in head
    if bracketed:
        prefix, _, rest = head.partition("｛")
        source = rest.partition("｝")[0]
    else:
        prefix, source = "", head.replace("｛", "").split("/")[0]
    label = prefix + " " + source

    aliases: List[str] = []
    for brand, words in BRANDS:
        keyword = _KEYWORD.get(brand)
        if (keyword and keyword in label) or (not keyword and any(w in label for w in words)):
            offer.brand, aliases = brand, words
            break
    if offer.brand is None and label.split():
        offer.brand = label.split()[0]
        offer._issue("warning", "brand", "unknown")

    name = _PAREN_RE.sub(" ", source)
    capacity = list(_CAPACITY_RE.finditer(name))
    if capacity:
        last = capacity[-1]
        amount, unit = float(last.group(1)), last.group(2)
        gb = int(amount * 1000) if unit.startswith("T") else int(amount)
        if gb >= 1024 and gb % 1024 == 0:  # 1024G、2048G 是 1TB、2TB 的另一種寫法
            gb = gb // 1024 * 1000
        offer.capacity_gb = gb
        name = name[: last.start()] + (name[last.end() :] if bracketed else "")
    for word in sorted(aliases, key=len, reverse=True):
        name = name.replace(word, " ")
    offer.name = " ".join(name.split()) or None


def _validate(offer: SsdOffer) -> None:
    if offer.interface is None:
        offer._issue("error", "interface", "unknown_group")
    if offer.name is None:
        offer._issue("error", "name", "missing")
    if offer.capacity_gb is None:
        offer._issue("error", "capacity_gb", "missing")
    elif not 100 <= offer.capacity_gb <= 16000:
        offer._issue("error", "capacity_gb", "out_of_range")
    for name in ("price", "list_price"):
        value = getattr(offer, name)
        if value is not None and not 300 <= value <= 300_000:
            offer._issue("error", name, "out_of_range")

    if offer.read_mb is None:
        offer._issue("warning", "read_mb", "missing")
    elif not (100 <= offer.read_mb <= 20000 and 100 <= offer.write_mb <= 20000):
        offer._issue("warning", "read_mb", "out_of_range")
    if offer.warranty_years is None:
        offer._issue("warning", "warranty_years", "missing")
    elif not 1 <= offer.warranty_years <= 10:
        offer._issue("warning", "warranty_years", "out_of_range")
