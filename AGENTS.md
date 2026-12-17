# 維護規則

專案的用法、檔案結構、原價屋改版時怎麼處理，寫在 README.md。

## 發新版

版號採「主版.次版.修訂」：加功能升次版（1.1.0 → 1.2.0），只修錯升修訂（1.1.0 → 1.1.1），大改版才升主版。每日快照的自動提交不算新版。

版號只寫在 `scraper/__init__.py` 的 `__version__` 一個地方，網頁底部和抓取用的 User-Agent 都從這裡取。發版時三件事要一起做，否則網頁上的版號會連到不存在的頁面：

1. 改 `__version__`，提交並推上去。
2. 在這個提交打同名標籤並推上去：`git tag -a v1.2.0 -m v1.2.0 && git push origin v1.2.0`
3. 建 GitHub Release：`gh release create v1.2.0 --verify-tag --title v1.2.0 --notes "這版改了什麼"`
