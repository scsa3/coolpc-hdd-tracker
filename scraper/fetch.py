"""抓估價頁並存成每日原始快照。

快照存的是伺服器回傳的原始位元組（gzip 壓縮），只遮掉頁尾印出來的訪客 IP，其他不做任何轉換。
價格歷史沒辦法事後補，所以保留最完整的原始資料，解析規則之後改了也能重跑。
"""
from __future__ import annotations

import gzip
import re
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from . import __version__, extract

URL = "https://www.coolpc.com.tw/evaluate.php"
USER_AGENT = f"hdd-price-tracker/{__version__}"
TAIPEI = timezone(timedelta(hours=8))
SNAPSHOT_DIR = Path("snapshots")

MIN_BYTES = 200_000  # 正常頁面約 1MB；太小多半是錯誤頁或被擋
MIN_CATEGORIES = 10

# 頁尾的「IP：1.2.3.4」是抓網頁那台電腦的位址，repo 是公開的，不能存進去。
# 全形冒號在 Big5 和 UTF-8 的位元組不同，兩種都認。
_VISITOR_IP_RE = re.compile(rb"(IP(?:\xa1\x47|\xef\xbc\x9a)\s*)[0-9A-Fa-f.:]+")


class FetchError(Exception):
    pass


def download(url: str = URL, attempts: int = 3, timeout: int = 60) -> bytes:
    last_error: Optional[Exception] = None
    for attempt in range(attempts):
        if attempt:
            time.sleep(10 * attempt)
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except Exception as error:  # 網路錯誤一律重試
            last_error = error
    raise FetchError("抓取 %s 失敗（試了 %d 次）：%r" % (url, attempts, last_error))


def check_page(raw: bytes) -> None:
    """存檔前先確認抓到的真的是估價頁，避免把錯誤頁當成快照存下來。"""
    if len(raw) < MIN_BYTES:
        raise FetchError("回應只有 %d bytes，不像完整的估價頁" % len(raw))
    categories = extract.list_categories(extract.decode(raw))
    if len(categories) < MIN_CATEGORIES:
        raise FetchError("只找到 %d 個分類，頁面結構可能變了" % len(categories))


def snapshot_path(day: str, root: Path = SNAPSHOT_DIR) -> Path:
    return root / day[:4] / ("%s.html.gz" % day)


def hide_visitor_ip(raw: bytes) -> bytes:
    return _VISITOR_IP_RE.sub(rb"\g<1>0.0.0.0", raw)


def save_snapshot(raw: bytes, root: Path = SNAPSHOT_DIR, day: Optional[str] = None) -> Path:
    """寫入 snapshots/YYYY/YYYY-MM-DD.html.gz（日期用台灣時間）。同一天重跑會覆蓋。"""
    day = day or datetime.now(TAIPEI).strftime("%Y-%m-%d")
    path = snapshot_path(day, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as file:
        # mtime=0 讓相同內容壓出相同檔案，git 不會因為時間戳多出無謂的變更
        with gzip.GzipFile(fileobj=file, mode="wb", compresslevel=9, mtime=0) as gz:
            gz.write(hide_visitor_ip(raw))
    return path


def load_snapshot(path: Path) -> str:
    with gzip.open(path, "rb") as file:
        return extract.decode(file.read())


def latest_snapshot(root: Path = SNAPSHOT_DIR) -> Path:
    paths = sorted(root.glob("*/*.html.gz"))
    if not paths:
        raise FetchError("%s 底下還沒有任何快照" % root)
    return paths[-1]
