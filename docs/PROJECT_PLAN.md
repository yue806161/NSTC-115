# 專案計劃：信用風險文本訊號語料庫

本文件整理這個 crawler 專案目前的實際狀態、已驗證的資料來源、已知限制，以及下一步建議。所有數字都是實測結果，不是理論值——凡是標「未驗證」的地方，代表還沒有花時間去抽查內容，不代表它一定有問題，只是還不能保證。

## 1. 專案目標

從一組英文財經新聞網站抓取跟信用風險研究相關的文章文本（總體經濟、市場、銀行信用、企業財報），建立語料庫。工具本體是 `crawler` CLI（`bpc-fetch`），架構基礎是 Bypass Paywalls Clean 瀏覽器擴充套件的網站繞過設定（`config/sites.js`）。

## 2. 系統架構

```
discover.py  →  找出網域下的文章連結（RSS → sitemap → 首頁 scrape → Playwright 瀏覽器 scrape）
strategy.py  →  用網站對應的繞過策略抓內文（httpx → googlebot UA → Playwright 瀏覽器 → archive.org）
extract.py   →  把 HTML/DOM 轉成純文字，過濾掉不是文章的內容
database/articles.py → 寫進 data/articles.db 的 fetched_articles 表
categories.py → 統一分類（macro_policy/markets/banking_credit/corporate/technology/other）+ 網站類型（journal/daily/newswire/broadcast）+ 分類鎖定用的網址對照表
```

判斷「這是不是一篇真文章」分兩層：
- `discover.py` 的 `_is_article_url()`：抓連結**之前**，用網址形狀判斷（日期路徑、UUID slug、長標題 slug、排除已知的非文章網址前綴）——這層無法整併，因為它判斷的是網址而不是內容
- `crawl/quality.py`：抓到內容**之後**的所有品質檢查統一集中在這裡——`is_blocked()`（付費牆文案或機器人擋牆頁，原本叫 `_is_paywalled`）、`has_content()`、`has_full_article()`、`looks_like_article()`（拼貼式列表頁偵測）、`clean_blocked_text()`。`strategy.py`（原始 HTML 階段）跟 `extract.py`（純文字階段）都從這裡 import，不再各自維護一份判斷邏輯跟一份擋牆關鍵字清單。

## 3. 網站清單（實測現況）

### 3.1 穩定可用（Newswire-tier，跟 WSJ/FT/Reuters 同性質）

| 網站 | 性質 | 成功率 |
|---|---|---|
| barrons.com | 週刊雜誌 | ~100% |
| investors.com | 日報 | ~100% |
| investorschronicle.co.uk | 週刊雜誌（FT集團） | ~100%（修好 `/content/{uuid}` 網址判斷後才對） |
| americanbanker.com | 貿易日報 | ~100% |
| mnimarkets.com | 新聞社 | ~100%（樣本數少） |

### 3.2 部分可用（機器人防禦擋掉一部分，數字會隨時間波動）

| 網站 | 真實成功率 | 備註 |
|---|---|---|
| ft.com | ~40–53% | 已驗證是真文章，其餘正確判定為付費牆（402） |
| cnbc.com | ~27% | **注意：這次 session 前段回報的「100%」是錯的**，是 Akamai「Access Denied」擋牆頁被誤判成功，已修好 |
| reuters.com | 約 1/3～1/2 是真文章 | **這次 session 從頭到尾的「0%」也是錯的**——根因是 `discover.py` 完全沒用 sites.js 裡 reuters.com 的繞過策略（沒帶 Referer），而且就算補上 Referer，沿用同一條 httpx 連線接著打 RSS/sitemap 又打首頁，連線本身會被標記擋掉；兩個都修掉之後，`-c markets`/`-c macro_policy` 能抓到真的、對題的文章（例如 "Foxconn says third quarter to outperform market expectations"），但混雜不少只是股價報價頁（`/markets/quote/MCCc1/`）的雜訊，那些頁面通過網址判斷但不是文章 |
| marketwatch.com | ~30–55% | Dow Jones DataDome，`referer_custom` 這招對它沒用 |
| economist.com | ~0–33% | 連 Playwright 都過不了 |

### 3.3 不可用

