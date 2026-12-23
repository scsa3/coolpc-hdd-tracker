"""把一行主機板品項文字拆成結構化欄位。

條目的寫法換過，同一張主機板在不同時期長這樣：

    [任搭U]微星 PRO B650M-B(M-ATX/Realtek 2.5G/註四年)6+2+1相-3/31止, $2990 ◆ ★ ↓任搭300↓   （2026 年 8 月以前）
    ｛微星 PRO B650M-B｝M-ATX/2.5G/註四年/2DIMM/6+2+1相, $2790 ◆ ★ ↓任搭100↓   （2026 年 8 月起）

腳位和 DDR 代數從群組標題判斷，晶片組看型號。「主機板加 CPU」這類合購組合的 variant 是 combo，不列在網頁上，
也不放進價格歷史，因為那個價格不是一張主機板的價格。
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Dict, Iterable, List, Optional

from .extract import PRICE_RE

# (正式品牌名, 條目開頭的寫法)
BRANDS = [("ASUS", "華碩"), ("ASUS", "ASUS"), ("GIGABYTE", "技嘉"), ("MSI", "微星"), ("ASRock", "華擎"), ("NZXT", "NZXT")]

# 尺寸：由上往下第一個符合的算數，「M-ATX」要排在「ATX」前面
FORM_FACTORS = [
    ("E-ATX", r"E-?ATX"), ("M-ATX", r"M-?ATX"), ("Mini-ITX", r"ITX"), ("CEB", r"CEB"), ("EEB", r"EEB"), ("ATX", r"ATX(?!\s*\d)"),
]

# 群組標題沒寫 DDR 代數的，腳位本身就決定了
_SOCKET_DDR = {"sTR5": 5, "sWRX8": 4}

# 開頭的「[任搭U]」「裝機價」：要搭 CPU 或組整台才有的價格。寫在後面的「*任搭優惠到8/31」說的是另外折的
# 「↓任搭300↓」，不影響標價。
_LABEL_RE = re.compile(r"\s*(?:\[[^\]]*\]|【[^】]*】|客訂|(?:任搭|搭機|裝機|組裝)\w{0,2}(?=｛))")
_BUNDLE_RE = re.compile(r"搭|裝機價|組裝價")
_BUNDLE_NOTE_RE = re.compile(r"[搭裝]機價|組裝價|與\s*K版")  # 有時寫在後面：「5相-裝機價」「(限與K版U同發票)」
# 型號或規格後面用加號接著別的商品；「B650M-H/M.2+ WiFi」的加號是型號的一部分
_COMBO_RE = re.compile(r"加購|加選|全配|\+\s*(?!Wi-?Fi)[^\s+]", re.I)
_COMBO_SPEC_RE = re.compile(r"[)）]\s*\+\s*[^\s\d]")
_SPEC_START_RE = re.compile(r"[(（](?=[^)）]*(?:ATX|ITX|CEB|EEB|LAN|\dG|DIMM|相|年|專案|同發票))")
_NOT_NAME_RE = re.compile(r"[^A-Z0-9+]+")

_CHIPSET_RE = re.compile(r"(?<![A-Z0-9])([ABHQXZ]\d{2,3}E?|TRX\d0|W(?:RX)?\d{2,3})(?![0-9])")
_LAN_RE = re.compile(r"(雙|\d\s*\*)?\s*[A-Za-z]*\s*(?<![\d.])(10|5|2\.5|1)\s*G(?:b?E|b(?:ps)?)?(?![A-Za-z0-9])")
_PHASE_RE = re.compile(r"((?:\(\d+\*\d\)|\d+)(?:\s*\+\s*\d+)*)\s*(?:相|功率級|$)")
_WARRANTY_RE = re.compile(r"(註冊?)?\s*([一二三四五六]|\d)\s*年")
_YEARS = {word: n for n, word in enumerate("一二三四五六", 1)}


@dataclass
class MbOffer:
    raw_text: str
    group: str
    brand: Optional[str] = None
    name: Optional[str] = None  # 型號，不含品牌，例如「TUF GAMING B850M-PLUS II」
    platform: Optional[str] = None  # Intel / AMD
    socket: Optional[str] = None  # 1851 / 1700 / AM5 …
    chipset: Optional[str] = None  # B850 / X870E …
    generation: Optional[int] = None  # DDR 3 / 4 / 5
    form_factor: Optional[str] = None
    lan: List[float] = field(default_factory=list)  # 每個有線網路孔的速度（Gb），快的在前
    wifi: Optional[str] = None  # 7 / 6E / 6；yes 代表有無線但沒寫第幾代；沒有無線是 None
    phases: Optional[str] = None  # 供電相數，照條目寫的，例如「14+2+1」
    dimms: Optional[int] = None  # 記憶體插槽數，條目有寫才有
    warranty_years: Optional[int] = None
    warranty_register: bool = False  # 條目寫「註五年」：上網註冊才有這麼長
    bundle_discount: Optional[int] = None  # 條目最後的「↓任搭300↓」
    price: Optional[int] = None
    list_price: Optional[int] = None
    variant: str = "standard"  # standard / bundle（搭 CPU 才有的價格）/ combo（主機板加 CPU 等合購組合）
    flags: List[str] = field(default_factory=list)  # to_order / gift / hot
    issues: List[Dict[str, str]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(issue["level"] == "error" for issue in self.issues)

    @property
    def model(self) -> str:
        """價格歷史的鍵。店家的空白、符號和中文暱稱常常變，所以只留英文、數字和加號。"""
        # 「H610M-K-CSM(DDR5)」的 DDR5、微星的「MPG」「MAG」「MEG」，同一張板子有時寫、有時不寫
        name = re.sub(r"[(（]DDR\d[)）]|^M[PAE]G\s", "", (self.name or "").upper())
        color = "白" if self.brand == "NZXT" and "白" in name else ""  # 只有 NZXT 的型號看不出顏色
        return "%s|%s" % (self.brand, _NOT_NAME_RE.sub("", name) + color)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["ok"] = self.ok
        return data

    def _issue(self, level: str, field_name: str, code: str) -> None:
        self.issues.append({"level": level, "field": field_name, "code": code})


def single_boards(offers: Iterable[MbOffer]) -> List[MbOffer]:
    """拿掉合購組合，只留單張主機板。"""
    return [offer for offer in offers if offer.variant != "combo"]


def parse_line(group: str, text: str) -> MbOffer:
    offer = MbOffer(raw_text=text, group=group)

    match = PRICE_RE.match(text)
    if match:
        head = match.group("head").strip()
        offer.list_price = int(match.group("first"))
        offer.price = int(match.group("second") or match.group("first"))
        if "熱賣" in match.group("tail"):
            offer.flags.append("hot")
        discount = re.search(r"↓任搭(\d+)↓", match.group("tail"))
        offer.bundle_discount = int(discount.group(1)) if discount else None
    else:
        head = text
        offer._issue("error", "price", "missing")

    labels = ""
    while label := _LABEL_RE.match(head):
        labels += label.group(0)
        head = head[label.end():].strip()
    name, specs = _split(head)

    # 標記裡有晶片組的，例如「[搭技嘉B760折666]技嘉 GP-UD750GM」，賣的是搭主機板買的電源、水冷
    if _COMBO_RE.search(name) or _COMBO_SPEC_RE.search(specs) or _CHIPSET_RE.search(re.sub(r"\d{4}X3D", "", labels)):
        offer.variant = "combo"
        return offer
    if _BUNDLE_RE.search(labels) or _BUNDLE_NOTE_RE.search(specs):
        offer.variant = "bundle"
    if "客訂" in labels + specs:
        offer.flags.append("to_order")
    specs, _, gift = specs.partition("送")
    if gift:
        offer.flags.append("gift")

    offer.brand, word = next(((brand, word) for brand, word in BRANDS if name.startswith(word)), (None, ""))
    if offer.brand is None and name:
        offer.brand = word = name.split()[0]
        offer._issue("warning", "brand", "unknown")
    offer.name = name[len(word):].strip()
    _parse_group(offer)
    _parse_specs(offer, specs)
    _validate(offer)
    offer.flags.sort()
    return offer


def _split(head: str) -> tuple:
    """分成「品牌加型號」和規格。"""
    if head.startswith("｛") and "｝" in head:
        name, specs = head[1:].split("｝", 1)
        return name.strip(), specs
    head = head.lstrip("｛")
    start = _SPEC_START_RE.search(head)
    return (head[:start.start()].strip(), head[start.start():]) if start else (head, "")


def _parse_group(offer: MbOffer) -> None:
    group = offer.group
    offer.platform = next((word for word in ("Intel", "AMD") if word in group), None)
    socket = re.search(r"(\d{4}(?:-\d)?)\s*腳位|(AM\d)|Socket (\w+)", group)
    offer.socket = next(filter(None, socket.groups())) if socket else None
    generation = re.search(r"DDR([345])", group)
    offer.generation = int(generation.group(1)) if generation else _SOCKET_DDR.get(offer.socket)
    # 群組可能是「B650E & B650」，所以先看型號
    chipset = _CHIPSET_RE.search((offer.name or "").upper())
    offer.chipset = chipset.group(1) if chipset else None


def _parse_specs(offer: MbOffer, specs: str) -> None:
    offer.form_factor = next((name for name, pattern in FORM_FACTORS if re.search(pattern, specs, re.I)), None)

    wired = re.sub(r"Wi-?Fi\s*\d?E?", " ", specs, flags=re.I)
    for count, speed in _LAN_RE.findall(wired):
        offer.lan += [float(speed)] * (2 if count == "雙" else int(count.rstrip("* ")) if count else 1)
    if not offer.lan and "GE LAN" in specs:
        offer.lan = [1.0]
    offer.lan.sort(reverse=True)

    # 型號沒寫晶片組，但規格看得出是主機板的（例如「ROG CROSSHAIR 2006」），用群組的；看不出來的當作看不懂
    if not offer.chipset and offer.form_factor:
        chipset = _CHIPSET_RE.search(offer.group)
        offer.chipset = chipset.group(1) if chipset else None

    wifi = re.search(r"Wi-?Fi\s*(\d(?:E(?![A-Z]))?)", "%s %s" % (specs, offer.name), re.I)
    if wifi:
        offer.wifi = wifi.group(1).upper()
    elif re.search(r"無線|Wi-?Fi", "%s %s" % (specs, offer.name), re.I):
        offer.wifi = "yes"

    phases = _PHASE_RE.search(specs)
    offer.phases = re.sub(r"\s", "", phases.group(1)) if phases else None
    dimms = re.search(r"(\d)\s*(?:\*\s*DDR|DIMM)", specs)
    offer.dimms = int(dimms.group(1)) if dimms else None

    warranty = _WARRANTY_RE.search(specs)
    if warranty:
        years = warranty.group(2)
        offer.warranty_years = _YEARS.get(years) or int(years)
        offer.warranty_register = warranty.group(1) is not None


def _validate(offer: MbOffer) -> None:
    for name in ("name", "platform", "socket", "chipset", "generation"):
        if not getattr(offer, name):
            offer._issue("error", name, "missing")
    for name in ("price", "list_price"):
        value = getattr(offer, name)
        if value is not None and not 1000 <= value <= 100_000:
            offer._issue("error", name, "out_of_range")
    if offer.warranty_years is not None and not 1 <= offer.warranty_years <= 6:
        offer._issue("warning", "warranty_years", "out_of_range")
