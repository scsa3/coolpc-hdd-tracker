"""命令列入口。

    python -m scraper fetch                 抓今天的估價頁，存成快照
    python -m scraper parse [快照路徑]      解析快照裡的硬碟（預設用最新的快照）
        -o 檔名                             把結果寫成 JSON
        --strict                            有任何一筆解析失敗就回傳非 0（給排程用）
    python -m scraper catalog [快照路徑]    幫沒見過的型號上網查規格，寫進 data/products.json
        --limit N                           這次最多查 N 個新型號
                                            需要環境變數 OPENAI_API_KEY；任何一筆查詢失敗就整次中止
    python -m scraper site -o 檔名 [快照路徑]  用快照的報價和規格表產生比價網頁
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import catalog, extract, fetch, hdd, site


def cmd_fetch(args: argparse.Namespace) -> int:
    raw = fetch.download()
    fetch.check_page(raw)
    path = fetch.save_snapshot(raw, Path(args.dir))
    print("已存快照：%s（原始 %d bytes）" % (path, len(raw)))
    return 0


def _load_offers(args: argparse.Namespace):
    path = Path(args.snapshot) if args.snapshot else fetch.latest_snapshot(Path(args.dir))
    page = fetch.load_snapshot(path)
    return path, [hdd.parse_line(o.group, o.text) for o in extract.hdd_products(page)]


def cmd_catalog(args: argparse.Namespace) -> int:
    if not os.environ.get("OPENAI_API_KEY"):
        print("錯誤：沒有設定環境變數 OPENAI_API_KEY，無法上網查規格", file=sys.stderr)
        return 2
    path, offers = _load_offers(args)
    print("快照：%s" % path)
    added = catalog.update(offers, limit=args.limit)
    print("規格表新增 %d 個型號：%s" % (added, catalog.PATH))
    return 0


def cmd_parse(args: argparse.Namespace) -> int:
    path, offers = _load_offers(args)
    failed = [offer for offer in offers if not offer.ok]

    print("快照：%s" % path)
    print("硬碟品項：%d 筆，解析成功 %d 筆，需要處理 %d 筆" % (len(offers), len(offers) - len(failed), len(failed)))
    for offer in failed:
        codes = ", ".join("%s:%s" % (i["field"], i["code"]) for i in offer.issues if i["level"] == "error")
        print("  [失敗] %s  ← %s" % (offer.raw_text, codes))
    warnings = [(offer, i) for offer in offers for i in offer.issues if i["level"] == "warning"]
    for offer, issue in warnings:
        print("  [提醒] %s:%s  %s" % (issue["field"], issue["code"], offer.raw_text))

    if args.output:
        result = {
            "snapshot": path.name,
            "count": len(offers),
            "failed": len(failed),
            "items": [offer.to_dict() for offer in offers],
        }
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("已寫入 %s" % args.output)

    return 1 if (args.strict and failed) else 0


def cmd_site(args: argparse.Namespace) -> int:
    path, offers = _load_offers(args)
    products = json.loads(catalog.PATH.read_text(encoding="utf-8")) if catalog.PATH.exists() else {}
    day = path.name[:10]  # 快照檔名開頭就是台灣時間的日期
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(site.build(offers, products, day), encoding="utf-8")
    print("已產生網頁：%s（%s，%d 筆）" % (output, day, len(offers)))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="scraper", description="原價屋硬碟價格爬蟲")
    parser.add_argument("--dir", default=str(fetch.SNAPSHOT_DIR), help="快照資料夾（預設 snapshots）")
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("fetch", help="抓今天的估價頁，存成快照").set_defaults(run=cmd_fetch)

    parse = commands.add_parser("parse", help="解析快照裡的硬碟")
    parse.add_argument("snapshot", nargs="?", help="快照路徑；省略時用最新的")
    parse.add_argument("-o", "--output", help="把結果寫成 JSON")
    parse.add_argument("--strict", action="store_true", help="有解析失敗就回傳非 0")
    parse.set_defaults(run=cmd_parse)

    lookup = commands.add_parser("catalog", help="幫沒見過的型號上網查規格")
    lookup.add_argument("snapshot", nargs="?", help="快照路徑；省略時用最新的")
    lookup.add_argument("--limit", type=int, help="這次最多查幾個新型號（預設不限）")
    lookup.set_defaults(run=cmd_catalog)

    page = commands.add_parser("site", help="產生比價網頁")
    page.add_argument("snapshot", nargs="?", help="快照路徑；省略時用最新的")
    page.add_argument("-o", "--output", required=True, help="網頁要寫到哪個檔案")
    page.set_defaults(run=cmd_site)

    args = parser.parse_args()
    try:
        return args.run(args)
    except (fetch.FetchError, extract.PageStructureError) as error:
        print("錯誤：%s" % error, file=sys.stderr)
        return 2
    except catalog.CatalogError as error:
        # 查規格失敗：印出完整紀錄（含 API 回應），整次執行中止
        print("錯誤：%s" % error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