| 網站 | 原因 |
|---|---|
| wsj.com | discover 一直冒出新的非文章網址形狀（作者頁/影片頁/專題頁/電子報頁），修了好幾輪還是打地鼠打不完；而且直接被擋（fetch 跟瀏覽器工具都進不去），沒辦法窮盡驗證。跟 reuters.com 不同：reuters.com 是我們自己程式碼的 bug（沒送對 header），wsj.com 是真的被 DataDome 擋死，換 header／連線都沒用（barrons.com 的 401 也屬於這種——同樣道瓊集團旗下，同一套防禦） |
| bloomberg.com, fnlondon.com, spglobal.com, adage.com, asia.nikkei.com, voguebusiness.com, stocknews.com, bizjournals.com | discover 階段拿不到任何連結（RSS/sitemap/首頁全部失敗）——這幾個沒有像 reuters.com 那樣逐一排查過是不是本專案程式碼的問題，不排除其中有幾個其實也是同類型的 bug，只是還沒空查 |

### 3.4 性質不符被排除（不是 WSJ/FT/Reuters 那種市場/信用新聞）

forbes.com、fortune.com、businessinsider.com、qz.com、politico.com、hbr.org、macrobusiness.com.au、businessoffashion.com、axios.com，以及 7 個區域性一般商業報（forbes.com.au、businessdesk.co.nz、businesspost.ie、business-standard.com、economictimes.com、financialexpress.com、thehindubusinessline.com、outlookbusiness.com）。

### 3.5 保留但不同類型

- benzinga.com：SEO 選股列表文，跟研究主題相關但不是新聞報導
- worldeconomics.com：總經數據參考資料庫，不是每日新聞社，但主題直接相關

完整清單見 [`config/finance_sites.txt`](../config/finance_sites.txt)。

## 4. 分類系統現況

統一分類：`macro_policy`（總體經濟與政策）、`markets`（市場與投資）、`banking_credit`（銀行與信用）、`corporate`（企業與產業）、`technology`（科技）、`other`（其他）。設定檔：[`config/site_categories.json`](../config/site_categories.json)。

分類鎖定（`crawler sites <domains> -c <category>`，或 `crawler discover <domain> -c <category>`）的運作方式：找到該網站該分類對應的網址（例如 reuters.com 的 markets 是 `/markets/`），直接去抓那個分類頁面下的文章連結，而不是抓首頁/RSS 再亂猜分類。

**已驗證真的有效（不同分類抓到內容確實不同、確實對題）：**
- americanbanker.com（macro_policy / banking_credit / technology）
- investorschronicle.co.uk（markets / banking_credit / corporate）
- cnbc.com（macro_policy / banking_credit——markets 這格已經拿掉，見下）
- reuters.com（macro_policy / markets，修好 discover 的 referer + 連線隔離問題後才驗證到；banking_credit / corporate / technology 這三格拿掉了，見下）

**確認壞掉、已在設定檔清空並記錄原因（不同分類回傳一模一樣的內容）：**
- ft.com — 所有分類回傳同一批熱門文章
- wsj.com — 同上，而且內容跟被要求的分類完全無關
- investors.com — 更嚴重，回傳的甚至不是文章，是網站自己的導覽選單連結

**確認產出太低、拿掉但不是內容錯誤：**
- cnbc.com 的 `markets`、reuters.com 的 `banking_credit`/`corporate`/`technology` — 對應的分類頁面只有導覽列連結或版權頁，抓不到幾篇真文章，不是「內容錯誤」，是「內容太薄」

**沒有映射資料：**
- mnimarkets.com（公開頁面找不到分類頁，只有訂閱制報告 PDF）

**有映射，但目前抓取被擋，沒辦法驗證是不是也有「同分類回傳同內容」的問題：**
- barrons.com（直接被 DataDome 401，換 header／連線隔離都沒用，判斷是跟 wsj.com 同一種「真的被擋死」而不是我們的 bug）

## 5. 已知技術債

