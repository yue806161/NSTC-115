# 專案計劃：信用風險文本訊號語料庫

> **最後更新**：2026-09-06 ｜ **版本**：`crawler` v0.2.0 ｜ **分支**：`feature/bpc-fetch-eval`
>
> 本文件整理這個 crawler 專案目前的實際狀態、已驗證的資料來源、已知限制，以及下一步建議。**所有數字都是實測結果，不是理論值**——凡是標「未驗證」的地方，代表還沒有花時間去抽查內容，不代表它一定有問題，只是還不能保證。

## 目錄

1. [專案目標](#1-專案目標)
2. [系統架構](#2-系統架構)
3. [網站清單（實測現況）](#3-網站清單實測現況)
4. [分類系統現況](#4-分類系統現況)
5. [已知技術債](#5-已知技術債)
6. [Bug 修復紀錄](#6-bug-修復紀錄供追溯依-commit-順序)
7. [下一步建議](#7-下一步建議依價值成本排序)

---

## TL;DR

- **能用、數字穩定**：barrons.com、investors.com、investorschronicle.co.uk、americanbanker.com、mnimarkets.com、benzinga.com、worldeconomics.com。
- **能用、但要接受一定比例會被擋**：marketwatch.com、economist.com、ft.com、cnbc.com（機率性防禦，數字每次測會不一樣）。
- **reuters.com 是特例**：抓取「技術上」100% 成功，但實際只有約 1/3 內容真的跟研究主題相關，其餘是報價頁/畫廊頁/離題內容——**抓取成功不等於內容有用**，這是目前最大的資料品質風險。
- **wsj.com 維持不可用**：真的被 DataDome 擋死，不是我們程式碼的問題。
- 這次 session 累積修了 **16 個 bug**（見 [§6](#6-bug-修復紀錄供追溯依-commit-順序)），多數集中在 `discover.py` 的連結判斷跟 `strategy.py` 的內容品質檢查。
- **v0.2.0**：資料庫從 sqlite 換成 MongoDB（連線用 `MONGODB_URI` 環境變數，預設本機），舊的 557 筆測試資料沒有搬過去，直接從零開始。

---

## 1. 專案目標

從一組英文財經新聞網站抓取跟信用風險研究相關的文章文本（總體經濟、市場、銀行信用、企業財報），建立語料庫。工具本體是 `crawler` CLI（`bpc-fetch`），架構基礎是 Bypass Paywalls Clean 瀏覽器擴充套件的網站繞過設定（[`config/sites.js`](../config/sites.js)）。

## 2. 系統架構

```
discover.py  →  找出網域下的文章連結（RSS → sitemap → 首頁 scrape → Playwright 瀏覽器 scrape）
strategy.py  →  用網站對應的繞過策略抓內文（httpx → googlebot UA → Playwright 瀏覽器 → archive.org）
extract.py   →  把 HTML/DOM 轉成純文字，過濾掉不是文章的內容
quality.py   →  內容品質判斷集中在此（付費牆/擋牆偵測、拼貼列表頁偵測⋯）
categories.py → 統一分類 + 網站類型標記 + 分類鎖定用的網址對照表
database/articles.py → 寫進 MongoDB 的 fetched_articles collection（v0.2.0 起，之前是 sqlite）
```

判斷「這是不是一篇真文章」分兩層：

| 層次 | 檔案 | 做什麼 |
|---|---|---|
| 抓連結**之前** | [`discover.py`](../src/crawl/discover.py) 的 `_is_article_url()` | 用網址形狀判斷：日期路徑、UUID slug、長標題 slug，並排除已知的非文章網址前綴（排除清單優先執行）。這層無法併入 quality.py，因為判斷的是網址不是內容。 |
| 抓連結**之前**（網域比對） | 同上 `_belongs_to_domain()` | 判斷連結是不是「這個網站自己的」——必須精確主機名相符或合法子網域，不能只是子字串包含（`thomsonreuters.com` ≠ `reuters.com` 的子網域）。 |
| 抓到內容**之後** | [`crawl/quality.py`](../src/crawl/quality.py) | `is_blocked()`（付費牆/擋牆頁，原名 `_is_paywalled`）、`has_content()`、`has_full_article()`、`looks_like_article()`（拼貼式列表頁偵測）、`clean_blocked_text()`。`strategy.py`／`extract.py` 都從這裡 import，不再各自維護一份邏輯跟一份關鍵字清單。 |

`discover.py` 判斷文章網址的邏輯有兩份實作——Python（httpx 路徑）跟內嵌 JS（Playwright 瀏覽器路徑）——但 JS 那份現在是從 Python 常數（UUID pattern、排除前綴清單、關鍵字清單、長標題門檻）用字串代換生成的，不再手動維護兩份，不會再各自漂移。

## 3. 網站清單（實測現況）

> 完整清單見 [`config/finance_sites.txt`](../config/finance_sites.txt)；分類對照表見 [`config/site_categories.json`](../config/site_categories.json)。

### ✅ 穩定可用（Newswire-tier，跟 WSJ/FT/Reuters 同性質）

| 網站 | 性質 | 成功率 |
|---|---|---|
| barrons.com | 週刊雜誌 | 15/15 |
| investors.com | 日報 | 15/15 |
| investorschronicle.co.uk | 週刊雜誌（FT 集團） | 12/12 |
| americanbanker.com | 貿易日報 | 9/10（1 篇正確判定付費牆 402） |
| mnimarkets.com | 新聞社 | 8/15（7 篇正確判定付費牆 402——樣本數拉大後才看出真實付費牆比例比之前小樣本測到的高） |
| benzinga.com | 選股列表文 | 10/10 |
| worldeconomics.com | 總經數據庫 | 15/15 |

### ⚠️ 部分可用（機器人防禦擋掉一部分，數字會隨時間波動）

| 網站 | 這次結果 | 備註 |
|---|---|---|
| marketwatch.com | 12/15 | 高於文件之前記載的 ~30–55%，機率性防禦造成的正常波動 |
| economist.com | 5/15 | 跟之前一致，連 Playwright 都過不了 |
| ft.com | 3/15 | 低於之前記載的 ~40–53%；抽查這 3 篇，2 篇確定是真文章，1 篇偏薄，機率性防禦波動 |
| cnbc.com | 0/15 | **這次完全掛零**——之前修好 Akamai 擋牆頁誤判後測到 ~27%，這次全部被 403 擋下，同樣屬於機率性防禦波動範圍，不代表退步 |
| reuters.com | 9/9 抓取成功，內容有效性低 | 見下方說明框 |

> **⚠️ reuters.com 需要特別注意**：這次 session 前段它整個是 0%（discover 完全找不到連結），根因是我們自己的 bug——`discover.py` 完全沒用 `sites.js` 裡 reuters.com 的繞過策略（沒帶 Referer 會被 401），而且就算補上 Referer，沿用同一條 httpx 連線接著打完 RSS/sitemap 再打首頁，連線本身會被防禦標記擋掉。兩個都修好後「抓取成功率」變成 9/9（100%），但**這個數字會誤導人**：實際抽查這 9 篇，扣掉股價報價頁（`/markets/quote/MCCc1/`）、旅遊/生活風格內容（"Manchester like a local"）、縮圖畫廊說明頁（URL 帶 `-clone-`），真正跟信用風險/財經研究相關的文章大概只有 2–3 篇。**「抓取成功」不等於「內容有用」，這兩個要分開看。**

### ❌ 不可用

| 網站 | 原因 |
|---|---|
| wsj.com | 最後一輪測試（10 篇連結，3/10 抓取「成功」）抽查全部 3 篇都是已知垃圾頁面（電子報訂閱介紹、"America 250" 專題彙整頁/行事曆）。discover 一直冒出新的非文章網址形狀，修了好幾輪還是打地鼠打不完；且直接被擋（fetch 跟瀏覽器工具都進不去），無法窮盡驗證。**跟 reuters.com 不同**：reuters.com 是我們自己程式碼的 bug，wsj.com 是真的被 DataDome 擋死，換 header／連線都沒用（barrons.com 的 401 也是同一種——同樣道瓊集團旗下，同一套防禦） |
| bloomberg.com、fnlondon.com、spglobal.com、adage.com、asia.nikkei.com、voguebusiness.com、stocknews.com、bizjournals.com | discover 階段拿不到任何連結（RSS/sitemap/首頁全部失敗）。**還沒**像 reuters.com 那樣逐一排查是不是本專案程式碼的問題，不排除其中有幾個其實也是同類型的 bug |

### 🚫 性質不符被排除

不是 WSJ/FT/Reuters 那種市場/信用新聞，即使抓取穩定也不列入：forbes.com、fortune.com、businessinsider.com、qz.com、politico.com、hbr.org、macrobusiness.com.au、businessoffashion.com、axios.com，以及 7 個區域性一般商業報（forbes.com.au、businessdesk.co.nz、businesspost.ie、business-standard.com、economictimes.com、financialexpress.com、thehindubusinessline.com、outlookbusiness.com）。

## 4. 分類系統現況

統一分類：`macro_policy`（總體經濟與政策）、`markets`（市場與投資）、`banking_credit`（銀行與信用）、`corporate`（企業與產業）、`technology`（科技）、`other`（其他）。

分類鎖定（`crawler sites <domains> -c <category>` 或 `crawler discover <domain> -c <category>`）：找到該網站該分類對應的網址，直接抓那個分類頁面下的文章連結，而不是抓首頁/RSS 再亂猜分類。`-c` 參數在 `discover`／`sites` 兩個子指令行為現在一致：非標準分類值一律當自由文字標籤處理，不會因指令不同就一個報錯一個不報錯。

| 狀態 | 網站 |
|---|---|
| ✅ 已驗證有效（不同分類內容確實不同、確實對題） | americanbanker.com（macro_policy/banking_credit/technology）、investorschronicle.co.uk（markets/banking_credit/corporate）、cnbc.com（macro_policy/banking_credit）、reuters.com（macro_policy/markets，但仍受「抓取成功≠內容有用」影響） |
| ❌ 確認壞掉，已清空設定並記錄原因（不同分類回傳同一批內容） | ft.com（回傳同一批熱門文章）、wsj.com（同上且離題）、investors.com（回傳的甚至不是文章，是導覽選單連結） |
| ⚠️ 產出太低而拿掉（非內容錯誤，只是太薄） | cnbc.com 的 `markets`、reuters.com 的 `banking_credit`/`corporate`/`technology` |
| ➖ 沒有映射資料 | mnimarkets.com（只有訂閱制報告 PDF，沒有公開分類頁） |
| 🔒 有映射但抓取被擋，無法驗證 | barrons.com（DataDome 401，判斷跟 wsj.com 同一種「真的被擋死」） |

## 5. 已知技術債

| # | 問題 | 影響 |
|---|---|---|
| 1 | `_is_article_url()` 是打地鼠式修法——每次都是先看到一種新的非文章網址形狀才加規則排除 | wsj.com 已證明沒有終點；ticker/quote 頁（`/markets/quote/MCCc1/`）、畫廊說明頁（URL 帶 `-clone-`）都會通過判斷但不是文章——這是 reuters.com「成功率高、內容有用率低」的主因 |
| 2 | 分類鎖定的「同分類回傳同內容」問題沒有自動偵測機制 | 靠人工 diff 才發現（ft.com/wsj.com/investors.com），沒被抓到的站台不代表沒問題，只是還沒測到 |
| 3 | `discover.py` 的 RSS/sitemap 路徑沒套用網站自己的繞過策略 | `_try_rss()`/`_try_sitemap()` 還是寫死 `UA_NORMAL`/`UA_GOOGLEBOT`，只有首頁/分類頁 scrape 會用 `sites.js` 的 headers。reuters.com 這條路徑補了 headers 仍是 401（已驗證非同類 bug），但其他站台還沒排查 |
| 4 | 機率性機器人防禦（Cloudflare/DataDome/Akamai）造成同站台不同次測試結果差異很大 | economist.com/ft.com/cnbc.com 這次都比之前記錄低很多（cnbc.com 從 ~27% 掉到 0%）——任何單次測試都只是抽樣，別急著下結論站台變好或變差 |
| 5 | 「抓取成功」與「內容有用」是兩個指標，目前只追蹤前者 | reuters.com 技術上 100% 成功，扣掉報價頁/畫廊頁/離題內容後真正有用的比例遠低於 100%。資料庫目前沒有欄位標記「內容是否真的跟研究主題相關」 |

## 6. Bug 修復紀錄（供追溯，依 commit 順序）

| # | Bug | 影響範圍 |
|---|---|---|
| 1 | `referer_custom` 欄位解析與套用缺失 | wsj.com / marketwatch.com |
| 2 | 瀏覽器 fallback 跟 `bypass_type()` 脫鉤 | 沒設 `block_regex` 的站台也能在被擋時試瀏覽器 |
| 3 | 付費牆/擋牆偵測沒套用在瀏覽器路徑的最終 fallback | FT 的付費牆文案曾被當成文章存進資料庫 |
| 4 | `_is_article_url()` 對 `/content/{uuid}` 跟兩段式長標題網址誤判為非文章 | ft.com、investorschronicle.co.uk、americanbanker.com |
| 5 | 新增內容層級檢查：拼貼式列表頁偵測（`looks_like_article`） | 全站 |
| 6 | 新增統一分類系統 + 網站類型標記 | 全站 |
| 7 | Akamai「Access Denied」擋牆頁被誤判成功 | cnbc.com 的歷史成功率數字（曾誤報 100%） |
| 8 | discover 網址追蹤參數去重（先首頁 scrape，後擴大到 RSS/sitemap，見 #15） | 避免同一篇文章被存成多筆 |
| 9 | ft.com / wsj.com / investors.com 的分類鎖定確認無效並誠實標記 | 分類設定檔 |
| 10 | 內容品質檢查整併成 `crawl/quality.py`（純搬移＋改名，行為不變） | 架構重構 |
| 11 | `discover.py` 首頁/分類頁 scrape 補上網站自己的繞過 headers | reuters.com（沒這個會 401） |
| 12 | 首頁 scrape 換一條乾淨連線，不沿用 RSS/sitemap 探測失敗過的連線 | reuters.com（連線本身會被記仇擋掉）——#11+#12 讓 reuters.com 從整場 session 的 0% 變成有真實內容 |
| 13 | 8 角度程式碼審查抓到兩個真 bug：`fetch_with_retries()` 瀏覽器狀態碼汙染舊 httpx 內容配對（可能回傳假 200）、`_is_article_url()` 排除清單檢查順序在 UUID/日期檢查之後 | 全站，可能造成假成功 |
| 14 | 分類/discover 一致性修正：`discover` 的 `-c` 驗證對齊 `sites`；`crawl_sites()` 結果加上 `skipped_domains`；JS 版文章網址判斷改成從 Python 常數生成 | CLI 一致性、JS/Python 不再各自維護 |
| 15 | 首頁 scrape 連線策略微調（先試共用連線省交握，失敗才換新連線）；`_parse_rss()`/`_parse_sitemap()` 也套用追蹤參數去重 | 效能 + 資料品質 |
| 16 | `_belongs_to_domain()` 用字串包含判斷網域，`thomsonreuters.com` 被誤判成 `reuters.com` 的一部分 | 今天最後一輪測試手動抽查才發現，8 角度審查沒抓到；已修成精確主機名比對（Python + JS 兩版都修） |
| 17 | **v0.2.0**：資料庫從 sqlite 換成 MongoDB | `database/articles.py` 改用 `pymongo`，連線資訊改用 `MONGODB_URI`/`MONGODB_DB` 環境變數（預設本機 `mongodb://localhost:27017`）；`data/articles.db` 裡原本 557 筆測試資料沒有搬過去，MongoDB 端從零開始；測試改用 `mongomock` 假物件，不連真的 MongoDB；`pyproject.toml` 加了 `pymongo==4.18.0`（主依賴）跟 `mongomock==4.3.0`（測試依賴） |

完整 commit 訊息請見 `git log`，每個都寫了「為什麼」跟怎麼驗證的。

## 7. 下一步建議（依價值/成本排序）

1. **對 ticker/quote 頁跟畫廊/彙整頁加專門判斷**——這是目前壓低 reuters.com（及未來可能加入的其他新聞社型站台）內容有用率的主因，優先度高於繼續排查「不可用」站台，因為直接影響已在用站台的資料品質。
2. **排查其他「不可用」站台是不是也是同一種 header/連線 bug**——reuters.com 從 0% 變成有真實內容，根因是我們自己沒送對 header／沿用了被弄髒的連線，不是網站真的擋死。bloomberg.com/fnlondon.com/spglobal.com 等 8 個站台還沒逐一排查。
3. **`_try_rss()`/`_try_sitemap()` 也套用網站的繞過 headers**，跟首頁/分類頁 scrape 一致，目前仍寫死通用 UA。
4. **建立長期監控機制**而非單次測試——排程定期小量抓取，累積成功率時間序列，才能分辨「這站真的變差了」還是「這次剛好被擋」（cnbc.com 這次從 27% 掉到 0% 就是活生生的例子）。
5. **重新評估要不要繼續投資 wsj.com**——確認是真的被 DataDome 擋死，如果研究上非它不可，可能要考慮完全不同策略（例如官方 API 或訂閱存取），而不是繼續打地鼠。
6. **考慮加一個「內容相關性」欄位**，跟現有的「有沒有抓到內容」分開追蹤，讓資料庫使用者能篩掉 reuters.com 那類技術上成功但離題的文章。
