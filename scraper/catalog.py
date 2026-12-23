"""產品規格表：遇到沒見過的型號，當場請 GPT 上網找原廠規格。

硬碟存在 data/products.json（以型號為鍵）；SSD 存在 data/ssd_products.json
（以「品牌|產品名|容量GB」為鍵）。SSD 規格表只放 AI 查到的資料，跟原價屋條目上寫的分開，
網頁上兩者分開顯示；查不到的產品可以手動加一筆（by 填 "manual"），之後就不會再查。

某一筆失敗（API 出錯、找不到、值不合理、跟原價屋條目對不上）時，把模型回傳的完整內容印出來，
繼續查下一筆，全部查完才丟 CatalogError，讓每日排程顯示失敗。每查到一筆就寫進檔案，
重跑時只會再查失敗的那幾筆，不會重複花錢。
"""
from __future__ import annotations

import http.client
import json
import os
import re
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path
from typing import Iterable, Optional

from .hdd import HddOffer
from .ssd import SsdOffer, unified

PATH = Path("data/products.json")
SSD_PATH = Path("data/ssd_products.json")
API_URL = "https://api.openai.com/v1/responses"
MODEL = "gpt-6-luna"

# 這三欄原價屋條目上也有，拿來確認 AI 找到的是同一顆硬碟
CHECKED_FIELDS = ("capacity_tb", "rpm", "cache_mb")

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["found", "official_series", "capacity_tb", "rpm", "cache_mb", "recording", "sources", "notes"],
    "properties": {
        "found": {"type": "boolean", "description": "是否找到這個型號（或它所屬的同容量機種）的原廠資料"},
        "official_series": {"type": ["string", "null"], "description": "原廠系列名，例如 IronWolf Pro"},
        "capacity_tb": {"type": ["number", "null"]},
        "rpm": {"type": ["integer", "null"]},
        "cache_mb": {"type": ["integer", "null"]},
        "recording": {"type": ["string", "null"], "enum": ["CMR", "SMR", None]},
        "sources": {"type": "array", "items": {"type": "string"}, "description": "實際用到的網址"},
        "notes": {"type": "string", "description": "不確定或有出入的地方；沒有就留空字串"},
    },
}

PROMPT = """Find the official manufacturer specifications for this internal hard drive.

Brand: {brand}
Model number: {model}
Retail listing text (from a Taiwanese retailer): {raw_text}

Use the manufacturer's own website or datasheet whenever possible. The model number may carry a
regional or packaging suffix, so match the drive family and capacity. Set a field to null when no
source states it. Do not guess. recording is the recording technology: CMR (conventional) or SMR (shingled)."""


SSD_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["found", "official_name", "nand", "dram", "tbw", "sources", "notes"],
    "properties": {
        "found": {"type": "boolean", "description": "是否找到這個產品（這個容量）的資料"},
        "official_name": {"type": ["string", "null"], "description": "原廠產品全名，例如 Samsung 990 PRO"},
        "nand": {"type": ["string", "null"], "enum": ["TLC", "QLC", "MLC", "SLC", None]},
        "dram": {"type": ["boolean", "null"], "description": "true 有 DRAM 快取；false 無 DRAM（例如用 HMB）；沒有來源寫就是 null"},
        "tbw": {"type": ["integer", "null"], "description": "這個容量的寫入壽命，單位 TB"},
        "sources": {"type": "array", "items": {"type": "string"}, "description": "實際用到的網址"},
        "notes": {"type": "string", "description": "不確定或有出入的地方；沒有就留空字串"},
    },
}

