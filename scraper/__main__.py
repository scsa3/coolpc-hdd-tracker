"""命令列入口。

    python -m scraper fetch                 抓今天的估價頁，存成快照
    python -m scraper parse [快照路徑]      解析快照裡的硬碟、SSD、記憶體、主機板和 CPU（預設用最新的快照）
        -o 檔名                             把結果寫成 JSON
        --strict                            有任何一筆解析失敗就回傳非 0（給排程用）
    python -m scraper catalog [快照路徑]    幫沒見過的硬碟型號、SSD 產品、主機板、CPU 上網查規格，寫進
                                            data/products.json、data/ssd_products.json、data/mb_products.json、
                                            data/cpu_products.json
        --limit N                           硬碟、SSD、主機板、CPU 這次各最多查 N 個
                                            需要環境變數 OPENAI_API_KEY；查不到的先跳過，最後回傳非 0
    python -m scraper site -o 資料夾 [快照路徑]  產生比價網頁：硬碟頁 index.html、SSD 頁 ssd.html、
                                            記憶體頁 ram.html、主機板頁 mb.html、CPU 頁 cpu.html、
                                            硬碟歷史價格頁 history.html；看不懂的品項不列出
    python -m scraper history [型號 ...]    硬碟的歷史價格；不給型號就列出全部型號的漲跌
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import catalog, cpu, extract, fetch, hdd, history, mb, ram, site, ssd


def cmd_fetch(args: argparse.Namespace) -> int:
    raw = fetch.download()
    fetch.check_page(raw)
    path = fetch.save_snapshot(raw, Path(args.dir))
    print("已存快照：%s（原始 %d bytes）" % (path, len(raw)))
    return 0


def _load_page(args: argparse.Namespace):
    path = Path(args.snapshot) if args.snapshot else fetch.latest_snapshot(Path(args.dir))
    return path, fetch.load_snapshot(path)


def _load_offers(args: argparse.Namespace):
    path, page = _load_page(args)
    return path, [hdd.parse_line(o.group, o.text) for o in extract.hdd_products(page)]


def _ssd_offers(page: str):
    return [ssd.parse_line(o.group, o.text) for o in extract.ssd_products(page)]


def _ram_offers(page: str):
    return [ram.parse_line(o.group, o.text) for o in extract.ram_products(page)]


def _mb_offers(page: str):
    return mb.single_boards(mb.parse_line(o.group, o.text) for o in extract.mb_products(page))


def _cpu_offers(page: str):
    return cpu.single_cpus(cpu.parse_line(o.group, o.text) for o in extract.cpu_products(page))


def cmd_catalog(args: argparse.Namespace) -> int:
    if not os.environ.get("OPENAI_API_KEY"):
        print("錯誤：沒有設定環境變數 OPENAI_API_KEY，無法上網查規格", file=sys.stderr)
        return 2
    path, page = _load_page(args)
    print("快照：%s" % path)
    hdd_offers = [hdd.parse_line(o.group, o.text) for o in extract.hdd_products(page)]
    errors = []
    # 前面的分類有查不到的，後面的還是照查
    for update, offers, table in (
        (catalog.update, hdd_offers, catalog.PATH),
        (catalog.update_ssd, _ssd_offers(page), catalog.SSD_PATH),
        (catalog.update_mb, _mb_offers(page), catalog.MB_PATH),
        (catalog.update_cpu, _cpu_offers(page), catalog.CPU_PATH),
    ):
        try:
            print("新增 %d 筆：%s" % (update(offers, limit=args.limit), table))
        except catalog.CatalogError as error:
            errors.append(str(error))
    if errors:
        raise catalog.CatalogError("；".join(errors))
    return 0


def _report(label: str, offers: list) -> list:
    failed = [offer for offer in offers if not offer.ok]
    print("%s：%d 筆，解析成功 %d 筆，需要處理 %d 筆" % (label, len(offers), len(offers) - len(failed), len(failed)))
    for offer in failed:
        codes = ", ".join("%s:%s" % (i["field"], i["code"]) for i in offer.issues if i["level"] == "error")
        print("  [失敗] %s  ← %s" % (offer.raw_text, codes))
    for offer in offers:
        for issue in offer.issues:
            if issue["level"] == "warning":
                print("  [提醒] %s:%s  %s" % (issue["field"], issue["code"], offer.raw_text))
    return failed


def cmd_parse(args: argparse.Namespace) -> int:
    path, page = _load_page(args)
    hdd_offers = [hdd.parse_line(o.group, o.text) for o in extract.hdd_products(page)]
    ssd_offers = _ssd_offers(page)
    ram_offers = _ram_offers(page)
    mb_offers = _mb_offers(page)
    cpu_offers = _cpu_offers(page)

    print("快照：%s" % path)
    failed = (_report("硬碟品項", hdd_offers) + _report("SSD 品項", ssd_offers) + _report("記憶體品項", ram_offers)
              + _report("主機板品項", mb_offers) + _report("CPU 品項", cpu_offers))

    if args.output:
        result = {
            "snapshot": path.name,
            "hdd": [offer.to_dict() for offer in hdd_offers],
            "ssd": [offer.to_dict() for offer in ssd_offers],
            "ram": [offer.to_dict() for offer in ram_offers],
            "mb": [offer.to_dict() for offer in mb_offers],
            "cpu": [offer.to_dict() for offer in cpu_offers],
        }
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("已寫入 %s" % args.output)

    return 1 if (args.strict and failed) else 0


def _readable(offers: list) -> list:
    """拿掉看不懂的品項，其他照常放上網頁。大半都看不懂時丟 PageStructureError，不產生網頁。"""
    extract.check_readable(offers)
    return [offer for offer in offers if offer.ok]


def cmd_site(args: argparse.Namespace) -> int:
    path, page = _load_page(args)
    hdd_offers = [hdd.parse_line(o.group, o.text) for o in extract.hdd_products(page)]
    ssd_offers = _ssd_offers(page)
    ram_offers = _ram_offers(page)
    mb_offers = _mb_offers(page)
    cpu_offers = _cpu_offers(page)
    hdd_shown, ssd_shown, ram_shown, mb_shown, cpu_shown = map(
        _readable, (hdd_offers, ssd_offers, ram_offers, mb_offers, cpu_offers))
    products = json.loads(catalog.PATH.read_text(encoding="utf-8")) if catalog.PATH.exists() else {}
    day = path.name[:10]  # 快照檔名開頭就是台灣時間的日期
    # 重新產生舊快照的網頁時，走勢只畫到那一天
    past = {d: offers for d, offers in history.daily_offers(Path(args.dir)).items() if d < day}
    days = {**past, day: hdd_offers}
    series = history.changes(days)
    ssd_specs = json.loads(catalog.SSD_PATH.read_text(encoding="utf-8")) if catalog.SSD_PATH.exists() else {}
    ssd_past = {d: offers for d, offers in history.daily_ssd_offers(Path(args.dir)).items() if d < day}
    ssd_series = history.changes({**ssd_past, day: ssd_offers})
    mb_specs = json.loads(catalog.MB_PATH.read_text(encoding="utf-8")) if catalog.MB_PATH.exists() else {}
    mb_full = json.loads(catalog.MB_FULL_PATH.read_text(encoding="utf-8")) if catalog.MB_FULL_PATH.exists() else {}
    cpu_specs = json.loads(catalog.CPU_PATH.read_text(encoding="utf-8")) if catalog.CPU_PATH.exists() else {}
    cpu_bench = json.loads(catalog.CPU_BENCH_PATH.read_text(encoding="utf-8")) if catalog.CPU_BENCH_PATH.exists() else {}
    ram_past = {d: offers for d, offers in history.daily_ram_offers(Path(args.dir)).items() if d < day}
    ram_series = history.changes({**ram_past, day: ram_offers})
    pages = {
        "index.html": site.hdd_page(hdd_shown, products, series, day),
        "history.html": site.history_page(series, history.latest(days), day),
        "ssd.html": site.ssd_page(ssd_shown, ssd_specs, ssd_series, day),
        "ram.html": site.ram_page(ram_shown, ram_series, day),
        "mb.html": site.mb_page(mb_shown, mb_specs, mb_full, day),
        "cpu.html": site.cpu_page(cpu_shown, cpu_specs, cpu_bench, mb_shown, day),
    }
    # 每一頁都做好才寫檔，中途出錯時不會有的新、有的舊
    folder = Path(args.output)
    folder.mkdir(parents=True, exist_ok=True)
    for name, html in pages.items():
        (folder / name).write_text(html, encoding="utf-8")
    skipped = sum(not offer.ok for offer in [*hdd_offers, *ssd_offers, *ram_offers, *mb_offers, *cpu_offers])
    print("已產生網頁：%s（%s，硬碟 %d 筆、SSD %d 筆、記憶體 %d 筆、主機板 %d 筆、CPU %d 筆、歷史價格 %d 筆%s）" % (
        folder, day, len(hdd_shown), len(ssd_shown), len(ram_shown), len(mb_shown), len(cpu_shown), sum(variant != "bundle" for _, variant in series),
        "；看不懂而沒列出 %d 筆" % skipped if skipped else ""))
    return 0


def cmd_history(args: argparse.Namespace) -> int:
    series = history.changes(history.daily_offers(Path(args.dir)))
    wanted = [word.upper() for word in args.model]
    found = sorted((key, points) for key, points in series.items() if not wanted or any(w in key[0] for w in wanted))
    if not found:
        print("錯誤：歷史資料裡沒有這個型號：%s" % "、".join(args.model), file=sys.stderr)
        return 2
    for (model, variant), points in found:
        name = model + ("（搭機價）" if variant == "bundle" else "")
        if not wanted:
            first, last = points[0], [p for p in points if p.price is not None][-1]
            gone = "" if points[-1].price is not None else "（已下架）"
            print("%-16s %s $%s → $%s  %+.0f%%%s" % (
                name, first.day, format(first.price, ","), format(last.price, ","), (last.price / first.price - 1) * 100, gone))
            continue
        print(name)
        for point in points:
            price = "沒有上架" if point.price is None else "$" + format(point.price, ",")
            print("  %s  %s%s" % (point.day, price, "（下殺中，實際售價更低）" if point.sale_unknown else ""))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="scraper", description="原價屋硬碟、SSD、記憶體、主機板與 CPU 價格爬蟲")
    parser.add_argument("--dir", default=str(fetch.SNAPSHOT_DIR), help="快照資料夾（預設 snapshots）")
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("fetch", help="抓今天的估價頁，存成快照").set_defaults(run=cmd_fetch)

    parse = commands.add_parser("parse", help="解析快照裡的硬碟、SSD、記憶體、主機板和 CPU")
    parse.add_argument("snapshot", nargs="?", help="快照路徑；省略時用最新的")
    parse.add_argument("-o", "--output", help="把結果寫成 JSON")
    parse.add_argument("--strict", action="store_true", help="有解析失敗就回傳非 0")
    parse.set_defaults(run=cmd_parse)

    lookup = commands.add_parser("catalog", help="幫沒見過的硬碟型號、SSD 產品、主機板、CPU 上網查規格")
    lookup.add_argument("snapshot", nargs="?", help="快照路徑；省略時用最新的")
    lookup.add_argument("--limit", type=int, help="硬碟、SSD、主機板、CPU 這次各最多查幾個（預設不限）")
    lookup.set_defaults(run=cmd_catalog)

    page = commands.add_parser("site", help="產生比價網頁")
    page.add_argument("snapshot", nargs="?", help="快照路徑；省略時用最新的")
    page.add_argument("-o", "--output", required=True, help="網頁要寫到哪個資料夾")
    page.set_defaults(run=cmd_site)

    past = commands.add_parser("history", help="列出硬碟的歷史價格")
    past.add_argument("model", nargs="*", help="型號或型號的一部分，可以給多個；省略時列出全部型號的漲跌")
    past.set_defaults(run=cmd_history)

    args = parser.parse_args()
    try:
        return args.run(args)
    except (fetch.FetchError, extract.PageStructureError) as error:
        print("錯誤：%s" % error, file=sys.stderr)
        return 2
    except catalog.CatalogError as error:
        # 完整紀錄（含 API 回應）在查的當下已經印出來了
        print("錯誤：%s" % error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
