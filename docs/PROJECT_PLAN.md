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
- `discover.py` 的 `_is_article_url()`：抓連結**之前**，用網址形狀判斷（日期路徑、UUID slug、長標題 slug、排除已知的非文章網址前綴，執行順序是排除清單優先）——這層無法整併，因為它判斷的是網址而不是內容。`_belongs_to_domain()` 是同一層的另一半：判斷連結是不是「這個網站自己的」，必須是精確主機名相符或合法子網域，不能只是子字串包含（`thomsonreuters.com` 不等於 `reuters.com` 的子網域）。
- `crawl/quality.py`：抓到內容**之後**的所有品質檢查統一集中在這裡——`is_blocked()`（付費牆文案或機器人擋牆頁，原本叫 `_is_paywalled`）、`has_content()`、`has_full_article()`、`looks_like_article()`（拼貼式列表頁偵測）、`clean_blocked_text()`。`strategy.py`（原始 HTML 階段）跟 `extract.py`（純文字階段）都從這裡 import，不再各自維護一份判斷邏輯跟一份擋牆關鍵字清單。

`discover.py` 裡判斷「是不是文章」的邏輯有兩份實作——Python（httpx 路徑用）跟內嵌 JS（Playwright 瀏覽器路徑用）——但現在 JS 那份是從 Python 的常數（UUID pattern、排除前綴清單、關鍵字清單、長標題門檻）用字串代換生成的，不是手動維護兩份，兩邊不會再各自漂移。

## 3. 網站清單（實測現況，含今天最後一輪完整測試）

### 3.1 穩定可用（Newswire-tier，跟 WSJ/FT/Reuters 同性質）

| 網站 | 性質 | 成功率 |
|---|---|---|
| barrons.com | 週刊雜誌 | 15/15 |
| investors.com | 日報 | 15/15 |
| investorschronicle.co.uk | 週刊雜誌（FT集團） | 12/12 |
| americanbanker.com | 貿易日報 | 9/10（1 篇正確判定付費牆 402） |
| mnimarkets.com | 新聞社 | 8/15（7 篇正確判定付費牆 402）——樣本數拉大後才看出真實付費牆比例比之前小樣本測到的高很多 |

### 3.2 部分可用（機器人防禦擋掉一部分，數字會隨時間波動）

| 網站 | 這次結果 | 備註 |
|---|---|---|
| marketwatch.com | 12/15 | 高於文件之前記載的 ~30–55%，機率性防禦造成的正常波動 |
| economist.com | 5/15 | 跟之前一致，連 Playwright 都過不了 |
| ft.com | 3/15 | **低於**之前記載的 ~40–53%；抽查這 3 篇，2 篇確定是真文章，1 篇偏薄，機率性防禦波動 |
| cnbc.com | 0/15 | **這次完全掛零**，之前修好 Akamai 擋牆頁誤判後測到 ~27%，這次全部被 403 擋下，同樣屬於機率性防禦波動範圍 |
| reuters.com | 9/9 抓取成功，但內容有效性低 | 見下方專門說明 |

**reuters.com 需要特別說明**：這次 session 前段它整個是 0%（discover 完全找不到連結），根因後來查出是我們自己的 bug——`discover.py` 完全沒用 `sites.js` 裡 reuters.com 的繞過策略（沒帶 Referer 會被 401），而且就算補上 Referer，沿用同一條 httpx 連線接著打完 RSS/sitemap 再打首頁，連線本身會被防禦標記擋掉。兩個都修好後，「抓取成功率」變成 9/9（100%），但**這個數字會誤導人**——實際抽查這 9 篇，扣掉 1 篇原本誤抓到 `thomsonreuters.com`（不同公司的網站，已修掉這個 bug）、扣掉幾篇股價報價頁（`/markets/quote/MCCc1/`）、旅遊/生活風格內容（"Manchester like a local"）、縮圖畫廊說明頁（URL 帶 `-clone-` 的那種），真正「跟信用風險/財經研究相關」的文章大概只有 2-3 篇。**「抓取成功」不等於「內容有用」，這兩個要分開看**，reuters.com 目前的產出品質偏低，即使技術上抓得到。

### 3.3 不可用

| 網站 | 原因 |
|---|---|
| wsj.com | 這次最後一輪測試（10 篇連結，3/10 抓取「成功」）抽查全部 3 篇都是已知的垃圾頁面（電子報訂閱介紹、"America 250" 專題彙整頁、彙整頁行事曆）——discover 一直冒出新的非文章網址形狀，修了好幾輪還是打地鼠打不完；而且直接被擋（fetch 跟瀏覽器工具都進不去），沒辦法窮盡驗證。跟 reuters.com 不同：reuters.com 是我們自己程式碼的 bug（沒送對 header），wsj.com 是真的被 DataDome 擋死，換 header／連線都沒用（barrons.com 的 401 也屬於這種——同樣道瓊集團旗下，同一套防禦） |
| bloomberg.com, fnlondon.com, spglobal.com, adage.com, asia.nikkei.com, voguebusiness.com, stocknews.com, bizjournals.com | discover 階段拿不到任何連結（RSS/sitemap/首頁全部失敗）——這幾個沒有像 reuters.com 那樣逐一排查過是不是本專案程式碼的問題，不排除其中有幾個其實也是同類型的 bug，只是還沒空查 |