1. **`_is_article_url()` 是打地鼠式修法**：每次都是先看到一種新的非文章網址形狀，再加一條規則排除，wsj.com 已經證明這個方法沒有終點；ticker/quote 頁面（reuters.com 的 `/markets/quote/MCCc1/`）也會通過這層判斷但根本不是文章，這類「深度夠、長度夠，但其實是資料頁不是文章」的情況目前沒有專門處理。
2. **分類鎖定的「同分類回傳同內容」問題沒有自動偵測機制**：這次是靠人工去 diff 好幾個分類的回傳結果才發現的（ft.com/wsj.com/investors.com），沒有被抓到的站台（cnbc.com 的 markets、reuters.com 的 banking_credit/corporate/technology 只驗證出低產出而非錯誤內容）不代表沒問題，只是還沒測到。
3. **`discover.py` 的 RSS/sitemap 路徑沒有套用網站自己的繞過策略**：`_try_rss()`/`_try_sitemap()` 還是用寫死的 UA（`UA_NORMAL`/`UA_GOOGLEBOT`），只有 `_try_homepage()` 修好會用 `sites.js` 的 headers。reuters.com 的 RSS/sitemap 路徑就算補上 headers 目前還是 401（已測試過，不是同一種 bug），但不代表其他站台的 RSS/sitemap 沒有同樣「沒送對 header」的問題，只是還沒排查。
4. **追蹤參數去重**（`?syn-25a6b1a6=1` 這類）已修好，但只套用在 discover.py 的兩個 scrape 函式跟 crawl.py 的 `_dedupe()`，RSS/sitemap 解析路徑沒套用（目前沒觀察到那邊有重複問題，但沒有系統性驗證過）。
5. **機率性機器人防禦**（Cloudflare/DataDome/Akamai）造成同一個網站、同一次測試方法論，不同次執行結果可能不同（economist.com 前後兩輪從 5/15 掉到 0/15；businesspost.ie 從 15/15 掉到 1/15）。這代表任何單次測出的成功率都只是抽樣，要長期觀察才能得到穩定的信心區間。

## 6. 這次 session 修過的 bug（供追溯）

依 commit 順序：
1. `referer_custom` 欄位解析與套用缺失（影響 wsj.com/marketwatch.com）
2. 瀏覽器 fallback 跟 `bypass_type()` 脫鉤（讓沒設 `block_regex` 的站台也能在被擋時試瀏覽器）
3. 付費牆/擋牆偵測沒套用在瀏覽器路徑的最終 fallback（讓 FT 的付費牆文案被當成文章存進資料庫）
4. `_is_article_url()` 對 `/content/{uuid}` 跟兩段式長標題網址（`/news/{long-slug}`）誤判為非文章
5. 內容層級檢查：拼貼式列表頁偵測（`looks_like_article`）
6. 統一分類系統 + 網站類型標記
7. Akamai「Access Denied」擋牆頁被誤判成功（影響 cnbc.com 的歷史成功率數字）
8. discover 網址追蹤參數去重
9. ft.com / wsj.com / investors.com 的分類鎖定確認無效並誠實標記
10. 內容品質檢查整併成 `crawl/quality.py`（純搬移＋改名，行為不變）
11. `discover.py` 的首頁/分類頁 scrape 補上網站自己的繞過 headers（reuters.com 沒這個會 401）
12. `discover.py` 幫首頁 scrape 換一條乾淨的連線，不沿用 RSS/sitemap 探測失敗過的連線（reuters.com 連線本身會被記仇擋掉，即使 header 對了也一樣）——這兩個修完，reuters.com 從整場 session 的 0% 變成有真實內容

完整 commit 訊息請見 `git log`，每個都寫了「為什麼」跟怎麼驗證的。

## 7. 下一步建議

依價值/成本排序：

1. **排查其他「不可用」站台是不是也是同一種 bug**：reuters.com 從 0% 變成有真實內容，根因是我們自己的程式碼沒送對 header／沿用了被弄髒的連線——不是網站真的擋死。bloomberg.com/fnlondon.com/spglobal.com 等 8 個站台目前都被歸類「discover 拿不到連結」，但都還沒逐一排查是不是同樣的問題，值得比對 sites.js 有沒有設定專屬的 referer/UA、卻沒被 discover.py 用到。
2. **`_try_rss()`/`_try_sitemap()` 也套用網站的繞過 headers**，跟 `_try_homepage()` 一致，目前這兩個還是寫死通用 UA。
3. **針對 ticker/quote 這類「網址長度夠但是資料頁不是文章」的頁面加判斷**（例如 reuters.com 的 `/markets/quote/{SYMBOL}/`），現在會通過 `_is_article_url()` 但內容沒有價值。
4. **建立長期監控機制**，而不是單次測試——例如排程定期小量抓取，累積成功率的時間序列，才能分辨「這站真的變差了」還是「這次剛好被擋」。
5. **重新評估要不要繼續投資 wsj.com**：這次證實它的非文章網址形狀是開放式集合（改一輪又冒新的），而且是真的被 DataDome 擋死（不像 reuters.com 是我們自己的 bug），如果研究上非它不可，可能要考慮完全不同的策略（例如改用官方 API 或訂閱存取），而不是繼續打地鼠。
6. **`_dedupe()`／追蹤參數處理擴大到 RSS/sitemap 路徑**，做完整覆蓋而不是只補目前觀察到問題的地方。