SSD_PROMPT = """Find the specifications of this SSD.

Brand: {brand}
Product: {name}
Capacity: {capacity} GB
Interface: {interface}, form factor {form_factor}
Retail listing text (from a Taiwanese retailer): {raw_text}

Use the manufacturer's own website or datasheet first. Manufacturers often do not state the NAND type
or whether there is a DRAM cache; for those two fields a well-known review or SSD database may be used.
nand is the flash type (TLC/QLC/MLC/SLC). dram is true if the drive has its own DRAM cache, false if it
is DRAM-less (for example uses HMB). tbw is the rated endurance in terabytes written for this capacity.
Set a field to null when no source states it. Do not guess, and do not copy the retail listing text.
List every URL you relied on in sources and mention conflicting sources in notes."""


# 存檔前的檢查：這幾欄會顯示在公開的網頁上，只收這裡列的值；None 代表沒查到，也收。
# API 雖然已經要求照 SCHEMA 回答，這裡不靠它，自己再確認一次。
_URL_RE = re.compile(r'https?://[^\s<>"]+')
ACCEPTED = {
    "recording": lambda value: value in SCHEMA["properties"]["recording"]["enum"],
    "nand": lambda value: value in SSD_SCHEMA["properties"]["nand"]["enum"],
    "dram": lambda value: value is None or isinstance(value, bool),
    "tbw": lambda value: value is None or (type(value) is int and 10 <= value <= 100_000),
    "sources": lambda value: isinstance(value, list) and all(isinstance(url, str) and _URL_RE.fullmatch(url) for url in value),
}


class CatalogError(RuntimeError):
    pass


def _post(body: dict) -> dict:
    request = urllib.request.Request(
        API_URL,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": "Bearer " + os.environ["OPENAI_API_KEY"],
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=300) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise CatalogError("OpenAI API 回傳 %d：%s" % (error.code, error.read().decode("utf-8", "replace")))
    except (OSError, http.client.HTTPException, ValueError) as error:  # 斷線、逾時、回應不完整
        raise CatalogError("連線 OpenAI API 失敗：%r" % error)


def lookup(offer: HddOffer) -> dict:
    """查一個型號的規格。回傳通過比對的規格；任何不對勁都丟 CatalogError。"""
    response = _post(
        {
            "model": MODEL,
            "reasoning": {"effort": "low"},
            "tools": [{"type": "web_search"}],
            "tool_choice": "required",
            "input": PROMPT.format(brand=offer.brand, model=offer.model, raw_text=offer.raw_text),
            "text": {"format": {"type": "json_schema", "name": "hdd_spec", "strict": True, "schema": SCHEMA}},
        }
    )

    spec, fail = _answer(response, SCHEMA, offer.model, offer.raw_text)
    for name in CHECKED_FIELDS:
        found, listed = spec[name], getattr(offer, name)
        if found is not None and found != listed:
            raise fail("%s 對不上：AI 找到 %s，原價屋條目是 %s" % (name, found, listed))

    print("  %s：%s／%s／%s" % (offer.model, spec["official_series"], spec["recording"], _usage(response)))
    del spec["found"]
    return dict(spec, brand=offer.brand, model=offer.model, checked=date.today().isoformat(), by=MODEL)


def lookup_ssd(offer: SsdOffer) -> dict:
    """查一個 SSD 產品（某個容量）的規格。AI 查到的顆粒跟原價屋寫的不同時照樣收下，網頁上兩個都顯示。"""
    response = _post(
        {
            "model": MODEL,
            "reasoning": {"effort": "low"},
            "tools": [{"type": "web_search"}],
            "tool_choice": "required",
            "input": SSD_PROMPT.format(
                brand=offer.brand, name=offer.name, capacity=offer.capacity_gb,
                interface=offer.interface, form_factor=offer.form_factor, raw_text=offer.raw_text,
            ),
            "text": {"format": {"type": "json_schema", "name": "ssd_spec", "strict": True, "schema": SSD_SCHEMA}},
        }
    )
    spec, _ = _answer(response, SSD_SCHEMA, offer.key, offer.raw_text)
    print("  %s：%s／DRAM %s／%s TBW／%s" % (offer.key, spec["nand"], spec["dram"], spec["tbw"], _usage(response)))
    del spec["found"]
    return dict(spec, checked=date.today().isoformat(), by=MODEL)