### 3.4 性質不符被排除（不是 WSJ/FT/Reuters 那種市場/信用新聞）

forbes.com、fortune.com、businessinsider.com、qz.com、politico.com、hbr.org、macrobusiness.com.au、businessoffashion.com、axios.com，以及 7 個區域性一般商業報（forbes.com.au、businessdesk.co.nz、businesspost.ie、business-standard.com、economictimes.com、financialexpress.com、thehindubusinessline.com、outlookbusiness.com）。

### 3.5 保留但不同類型

- benzinga.com：SEO 選股列表文，跟研究主題相關但不是新聞報導（10/10）
- worldeconomics.com：總經數據參考資料庫，不是每日新聞社，但主題直接相關（15/15）

完整清單見 [`config/finance_sites.txt`](../config/finance_sites.txt)。

## 4. 分類系統現況

統一分類：`macro_policy`（總體經濟與政策）、`markets`（市場與投資）、`banking_credit`（銀行與信用）、`corporate`（企業與產業）、`technology`（科技）、`other`（其他）。設定檔：[`config/site_categories.json`](../config/site_categories.json)。

分類鎖定（`crawler sites <domains> -c <category>`，或 `crawler discover <domain> -c <category>`）的運作方式：找到該網站該分類對應的網址，直接去抓那個分類頁面下的文章連結，而不是抓首頁/RSS 再亂猜分類。`-c` 參數在 `discover`／`sites` 兩個子指令現在行為一致：非標準分類值一律當自由文字標籤處理（不鎖定分類），不會因為指令不同就一個報錯一個不報錯。

**已驗證真的有效（不同分類抓到內容確實不同、確實對題）：**
- americanbanker.com（macro_policy / banking_credit / technology）
- investorschronicle.co.uk（markets / banking_credit / corporate）
- cnbc.com（macro_policy / banking_credit——markets 這格已經拿掉，見下）
- reuters.com（macro_policy / markets，修好 discover 的 referer + 連線隔離問題後才驗證到；banking_credit / corporate / technology 這三格拿掉了，見下。同樣要注意上面 3.2 提到的「抓取成功≠內容有用」問題）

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

1. **`_is_article_url()` 是打地鼠式修法**：每次都是先看到一種新的非文章網址形狀，再加一條規則排除，wsj.com 已經證明這個方法沒有終點；ticker/quote 頁面（reuters.com 的 `/markets/quote/MCCc1/`）、縮圖畫廊說明頁（URL 帶 `-clone-`）也會通過這層判斷但根本不是「一篇文章」，這類「深度夠、長度夠，但其實是資料頁/畫廊頁不是文章」的情況目前沒有專門處理。這是 reuters.com「抓取成功率高但內容有用率低」的主因。
2. **分類鎖定的「同分類回傳同內容」問題沒有自動偵測機制**：靠人工去 diff 好幾個分類的回傳結果才發現的（ft.com/wsj.com/investors.com），沒有被抓到的站台（cnbc.com 的 markets、reuters.com 的 banking_credit/corporate/technology 只驗證出低產出而非錯誤內容）不代表沒問題，只是還沒測到。
3. **`discover.py` 的 RSS/sitemap 路徑沒有套用網站自己的繞過策略**：`_try_rss()`/`_try_sitemap()` 還是用寫死的 UA（`UA_NORMAL`/`UA_GOOGLEBOT`），只有首頁/分類頁 scrape 會用 `sites.js` 的 headers。reuters.com 的 RSS/sitemap 路徑就算補上 headers 目前還是 401（已測試過，不是同一種 bug），但不代表其他站台的 RSS/sitemap 沒有同樣「沒送對 header」的問題，只是還沒排查。
4. **機率性機器人防禦**（Cloudflare/DataDome/Akamai）造成同一個網站、同一次測試方法論，不同次執行結果可能不同（economist.com/ft.com/cnbc.com 這次最後一輪都比之前記錄的數字低很多，尤其 cnbc.com 從 ~27% 掉到 0%）。這代表任何單次測出的成功率都只是抽樣，要長期觀察才能得到穩定的信心區間，不要只憑一次測試就下結論站台變好或變差了。
5. **「抓取成功」跟「內容有用」是兩個不同的指標，目前只追蹤前者**：reuters.com 是最明顯的例子——技術上 100% 抓取成功，但扣掉股價報價頁、畫廊頁、離題內容（旅遊、生活風格）後，真正對信用風險研究有用的文章比例遠低於 100%。目前資料庫沒有欄位標記「這篇是不是真的跟研究主題相關」，只有「有沒有抓到内容」。

