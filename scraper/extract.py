"""從估價頁 HTML 抽出各分類的下拉選單品項。

估價頁是一張大表格，每個分類一列：
    <TD class=t>分類名稱<TD noWrap><SELECT name=nN ...> <OPTGROUP LABEL='群組'> <OPTION ...>品項文字 ...
分類一律用「名稱關鍵字」找，不用位置，因為原價屋會調整分類順序。
"""
from __future__ import annotations

import html as html_lib
import re
from dataclasses import dataclass
from typing import Dict, List

ENCODING = "cp950"

HDD_CATEGORY_KEYWORD = "傳統內接硬碟"
SSD_CATEGORY_KEYWORD = "固態硬碟"


class PageStructureError(Exception):
    """頁面結構跟預期不同（多半是原價屋改版）。"""


@dataclass(frozen=True)
class Option:
    group: str  # 所屬 OPTGROUP 的標題，例如「3.5吋 SATA3 NAS碟」
    value: str  # OPTION 的 value
    css_class: str  # OPTION 的 class（r=熱賣、g=價格異動）
    text: str  # 品項文字，已還原 HTML entity

    @property
    def is_product(self) -> bool:
        """有標價的才是商品；標題列、公告列都沒有 $。"""
        return bool(re.search(r"\$\d", self.text))


# 品項文字結尾的價格，硬碟和 SSD 共用。first 是調價前的價格，second 是現在的售價（沒調價就沒有 second）：
#     …【三年保】, $2400↘$1988 ◆ ★ 熱賣
# 逗號偶爾會打到箭頭後面，變成「… $2400↘, $1988」，所以有箭頭時前面可以沒有逗號。
PRICE_RE = re.compile(
    r"^(?P<head>.*?)(?:,|(?=\s*\$\d+\s*[↘↗]))\s*\$(?P<first>\d+)"
    r"(?:\s*[↘↗]\s*,?\s*\$(?P<second>\d+))?(?P<tail>[^$]*)$"
)

_CATEGORY_RE = re.compile(
    r"<TD class=t>([^<]*)<TD noWrap>\s*<SELECT[^>]*\bname=n(\d+)[^>]*>(.*?)</SELECT>",
    re.S | re.I,
)
_TOKEN_RE = re.compile(
    r"<OPTGROUP\s+LABEL=(['\"])(?P<group>.*?)\1"
    r"|<OPTION(?P<attrs>[^>]*)>(?P<text>[^<\r\n]*)",
    re.I,
)
_ATTR_RE = re.compile(r"\b(value|class)=['\"]?([^\s'\">]+)", re.I)


def decode(raw: bytes) -> str:
    """估價頁是 Big5（CP950）。解不出來的字元換成 U+FFFD，由後面的檢查抓出來。"""
    return raw.decode(ENCODING, errors="replace")


def list_categories(page: str) -> Dict[str, str]:
    """回傳 {分類名稱: 該分類 <SELECT> 的內容}。"""
    return {
        html_lib.unescape(m.group(1)).strip(): m.group(3)
        for m in _CATEGORY_RE.finditer(page)
    }


def category_options(page: str, keyword: str) -> List[Option]:
    """抽出名稱含 keyword 的那個分類的所有選項（含非商品列）。"""
    categories = list_categories(page)
    matches = [name for name in categories if keyword in name]
    if len(matches) != 1:
        raise PageStructureError(
            "找分類「%s」時得到 %d 個結果：%s；頁面上的分類有：%s"
            % (keyword, len(matches), matches, list(categories))
        )
    options: List[Option] = []
    group = ""
    for m in _TOKEN_RE.finditer(categories[matches[0]]):
        if m.group("group") is not None:
            group = html_lib.unescape(m.group("group")).strip()
            continue
        attrs = {k.lower(): v for k, v in _ATTR_RE.findall(m.group("attrs"))}
        options.append(
            Option(
                group=group,
                value=attrs.get("value", ""),
                css_class=attrs.get("class", ""),
                text=html_lib.unescape(m.group("text")).strip(),
            )
        )
    return options


def hdd_products(page: str) -> List[Option]:
    """硬碟分類裡有標價的品項。"""
    products = [o for o in category_options(page, HDD_CATEGORY_KEYWORD) if o.is_product]
    if not products:
        raise PageStructureError("硬碟分類裡找不到任何有標價的品項")
    return products


def ssd_products(page: str) -> List[Option]:
    """SSD 分類裡有標價的品項。"""
    products = [o for o in category_options(page, SSD_CATEGORY_KEYWORD) if o.is_product]
    if not products:
        raise PageStructureError("SSD 分類裡找不到任何有標價的品項")
    return products
