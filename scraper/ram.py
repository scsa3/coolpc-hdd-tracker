"""把一行記憶體品項文字拆成結構化欄位。

條目的寫法換過好幾次，同一組記憶體在不同時期長這樣：

    威剛 32GB(雙通16GB*2) DDR5 6000 XPG Lancer Blade RGB(矮版)/CL30黑【雙參數】, $3299 ◆ ★ 熱賣   （2025 年）
    威剛 32G(雙通16G*2)D5-6000/CL30 LancerBlade矮RGB黑｛AX5U6000C3016G-DTLABRBK｝, $19099 ◆ ★   （2026 年 12 月）

料號有時寫、有時不寫，所以價格歷史不用料號當鍵，用規格組成（見 RamOffer.model）。料號只拿來補條目沒寫的欄位。
桌上型／筆電／伺服器和 DDR 代數從群組標題判斷。CL 只有部分條目有寫，沒寫的就是 None，不算錯誤。
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional

from .extract import PRICE_RE

# 正式品牌名 → 條目裡可能出現的寫法
BRANDS = [
    ("ADATA", ["威剛", "ADATA"]),
    ("Kingston", ["金士頓", "Kingston"]),
    ("UMAX", ["UMAX"]),
    ("Crucial", ["美光", "Micron", "Crucial"]),
    ("G.Skill", ["芝奇", "G.SKILL"]),
    ("Corsair", ["海盜船", "Corsair"]),
    ("KLEVV", ["KLEVV", "科賦"]),
    ("Acer", ["宏碁", "Acer"]),
    ("TeamGroup", ["十銓", "T-Create", "T-Force"]),
    ("Biwin", ["佰維", "Biwin"]),
    ("Origin Code", ["Origin code"]),
    ("Samsung", ["三星", "Samsung"]),
]

# 產品系列：(品牌, 系列名, 條目或料號裡的寫法)，由上往下第一個符合的算數。
# 沒有系列名的是一般款，例如「UMAX 單條8GB DDR5-5600」。
# 芝奇的料號尾碼最可靠（中文名「烈焰槍」就同時用在 Flare X5 和 Ripjaws M5 Neo），所以先看尾碼。
SERIES = [(brand, name, re.compile(pattern, re.I)) for brand, name, pattern in [
    ("ADATA", "Lancer ROG", r"ROG|RO姬|吹雪"),
    ("ADATA", "Lancer Blade", r"Lancer\s*Blade|-[SD]TLAB"),
    ("ADATA", "Lancer", r"Lancer|-[SD]CLA"),
    ("ADATA", "XPG D50", r"\bD50\b"),
    ("ADATA", "XPG D10", r"\bD10"),
    ("Kingston", "FURY Renegade", r"Renegade"),
    ("Kingston", "FURY Beast", r"Beast|獸獵|KF\d{3}C\d\dBB"),
    ("Crucial", "Pro OC", r"\bPRO\b"),
    ("G.Skill", "Trident Z5 Royal Neo", r"-TR5N"),
    ("G.Skill", "Trident Z5 Royal", r"-TR5"),
    ("G.Skill", "Trident Z5 Neo", r"-TZ5N|焰鋒戟"),
    ("G.Skill", "Trident Z5", r"-TZ5|幻鋒戟"),
    ("G.Skill", "Flare X5", r"-FX5|Flare\s*X5"),
    ("G.Skill", "Ripjaws M5 Neo", r"-RM5N"),
    ("G.Skill", "Ripjaws M5", r"-RM5|Ripjaws\s*M5"),
    ("G.Skill", "Ripjaws S5", r"-RS5|Ripjaws\s*S5"),
    ("G.Skill", "Ripjaws V", r"Ripjaws\s*V"),
    ("G.Skill", "Trident Z Royal", r"GTR[SG]"),
    ("G.Skill", "Trident Z Neo", r"GTZN|[焰燄]光戟"),
    ("G.Skill", "Trident Z", r"GTZR|幻光戟"),
    ("G.Skill", "Zeta R5 Neo", r"-ZR5N|ZETA R5 NEO"),
    ("G.Skill", "Zeta R5", r"-ZR5|ZETA R5"),
    ("G.Skill", "G5 Neo", r"-G5N|G5 NEO"),
    ("G.Skill", "G5", r"-G5|G5"),
    ("Corsair", "Dominator Titanium", r"DOMINATOR"),
    ("Corsair", "Vengeance", r"VENGEANCE"),
    ("KLEVV", "BOLT XR", r"BOLT\s*XR"),
    ("KLEVV", "BOLT X", r"BOLT\s*X"),
    ("KLEVV", "BOLT V", r"BOLT\s*V"),
    ("KLEVV", "CRAS XR5", r"CRAS\s*XR5"),
    ("KLEVV", "CRAS V", r"CRAS\s*V"),
    ("KLEVV", "URBANE V", r"URBANE\s*V"),
    ("Acer", "Predator Pallas II", r"Pallas"),
    ("Acer", "Predator Vesta II", r"Vesta"),
    ("Acer", "Predator Hermes", r"Hermes"),
    ("Acer", "Predator Hera OC Lab", r"hera OC Lab"),
    ("Acer", "Predator Hera", r"hera"),
    ("Acer", "HT200", r"HT200"),
    ("TeamGroup", "T-Force Vulcan Eco", r"Vulcan ECO"),
    ("TeamGroup", "T-Force Vulcan", r"Vulcan"),
    ("TeamGroup", "T-Force Delta", r"Delta"),
    ("TeamGroup", "T-Create Expert", r"T-Create"),
    ("TeamGroup", "T-Force Xtreem ARGB", r"XTREEM ARGB"),
    ("TeamGroup", "T-Force Xtreem", r"XTREEM"),
    ("TeamGroup", "Elite", r"ELITE"),
    ("Biwin", "Black Opal DW100 OC Lab", r"DW100 OC Lab"),
    ("Biwin", "Black Opal DW100", r"DW100"),
    ("Biwin", "Black Opal HX100", r"HX100"),
    ("Origin Code", "Vortex", r"Vortex"),
]]

# 這幾個系列都有 RGB，條目不一定會寫
ALWAYS_RGB = {"Trident Z", "Trident Z Neo", "Trident Z Royal", "Trident Z5 Royal", "Trident Z5 Royal Neo"}

USES = [("桌上型", "desktop"), ("筆記型", "laptop"), ("伺服器", "server")]

# 顏色：先找到的算數，兩個字的要排在一個字的前面
COLORS = [
    ("黑銀", "黑銀"), ("銀白", "銀白"), ("粉紅", "粉紅"), ("曜石黑", "黑"), ("晶燦白", "白"), ("鏡面", "鏡面"),
    ("黑", "黑"), ("白", "白"), ("銀", "銀"), ("金", "金"), ("灰", "灰"), ("紅", "紅"), ("Beast Black", "黑"), ("Beast White", "白"),
]

_PART_RE = re.compile(r"(?<![A-Z0-9])(?:F[345]-|A[DX][345][A-Z]\d|K(?:F|VR|SM)\d|CM[A-Z]\d|TED\d)[A-Z0-9]+(?:[-/][A-Z0-9]+)?")
_PART_CL_RES = [
    re.compile(r"^F[345]-\d{4,5}[A-Z](\d\d)"),  # F5-6000J3040G32GX2-TZ5NR
    re.compile(r"^AX5[A-Z]\d{4}C(\d\d)"),  # AX5U6000C3016G-DTLABRBK
    re.compile(r"^A[DX]4[A-Z]\d{5}\d{1,2}G(\d\d)"),  # AX4U3200716G16A-DB10
    re.compile(r"^K(?:F\d{3}C|(?:VR|SM)\d\d[A-Z])(\d\d)"),  # KF432C16BB/8、KVR56S46BS8-16
    re.compile(r"^CM[A-Z].*\d{4}[CZ](\d\d)"),  # CMK32GX5M2E6000Z36
]
_KIT_RE = re.compile(r"(\d+)\s*GB?\s*[*xX]\s*(\d)(?![0-9A-Z])")  # 16GB*2、24GBx2；不含料號 CMK16GX5M1
_SIZE_RE = re.compile(r"(\d+)\s*GB?(?![A-Za-z0-9])")
_SPEED_RES = [re.compile(r"D(?:DR)?[345]L?\s*-?\s*(\d{4,5})(?!\d)"), re.compile(r"(\d{4,5})\s*M(?:T/s|Hz)")]
_CL_RE = re.compile(r"(?<![A-Za-z0-9])CL?\s*(\d\d)(?!\d)|CL\s*(\d\d)(?!\d)")
_CHIPS_RE = re.compile(r"\(\s*(\d{3,4})\s*\*\s*8\s*\)")
_BUNDLE_RE = re.compile(r"組裝價|搭機價|裝機價|搭購價|搭NB價|搭主板價|~組裝~")
_STICK_SIZES = {2, 4, 8, 12, 16, 24, 32, 48, 64, 96, 128, 256}


@dataclass
class RamOffer:
    raw_text: str
    group: str
    brand: Optional[str] = None
    series: Optional[str] = None  # 產品系列；一般款沒有
    part: Optional[str] = None  # 原廠料號，條目有寫才有
    use: Optional[str] = None  # desktop / laptop / server
    generation: Optional[int] = None  # 3 / 4 / 5
    capacity_gb: Optional[int] = None  # 整組的總容量
    sticks: Optional[int] = None  # 一組幾條
    speed: Optional[int] = None  # MT/s
    cl: Optional[int] = None
    color: Optional[str] = None
    rgb: bool = False
    ecc: Optional[str] = None  # ecc（UDIMM）/ reg（RDIMM），伺服器用的才有
    chips: Optional[int] = None  # 顆粒組織，1024 代表 1024*8。舊主機板會挑，只有 DDR3、DDR4 有寫
    price: Optional[int] = None
    list_price: Optional[int] = None
    variant: str = "standard"  # standard / bundle（組裝價、搭機價）
    flags: List[str] = field(default_factory=list)  # bundle_only / to_order / gift / hot
    issues: List[Dict[str, str]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(issue["level"] == "error" for issue in self.issues)

    @property
    def model(self) -> str:
        """價格歷史的鍵：品牌、系列和規格都相同，就是同一個產品。

        幾種寫法前後不一致的，在這裡統一，不影響網頁上顯示的欄位。
        """
        cl, color = self.cl, self.color
        if cl is None and self.generation == 4 and self.use == "desktop":
            # UMAX、十銓的 DDR4 以前沒寫 CL，2026 年 6 月起同一款陸續補上的是這幾個值
            cl = {2400: 17, 2666: 19, 3200: 16 if "超頻" in self.raw_text else 22}.get(self.speed)
        if self.brand == "Corsair" and color == "灰":  # 同一個料號，有時寫灰、有時寫黑
            color = "黑"
        parts = [self.brand, self.series, self.use, "DDR%s" % self.generation, "%s/%s" % (self.capacity_gb, self.sticks),
                 self.speed, cl, self.chips, color, "RGB" if self.rgb else None]
        # 芝奇 CL36 有 36-36 和 36-48 兩種時序，價格不同；伺服器記憶體用不同廠的顆粒，價格也不同
        timings = re.match(r"F[345]-\d+[A-Z](\d{4})", self.part or "")
        maker = re.search(r"Hynix|Micron|Samsung", self.raw_text) if self.use == "server" else None
        parts += [self.ecc, timings and timings.group(1), maker and maker.group(0)]
        return "|".join("" if p is None else str(p) for p in parts)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["ok"] = self.ok
        return data

    def _issue(self, level: str, field_name: str, code: str) -> None:
        self.issues.append({"level": level, "field": field_name, "code": code})


def parse_line(group: str, text: str) -> RamOffer:
    offer = RamOffer(raw_text=text, group=group)
    offer.use = next((use for word, use in USES if word in group), None)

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

    generation = re.search(r"DDR([345])", group) or re.search(r"\bD(?:DR)?([345])L?\s*-?\s*\d{4}", head)
    offer.generation = int(generation.group(1)) if generation else None
    part = _PART_RE.search(head)
    offer.part = part.group(0) if part else None

    _parse_name(offer, head)
    _parse_specs(offer, head)

    if _BUNDLE_RE.search(head):
        offer.variant = "bundle"
    elif re.search(r"限組裝|限搭", head):
        offer.flags.append("bundle_only")
    if "客訂" in head or "by order" in head:
        offer.flags.append("to_order")
    if "送" in head:
        offer.flags.append("gift")

    _validate(offer)
    offer.flags.sort()
    return offer


def _parse_name(offer: RamOffer, head: str) -> None:
    offer.brand = next((brand for brand, words in BRANDS if any(w.lower() in head.lower() for w in words)), None)
    if offer.brand is None and head.split():
        offer.brand = head.replace("｛", " ").split()[0]
        offer._issue("warning", "brand", "unknown")
    offer.series = next((name for brand, name, pattern in SERIES if brand == offer.brand and pattern.search(head)), None)

    offer.rgb = "RGB" in head.upper() or offer.series in ALWAYS_RGB
    label = head.split("▼")[0].replace("金士頓", "")
    offer.color = next((color for word, color in COLORS if word in label), None)


def _parse_specs(offer: RamOffer, head: str) -> None:
    kit, size = _KIT_RE.search(head), _SIZE_RE.search(head)
    if kit:
        offer.sticks = int(kit.group(2))
        offer.capacity_gb = int(kit.group(1)) * offer.sticks
        # 前面寫的總容量偶爾打錯，例如「16GB(雙通16GB*2)」，以每條容量為準；「ZETA R5128G」是 R5 和 128G 黏在一起
        if size and size.start() < kit.start() and not size.group(1).endswith(str(offer.capacity_gb)):
            offer._issue("warning", "capacity_gb", "mismatch")
    elif size:
        offer.sticks, offer.capacity_gb = 1, int(size.group(1))

    speed = next(filter(None, (pattern.search(head) for pattern in _SPEED_RES)), None)
    offer.speed = int(speed.group(1)) if speed else None

    cl = _CL_RE.search(head)
    if not cl and offer.part:
        cl = next(filter(None, (pattern.search(offer.part) for pattern in _PART_CL_RES)), None)
    offer.cl = int(next(filter(None, cl.groups()))) if cl else None

    if offer.use == "server":
        # 條目寫了 ECC 就看條目，因為有時會放錯群組；芝奇料號 F5-6000R… 的 R 就是 RDIMM
        label = head if "ECC" in head else offer.group
        registered = re.search(r"\bReg\b|R-?DIMM", label, re.I) or re.match(r"F[345]-\d+R", offer.part or "")
        offer.ecc = "reg" if registered else "ecc"

    chips = _CHIPS_RE.search(head)
    offer.chips = int(chips.group(1)) if chips else None


def _validate(offer: RamOffer) -> None:
    for name in ("use", "generation", "capacity_gb", "speed"):
        if getattr(offer, name) is None:
            offer._issue("error", name, "missing")
    if offer.capacity_gb is not None and offer.capacity_gb / offer.sticks not in _STICK_SIZES:
        offer._issue("error", "capacity_gb", "out_of_range")
    if offer.speed is not None and not 1066 <= offer.speed <= 12000:
        offer._issue("error", "speed", "out_of_range")
    for name in ("price", "list_price"):
        value = getattr(offer, name)
        if value is not None and not 200 <= value <= 1_000_000:
            offer._issue("error", name, "out_of_range")
    if offer.cl is not None and not 9 <= offer.cl <= 70:
        offer._issue("warning", "cl", "out_of_range")
