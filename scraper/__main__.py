"""命令列入口。

    python -m scraper fetch                 抓今天的估價頁，存成快照
    python -m scraper parse [快照路徑]      解析快照裡的硬碟（預設用最新的快照）
        -o 檔名                             把結果寫成 JSON
        --strict                            有任何一筆解析失敗就回傳非 0（給排程用）
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import extract, fetch, hdd


def cmd_fetch(args: argparse.Namespace) -> int:
    raw = fetch.download()
    fetch.check_page(raw)
    path = fetch.save_snapshot(raw, Path(args.dir))
    print("已存快照：%s（原始 %d bytes）" % (path, len(raw)))
    return 0


def cmd_parse(args: argparse.Namespace) -> int:
    path = Path(args.snapshot) if args.snapshot else fetch.latest_snapshot(Path(args.dir))
    page = fetch.load_snapshot(path)
    offers = [hdd.parse_line(o.group, o.text) for o in extract.hdd_products(page)]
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

    args = parser.parse_args()
    try:
        return args.run(args)
    except (fetch.FetchError, extract.PageStructureError) as error:
        print("錯誤：%s" % error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
