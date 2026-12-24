"""把一行 CPU 品項文字拆成結構化欄位。

條目的寫法換過，同一顆 CPU 在不同時期長這樣：

    AMD R5 9600X代理盒裝【6核/12緒】3.9G(↑5.4G)65W/具RDNA內顯, $6450 ★ 熱賣
    ｛AMD R5 9600X｝代理盒裝【6核/12緒】3.9G(↑5.4G)65W /帶內顯~任搭價~, $7250 ◆ ★ 熱賣
    ｛Intel Core Ultra 5 250K Plus｝【18核】4.2G(↑5.3G) /30M /帶內顯.K版無扇【代理盒裝】, $7150 ★ 熱賣

腳位從群組標題判斷。這個分類有時會夾著主機板、「神罰套餐」這類要跟 CPU 一起買的東西，variant 是 other，不列在網頁上。
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Dict, Iterable, List, Optional

from .extract import PRICE_RE

_LABEL_RE = re.compile(r"\s*(?:\[?[^\[\]｛｝【】]*\]|【[^】]*】)\s*")  # 店家有時漏打開頭的 [：「任搭專案 ]｛AMD R7 9800X3D｝」
_NAME_RE = re.compile(
    r"(?:Intel\s+)?(?P<intel>Core Ultra \d \d{3}[A-Z]*(?: Plus)?|i[3579]-\d{4,5}[A-Z]*|Xeon [A-Z]?\d?-?\d{4}[A-Z]*|Processor \d{3}[A-Z]*)"
    r"|(?:AMD\s+)?(?P<amd>R[3579] (?:PRO )?\d{4}[A-Z0-9]*|Ryzen TR (?:PRO )?\d{4}[A-Z]*)"
)
# 「任搭價」「限組裝」「搭機價」「須搭華碩 B860 主板」「限定板」：要一起買主機板或組整台才有的價格
_BUNDLE_RE = re.compile(r"搭|組裝|整組|裝機|限定板")
# 開頭不是 CPU 型號，又看得出是別的商品的：主機板、套餐、「9800X3D+某某水冷」
_OTHER_RE = re.compile(r"神罰|套餐|主板|主機板|專案|ATX|DIMM|[ABHXZW]\d{3}|\+")
_SOCKET_RE = re.compile(r"(\d{4})\s*腳位|(AM\d)|(TRX\d0|WRX\d0)")
# 群組標題偶爾是活動說明，沒寫腳位，這時看是哪一代
_SOCKETS = [("Core Ultra 2", "1851"), ("Core 1", "1700"), (r"Ryzen [789]", "AM5"), (r"Ryzen [1-5]", "AM4"), (r"Threadripper .*[79]0", "sTR5")]


@dataclass
class CpuOffer:
    raw_text: str
    group: str
    brand: Optional[str] = None  # Intel / AMD
    name: Optional[str] = None  # 照店家的簡稱，不含品牌：「R5 9600X」「Core Ultra 5 250K Plus」「Ryzen TR PRO 9955WX」
    series: Optional[str] = None  # Ryzen 9000 / Core 14 代 / Core Ultra 200 / Threadripper PRO 9000 …
    socket: Optional[str] = None  # 1851 / 1700 / AM5 / AM4 / sTR5 …
    cores: Optional[int] = None
    threads: Optional[int] = None  # 新的 Intel 沒有超執行緒，條目只寫核心數
    base_ghz: Optional[float] = None
    boost_ghz: Optional[float] = None
    cache_mb: Optional[float] = None
    tdp_w: Optional[int] = None
    igpu: Optional[bool] = None  # 有沒有內顯，沒寫是 None
    npu: Optional[bool] = None
    fan: Optional[bool] = None  # 有沒有附散熱器，沒寫是 None
    package: Optional[str] = None  # box（盒裝）/ tray（散裝）
    coin_discount: Optional[int] = None  # 條目最後的「↓酷幣200↓」
    bundle_discount: Optional[int] = None  # 條目最後的「↓任搭300↓」
    price: Optional[int] = None
    list_price: Optional[int] = None
    variant: str = "standard"  # standard / bundle（一起買主機板才有的價格）/ other（不是單顆 CPU）
    flags: List[str] = field(default_factory=list)  # hot
    issues: List[Dict[str, str]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(issue["level"] == "error" for issue in self.issues)

    @property
    def model(self) -> str:
        """規格表的鍵，例如「AMD|R59600X」。盒裝、散裝是同一顆 CPU。"""
        return "%s|%s" % (self.brand, re.sub(r"[^A-Z0-9]+", "", (self.name or "").upper()))

    def to_dict(self) -> dict:
        data = asdict(self)
        data["ok"] = self.ok
        return data

    def _issue(self, level: str, field_name: str, code: str) -> None:
        self.issues.append({"level": level, "field": field_name, "code": code})


def single_cpus(offers: Iterable[CpuOffer]) -> List[CpuOffer]:
    """拿掉主機板、套餐這些不是單顆 CPU 的。"""
    return [offer for offer in offers if offer.variant != "other"]


def parse_line(group: str, text: str) -> CpuOffer:
    offer = CpuOffer(raw_text=text, group=group)

    match = PRICE_RE.match(text)
    if match:
        head = match.group("head").strip()
        offer.list_price = int(match.group("first"))
        offer.price = int(match.group("second") or match.group("first"))
        if "熱賣" in match.group("tail"):
            offer.flags.append("hot")
        discounts = {word: int(amount) for word, amount in re.findall(r"↓(酷幣|任搭)(\d+)↓", match.group("tail"))}
        offer.coin_discount, offer.bundle_discount = discounts.get("酷幣"), discounts.get("任搭")
    else:
        head = text
        offer._issue("error", "price", "missing")

    labels = ""
    while label := _LABEL_RE.match(head):
        labels += label.group(0)
        head = head[label.end():]
    name = _NAME_RE.match(head.lstrip("｛"))
    if not name or head[name.end():].lstrip("｝ ").startswith("+"):
        if _OTHER_RE.search(group + labels + head):
            offer.variant = "other"
        else:
            offer._issue("error", "name", "missing")
        return offer

    specs = head.lstrip("｛")[name.end():]
    offer.brand = "Intel" if name.group("intel") else "AMD"
    offer.name = name.group("intel") or name.group("amd")
    offer.series = _series(offer.name)
    if _BUNDLE_RE.search(labels + specs):
        offer.variant = "bundle"
    socket = _SOCKET_RE.search(group)
    if socket:
        offer.socket = socket.group(1) or socket.group(2) or "sTR5"  # TRX50、WRX90 都是 sTR5
    else:
        offer.socket = next((so for pattern, so in _SOCKETS if re.match(pattern, offer.series)), None)
    _parse_specs(offer, specs)
    _validate(offer)
    return offer


def _series(name: str) -> str:
    digits = re.search(r"\d{3,5}", name).group(0)
    if name.startswith("Core Ultra"):
        return "Core Ultra %s00" % digits[0]
    if re.match(r"i\d", name):
        return "Core %d 代" % int(digits[:-3])
    if name.startswith("Ryzen TR"):
        return "Threadripper %s%s000" % ("PRO " if "PRO" in name else "", digits[0])
    if name.startswith("R"):
        return "Ryzen %s000" % digits[0]
    return name.split()[0]  # Xeon、Processor


def _parse_specs(offer: CpuOffer, specs: str) -> None:
    def number(pattern: str, kind=int):
        found = re.search(pattern, specs)
        return kind(found.group(1)) if found else None

    offer.cores = number(r"(\d+)\s*核")
    offer.threads = number(r"(\d+)\s*緒")
    offer.boost_ghz = number(r"↑\s*(\d(?:\.\d+)?)\s*G", float)
    offer.base_ghz = number(r"(?<![\d.↑])(\d(?:\.\d+)?)\s*G", float)
    offer.cache_mb = number(r"(\d+(?:\.\d+)?)\s*M(?![A-Za-z])", float)
    offer.tdp_w = number(r"(\d+)\s*[Ww](?![A-Za-z])")
    offer.igpu = False if "無內顯" in specs else True if re.search(r"內顯|UHD", specs) else None
    offer.npu = True if "NPU" in specs + offer.group else None
    if re.search(r"無風?扇|不含散熱器", specs + offer.group):
        offer.fan = False
    elif "含風扇" in specs:
        offer.fan = True
    if re.search(r"散裝|MPK|Tray", specs):
        offer.package = "tray"
    elif "盒" in specs:
        offer.package = "box"


def _validate(offer: CpuOffer) -> None:
    if not offer.socket:
        offer._issue("error", "socket", "missing")
    for name in ("cores", "base_ghz"):  # 原廠規格裡也有，沒寫不影響使用
        if getattr(offer, name) is None:
            offer._issue("warning", name, "missing")
    for name in ("price", "list_price"):
        value = getattr(offer, name)
        if value is not None and not 1000 <= value <= 800_000:
            offer._issue("error", name, "out_of_range")
