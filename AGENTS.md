# 維護規則

專案的用法、檔案結構、原價屋改版時怎麼處理，寫在 README.md。

## 動手前先確認這份複本不是舊的

這個專案的 Git 歷史改寫過。改寫前下載的複本和 GitHub 上的是兩套不同的歷史，接不起來。開始工作前先跑：

```
git fetch origin
git merge-base main origin/main
```

有印出提交編號就是正常的。什麼都沒印，或 `git pull` 顯示 `refusing to merge unrelated histories`，就是舊複本，這時候：

1. 不要合併（也不要加 `--allow-unrelated-histories`），不要推任何分支或標籤，否則已經清掉的內容會回到 GitHub 上。
2. 檢查有沒有還沒推上去的修改。有的話告訴使用者，先把改過的檔案存到別的地方。
3. 使用者同意後，刪掉整個資料夾，重新下載：`git clone https://github.com/scsa3/coolpc-hdd-tracker.git`，再把修改放回去。

## 發新版

版號採「主版.次版.修訂」：

- 主版（1.x → 2.0.0）：新增或拿掉一整頁（例如加上 SSD 頁），或其他整個網站層級的大改。
- 次版（2.0.0 → 2.1.0）：在現有頁面上加功能，例如新的篩選、新的欄位。
- 修訂（2.1.0 → 2.1.1）：只修錯，不加功能。

每日快照的自動提交不算新版。

版號只寫在 `scraper/__init__.py` 的 `__version__` 一個地方，網頁底部和抓取用的 User-Agent 都從這裡取。發版時三件事要一起做，否則網頁上的版號會連到不存在的頁面：

1. 改 `__version__`，再重新產生網頁：`python -m scraper site -o docs`，然後把 `scraper/` 和 `docs/` 一起提交並推上去。
   沒有重新產生的話，網站會停在舊版，要等當天晚上的每日排程才會更新。
2. 在這個提交打同名標籤並推上去：`git tag -a v2.1.0 -m v2.1.0 && git push origin v2.1.0`
3. 建 GitHub Release：`gh release create v2.1.0 --verify-tag --title v2.1.0 --notes "這版改了什麼"`
