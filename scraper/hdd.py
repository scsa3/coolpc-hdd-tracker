"""把一行硬碟品項文字拆成結構化欄位，並檢查每個欄位是否合理。

一行品項大致長這樣（括號有時有、有時沒有，欄位順序也不固定）：

    Seagate 16TB【那嘶狼 PRO】256M/7200轉/5年/3年 Rescue｛ST16000NT001｝【少量到貨】, $24390 ◆ ★ 熱賣
    └品牌   └容量 └系列（店家叫法）└快取 └轉速 └保固 └救援   └型號        └狀態      └價格     └標記

位置規則：｛型號｝之前的【】是系列或用途說明，之後的【】是販售狀態。
2026-08-20 以前的頁面，型號寫成半形括號：(ST16000NT001)。
2025 年的頁面，保固寫成國字：三年保；有些型號中間有空格：(HDW D320UZSVA)。

解析不出來或不合理的欄位會記在 issues 裡：
- error：必要欄位缺漏或不合理，這筆需要 AI 或人工處理
- warning：不影響查價，但值得看一下（例如沒見過的系列叫法、沒寫保固）
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional

from .extract import PRICE_RE
from .series import GENERIC_LABELS, official_series

KNOWN_BRANDS = {"Toshiba", "Seagate", "WD"}

# 群組標題裡的關鍵字 → 用途
USAGE_BY_GROUP = [
    ("監控碟", "surveillance"),
    ("NAS碟", "nas"),
    ("企業碟", "enterprise"),
    ("筆記型", "laptop"),
    ("傳統碟", "desktop"),
]

# ｛型號｝之後的【】狀態 → 旗標
STATUS_FLAGS = {
    "少量到貨": "low_stock",
    "限搭機": "bundle_only",
    "限組裝": "bundle_only",  # 2026 年 8 月以前的叫法
}
# 搭機價的各種叫法。可能寫在品牌前面（[組裝價] Seagate 2TB…），也可能寫在型號後面（…(ST1000LM048) [裝機價]）
_BUNDLE_PRICE = "搭機價|組裝價|裝機價|搭購價"
_PREFIX_RE = re.compile(r"^\s*[\[【](%s|限組裝|限搭機)[\]】]\s*" % _BUNDLE_PRICE)  # 2025 年的寫法
_BUNDLE_PRICE_RE = re.compile(r"[\[【]\s*(?:%s)\s*[\]】]" % _BUNDLE_PRICE)

VALID_RPM = {5400, 5640, 5700, 5900, 7200, 10000, 10500, 15000}
VALID_CACHE_MB = {8, 16, 32, 64, 128, 256, 512, 1024}

_MODEL_RE = re.compile(r"｛([^｝]*)｝")
# 舊寫法。規格也用半形括號，例如 (256M/7200轉/3年保)，所以內容要長得像型號才算
_OLD_MODEL_RE = re.compile(r"\(\s*([A-Z0-9][A-Z0-9\- ]{4,24}[A-Z0-9])\s*\)")
_BRACKET_RE = re.compile(r"【([^】]*)】")
_CAPACITY_RE = re.compile(r"(?<![A-Za-z0-9.])(\d+(?:\.\d+)?)\s*(TB|GB)(?![A-Za-z])")
_CACHE_RE = re.compile(r"(?<![A-Za-z0-9.])(\d+)\s*MB?(?![A-Za-z0-9])")
_RPM_RE = re.compile(r"(\d{4,5})\s*(?:轉|rpm)", re.I)
_RESCUE_RE = re.compile(r"(\d+)\s*年\s*Rescue", re.I)
_WARRANTY_RE = re.compile(r"(\d+|[一二三四五])\s*年")
_THICKNESS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*mm")
_FORM_FACTOR_RE = re.compile(r"(2\.5|3\.5)\s*吋")
_MODEL_SHAPE_RE = re.compile(r"^[A-Z0-9][A-Z0-9\-]{5,24}$")


@dataclass
class HddOffer:
    raw_text: str
    group: str
    brand: Optional[str] = None
    model: Optional[str] = None
    capacity_tb: Optional[float] = None
    series_raw: Optional[str] = None  # 店家叫法，例如「那嘶狼 PRO」
    series: Optional[str] = None  # 原廠系列名，例如「IronWolf Pro」；對照表查不到就是 None
    usage: Optional[str] = None  # desktop / surveillance / nas / enterprise / laptop
    form_factor: Optional[str] = None  # "3.5" / "2.5"
    cache_mb: Optional[int] = None
    rpm: Optional[int] = None
    warranty_years: Optional[int] = None
    rescue_years: Optional[int] = None  # Seagate 原廠資料救援年限
    thickness_mm: Optional[float] = None
    price: Optional[int] = None  # 現在的售價
    list_price: Optional[int] = None  # 調價前的價格；沒有調價時等於 price
    variant: str = "standard"  # standard / bundle（搭機價）
    flags: List[str] = field(default_factory=list)  # low_stock / bundle_only / oem / hot
    tags: List[str] = field(default_factory=list)  # 系列以外的說明字樣，例如「監控型」
    issues: List[Dict[str, str]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(issue["level"] == "error" for issue in self.issues)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["ok"] = self.ok
        return data

    def _error(self, field_name: str, code: str) -> None:
        self.issues.append({"level": "error", "field": field_name, "code": code})

    def _warning(self, field_name: str, code: str) -> None:
        self.issues.append({"level": "warning", "field": field_name, "code": code})


def parse_line(group: str, text: str) -> HddOffer:
    offer = HddOffer(raw_text=text, group=group)

    if "�" in text or "�" in group:
        offer._warning("raw_text", "undecodable_character")

    _parse_group(offer, group)

    price_match = PRICE_RE.match(text)
    if price_match:
        head = price_match.group("head")
        first = int(price_match.group("first"))
        second = price_match.group("second")
        offer.list_price = first
        offer.price = int(second) if second else first
        if "熱賣" in price_match.group("tail"):
            offer.flags.append("hot")
    else:
        head = text
        offer._error("price", "missing")

    prefix = _PREFIX_RE.match(head)
    if prefix:
        head = head[prefix.end() :]
        if prefix.group(1) in STATUS_FLAGS:
            offer.flags.append(STATUS_FLAGS[prefix.group(1)])
        else:
            offer.variant = "bundle"

    model_match = _MODEL_RE.search(head) or _OLD_MODEL_RE.search(head)
    if model_match:
        offer.model = model_match.group(1).replace(" ", "") or None
        before, after = head[: model_match.start()], head[model_match.end() :]
    else:
        before, after = head, ""
    if offer.model is None:
        offer._error("model", "missing")

    _parse_description(offer, before)
    _parse_status(offer, after)
    _validate(offer)
    offer.flags.sort()
    return offer


def _parse_group(offer: HddOffer, group: str) -> None:
    for keyword, usage in USAGE_BY_GROUP:
        if keyword in group:
            offer.usage = usage
            break
    form_factor = _FORM_FACTOR_RE.search(group)
    if form_factor:
        offer.form_factor = form_factor.group(1)


def _parse_description(offer: HddOffer, before: str) -> None:
    """｛型號｝之前：品牌、容量、【系列】、規格。"""
    words = before.split()
    if words:
        offer.brand = words[0]

    labels = [label.strip() for label in _BRACKET_RE.findall(before)]
    if labels:
        offer.series_raw = labels[0]
        offer.tags = labels[1:]
        offer.series = official_series(offer.brand, offer.series_raw)

    specs = _BRACKET_RE.sub(" ", before)

    capacity = _CAPACITY_RE.search(specs)
    if capacity:
        amount = float(capacity.group(1))
        offer.capacity_tb = amount if capacity.group(2) == "TB" else amount / 1000

    cache = _CACHE_RE.search(specs)
    if cache:
        offer.cache_mb = int(cache.group(1))

    rpm = _RPM_RE.search(specs)
    if rpm:
        offer.rpm = int(rpm.group(1))

    # 先把「3年 Rescue」拿掉，剩下的第一個「N年」才是保固
    rescue = _RESCUE_RE.search(specs)
    if rescue:
        offer.rescue_years = int(rescue.group(1))
    warranty = _WARRANTY_RE.search(_RESCUE_RE.sub(" ", specs))
    if warranty:
        years = warranty.group(1)
        offer.warranty_years = int(years) if years.isdigit() else "一二三四五".index(years) + 1

    thickness = _THICKNESS_RE.search(specs)
    if thickness:
        offer.thickness_mm = float(thickness.group(1))

    if offer.form_factor is None:
        form_factor = _FORM_FACTOR_RE.search(specs)
        if form_factor:
            offer.form_factor = form_factor.group(1)


def _parse_status(offer: HddOffer, after: str) -> None:
    """｛型號｝之後：【販售狀態】，以及沒有括號的「裝機版」。"""
    if _BUNDLE_PRICE_RE.search(after):
        offer.variant = "bundle"
        after = _BUNDLE_PRICE_RE.sub("", after)
    for label in _BRACKET_RE.findall(after):
        label = label.strip()
        if label in STATUS_FLAGS:
            offer.flags.append(STATUS_FLAGS[label])
        else:
            offer.flags.append(label)
            offer._warning("flags", "unknown_status")

    rest = _BRACKET_RE.sub("", after).strip()
    if "裝機版" in rest:
        offer.flags.append("oem")
        rest = rest.replace("裝機版", "").strip()
    if rest:
        offer._warning("raw_text", "unparsed_text_after_model")


def _validate(offer: HddOffer) -> None:
    if offer.brand is None:
        offer._error("brand", "missing")
    elif offer.brand not in KNOWN_BRANDS:
        offer._warning("brand", "unknown")

    if offer.model is not None and not _MODEL_SHAPE_RE.match(offer.model):
        offer._error("model", "unexpected_format")

    if offer.capacity_tb is None:
        offer._error("capacity_tb", "missing")
    elif not 0.1 <= offer.capacity_tb <= 60:
        offer._error("capacity_tb", "out_of_range")

    if offer.cache_mb is None:
        offer._error("cache_mb", "missing")
    elif offer.cache_mb not in VALID_CACHE_MB:
        offer._error("cache_mb", "unexpected_value")

    if offer.rpm is None:
        offer._error("rpm", "missing")
    elif offer.rpm not in VALID_RPM:
        offer._error("rpm", "unexpected_value")

    if offer.warranty_years is None:
        offer._warning("warranty_years", "missing")  # WD Ultrastar 常常沒寫
    elif not 1 <= offer.warranty_years <= 5:
        offer._error("warranty_years", "out_of_range")

    if offer.rescue_years is not None and not 1 <= offer.rescue_years <= 5:
        offer._error("rescue_years", "out_of_range")

    for name in ("price", "list_price"):
        value = getattr(offer, name)
        if value is not None and not 300 <= value <= 300_000:
            offer._error(name, "out_of_range")

    if offer.usage is None:
        offer._error("usage", "unknown_group")
    if offer.form_factor is None:
        offer._error("form_factor", "missing")

    if offer.series_raw is None:
        offer._warning("series", "not_listed")
    elif offer.series is None and offer.series_raw not in GENERIC_LABELS:
        offer._warning("series", "unknown_nickname")
