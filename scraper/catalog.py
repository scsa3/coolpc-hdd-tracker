"""產品規格表：遇到沒見過的型號，當場請 GPT 上網找原廠規格，找到才繼續。

任何一步失敗（API 出錯、找不到、跟原價屋條目對不上）都直接丟例外，
把模型回傳的完整內容印出來，整次執行中止。已經查到的型號在中止前就寫進檔案了，
修好之後重跑會從中斷的地方繼續，不會重複花錢。
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path
from typing import Iterable, Optional

from .hdd import HddOffer

PATH = Path("data/products.json")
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

    def fail(reason: str) -> CatalogError:
        return CatalogError(
            "%s 查詢失敗：%s\n原價屋條目：%s\nAPI 完整回應：\n%s"
            % (offer.model, reason, offer.raw_text, json.dumps(response, ensure_ascii=False, indent=2))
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

    if not spec["found"]:
        raise fail("AI 表示找不到這個型號")
    if not spec["sources"]:
        raise fail("沒有附來源網址")
    for name in CHECKED_FIELDS:
        found, listed = spec[name], getattr(offer, name)
        if found is not None and found != listed:
            raise fail("%s 對不上：AI 找到 %s，原價屋條目是 %s" % (name, found, listed))

    usage = response.get("usage", {})
    searches = sum(1 for item in response["output"] if item.get("type") == "web_search_call")
    print(
        "  %s：%s／%s／搜尋 %d 次，輸入 %s、輸出 %s tokens"
        % (offer.model, spec["official_series"], spec["recording"], searches, usage.get("input_tokens"), usage.get("output_tokens"))
    )
    del spec["found"]
    return dict(spec, brand=offer.brand, model=offer.model, checked=date.today().isoformat(), by=MODEL)


def update(offers: Iterable[HddOffer], path: Path = PATH, limit: Optional[int] = None) -> int:
    """幫還不在規格表裡的型號查規格。回傳這次新增了幾個型號。"""
    products = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    new = {}
    for offer in offers:
        if not offer.ok:
            raise CatalogError("條目解析失敗，無法查規格：%s %s" % (offer.raw_text, offer.issues))
        if offer.model not in products:
            new.setdefault(offer.model, offer)  # 同型號的搭機價只查一次

    todo = list(new.values())[:limit]
    print("規格表已有 %d 個型號，新型號 %d 個，這次查 %d 個" % (len(products), len(new), len(todo)))
    path.parent.mkdir(parents=True, exist_ok=True)
    for offer in todo:
        products[offer.model] = lookup(offer)
        # 每查到一筆就存檔：後面的型號失敗時，前面花錢查到的不會白費
        path.write_text(json.dumps(products, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return len(todo)