def _answer(response: dict, schema: dict, label: str, raw_text: str):
    """從 API 回應取出結構化結果，確認每一欄都是合理的值；不對勁就丟出附上完整回應的 CatalogError。"""

    def fail(reason: str) -> CatalogError:
        return CatalogError(
            "%s 查詢失敗：%s\n原價屋條目：%s\nAPI 完整回應：\n%s"
            % (label, reason, raw_text, json.dumps(response, ensure_ascii=False, indent=2))
        )

    texts = [
        part["text"]
        for item in response.get("output", [])
        if item.get("type") == "message"
        for part in item.get("content", [])
        if part.get("type") == "output_text"
    ]
    if len(texts) != 1:
        raise fail("回應裡沒有恰好一段結果文字（status=%s）" % response.get("status"))
    try:
        spec = json.loads(texts[0])
    except ValueError:
        raise fail("結果不是合法的 JSON")
    if not isinstance(spec, dict) or not set(schema["required"]) <= spec.keys():
        raise fail("結果缺少欄位")
    if not spec["found"]:
        raise fail("AI 表示找不到")
    for name, accepted in ACCEPTED.items():
        if name in spec and not accepted(spec[name]):
            raise fail("%s 不是合理的值：%r" % (name, spec[name]))
    if not spec["sources"]:
        raise fail("沒有附來源網址")
    return spec, fail


def _usage(response: dict) -> str:
    usage = response.get("usage", {})
    searches = sum(1 for item in response.get("output", []) if item.get("type") == "web_search_call")
    return "搜尋 %d 次，輸入 %s、輸出 %s tokens" % (searches, usage.get("input_tokens"), usage.get("output_tokens"))


def update(offers: Iterable[HddOffer], path: Path = PATH, limit: Optional[int] = None) -> int:
    """幫還不在規格表裡的型號查規格。回傳這次新增了幾個型號。"""
    products = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    new = {}
    for offer in offers:
        if not offer.ok:
            continue  # 看不懂的品項由 parse --strict 回報
        if offer.model not in products:
            new.setdefault(offer.model, offer)  # 同型號的搭機價只查一次

    todo = list(new.values())[:limit]
    print("規格表已有 %d 個型號，新型號 %d 個，這次查 %d 個" % (len(products), len(new), len(todo)))
    return _run(todo, products, path, lambda offer: offer.model, lookup)


def update_ssd(offers: Iterable[SsdOffer], path: Path = SSD_PATH, limit: Optional[int] = None) -> int:
    """幫還不在 SSD 規格表裡的產品（品牌|產品名|容量）查規格。回傳這次新增了幾筆。"""
    products = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    known = {unified(key) for key in products}
    new = {}
    for offer in offers:
        if not offer.ok:
            continue  # 看不懂的品項由 parse --strict 回報
        if unified(offer.key) not in known:
            new.setdefault(unified(offer.key), offer)  # 有無散熱片、搭機價、寫法不同都算同一筆，只查一次

    todo = list(new.values())[:limit]
    print("SSD 規格表已有 %d 筆，新產品 %d 筆，這次查 %d 筆" % (len(products), len(new), len(todo)))
    return _run(todo, products, path, lambda offer: offer.key, lookup_ssd)


def _run(todo, products: dict, path: Path, key, find) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    failed = []
    for offer in todo:
        try:
            products[key(offer)] = find(offer)
        except CatalogError as error:
            print("  [失敗] %s\n%s" % (key(offer), error))
            failed.append(key(offer))
            continue
        # 每查到一筆就存檔：後面的失敗時，前面花錢查到的不會白費
        path.write_text(json.dumps(products, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if failed:
        raise CatalogError("%d 筆查不到規格：%s" % (len(failed), "、".join(failed)))
    return len(todo)