## 6. 這次 session 修過的 bug（供追溯，依 commit 順序）

1. `referer_custom` 欄位解析與套用缺失（影響 wsj.com/marketwatch.com）
2. 瀏覽器 fallback 跟 `bypass_type()` 脫鉤（讓沒設 `block_regex` 的站台也能在被擋時試瀏覽器）
3. 付費牆/擋牆偵測沒套用在瀏覽器路徑的最終 fallback（讓 FT 的付費牆文案被當成文章存進資料庫）
4. `_is_article_url()` 對 `/content/{uuid}` 跟兩段式長標題網址（`/news/{long-slug}`）誤判為非文章
5. 內容層級檢查：拼貼式列表頁偵測（`looks_like_article`）
6. 統一分類系統 + 網站類型標記
7. Akamai「Access Denied」擋牆頁被誤判成功（影響 cnbc.com 的歷史成功率數字）
8. discover 網址追蹤參數去重（先套用在首頁 scrape，後來擴大到 RSS/sitemap，見 14）
9. ft.com / wsj.com / investors.com 的分類鎖定確認無效並誠實標記
10. 內容品質檢查整併成 `crawl/quality.py`（純搬移＋改名，行為不變）
11. `discover.py` 的首頁/分類頁 scrape 補上網站自己的繞過 headers（reuters.com 沒這個會 401）
12. `discover.py` 幫首頁 scrape 換一條乾淨的連線，不沿用 RSS/sitemap 探測失敗過的連線（reuters.com 連線本身會被記仇擋掉）——11、12 修完，reuters.com 從整場 session 的 0% 變成有真實內容
13. 用 8 角度程式碼審查（code-review skill）抓到兩個真的 bug：`fetch_with_retries()` 瀏覽器導覽的狀態碼汙染了舊的 httpx 內容配對（可能回傳假的 200 成功）、`_is_article_url()` 排除清單檢查順序在 UUID/日期檢查之後（會被繞過）
14. 分類/discover 一致性修正：`discover` 指令的 `-c` 驗證行為對齊 `sites` 指令、`crawl_sites()` 的結果加上 `skipped_domains` 讓沒有分類對照的站台不再無聲跳過、discover.py 的 JS 版文章網址判斷改成從 Python 常數生成（不再手動維護兩份）
15. 首頁 scrape 的連線策略微調：先試共用連線省一次 TLS 交握，失敗才換新連線（reuters.com 修法留著，但不再對每個站台都強制多開連線）；`_parse_rss()`/`_parse_sitemap()` 也套用追蹤參數去重
16. **`_belongs_to_domain()` 用字串包含判斷網域，導致 `thomsonreuters.com` 被誤判成 `reuters.com` 的一部分**——今天最後一輪完整測試手動抽查內容時才發現，8 角度程式碼審查沒抓到。已修成精確主機名比對，Python 版跟 Playwright 瀏覽器路徑用的 JS 版都修了

完整 commit 訊息請見 `git log`，每個都寫了「為什麼」跟怎麼驗證的。

## 7. 下一步建議

依價值/成本排序：

1. **對 ticker/quote 頁跟畫廊/彙整頁加專門判斷**：這是目前壓低 reuters.com（跟未來可能加入的其他新聞社型站台）內容有用率的主因，比繼續排查「不可用」站台的優先度更高，因為它直接影響已經在用的站台的資料品質。
2. **排查其他「不可用」站台是不是也是同一種 header/連線 bug**：reuters.com 從 0% 變成有真實內容，根因是我們自己的程式碼沒送對 header／沿用了被弄髒的連線——不是網站真的擋死。bloomberg.com/fnlondon.com/spglobal.com 等 8 個站台還沒逐一排查過。
3. **`_try_rss()`/`_try_sitemap()` 也套用網站的繞過 headers**，跟首頁/分類頁 scrape 一致，目前這兩個還是寫死通用 UA。
4. **建立長期監控機制**，而不是單次測試——例如排程定期小量抓取，累積成功率的時間序列，才能分辨「這站真的變差了」還是「這次剛好被擋」（cnbc.com 這次從 27% 掉到 0% 就是活生生的例子）。
5. **重新評估要不要繼續投資 wsj.com**：確認是真的被 DataDome 擋死（不像 reuters.com 是我們自己的 bug），如果研究上非它不可，可能要考慮完全不同的策略（例如改用官方 API 或訂閱存取），而不是繼續打地鼠。
6. **考慮加一個「內容相關性」欄位**，跟現有的「有沒有抓到內容」分開追蹤，讓資料庫使用者能篩掉 reuters.com 那類技術上成功但離題的文章。
