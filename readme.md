環境名稱:NSTC-115-1

## 新環境安裝步驟

在一台全新的電腦上要重新跑起來，照順序做：

1. **裝 Python 環境**：裝 Miniforge（或任何 conda 發行版），建立環境（名稱不強制要叫 `NSTC-115-1`，只是沿用習慣）：
   ```bash
   conda create -n NSTC-115-1 python=3.11
   conda activate NSTC-115-1
   ```
2. **拉專案 + 裝套件**：
   ```bash
   git clone https://github.com/yue806161/NSTC-115-CreditRisk_TextSignals.git
   cd NSTC-115-CreditRisk_TextSignals
   pip install -e ".[test]"
   ```
   這裡用 `pip install -e`，專案沒有用 `uv`（沒有 `uv.lock`／`environment.yml`），`pyproject.toml` 是標準 setuptools 設定。
3. **裝 Playwright 瀏覽器**（少數站台需要瀏覽器繞過才用得到）：
   ```bash
   crawler install-browser
   ```
4. **準備 MongoDB**：本機灌一個、用 Docker 起一個容器，或直接接 Atlas 之類的雲端服務都可以，細節見下面「相依資料」。
5. **（選用）`BRAVE_API_KEY`**：只有要用 `search` 指令才需要，見下面「使用方法」。
6. **驗證裝好了沒**：
   ```bash
   pytest --cov=src --cov-report=term-missing
   ```
   測試全部用假物件跑（`mongomock`／假瀏覽器），不需要真的 MongoDB 或網路連線就能過，過了就代表環境裝對了。

`config/sites.js` 已經 commit 進 repo，`git clone` 下來就有，不用另外去抓 BPC 擴充功能的設定檔。

## 相依資料

- `config/sites.js`：bpc-fetch（`src/crawl`）需要的站台繞過策略設定檔，來自 BPC（Bypass Paywalls Clean）瀏覽器擴充功能。
- MongoDB：抓到的文章存在 MongoDB 的 `fetched_articles` collection（資料庫名稱 `bpc_fetch`）。連線資訊用環境變數設定：
  ```bash
  export MONGODB_URI="mongodb://localhost:27017"   # 沒設就用這個預設值
  export MONGODB_DB="bpc_fetch"                     # 沒設也有這個預設值
  ```
  本機或 Docker 起一個 MongoDB 就能用；要接 Atlas 之類的雲端服務，把 `MONGODB_URI` 換成對應的連線字串即可。

## 安裝

```bash
conda activate NSTC-115-1
pip install -e .
```

裝完之後會多一個 `crawler` 指令可以直接打（不用再打 `python src/main.py`）。如果終端機說找不到 `crawler`，通常是 conda 環境的 `Scripts`／`bin` 目錄沒在 PATH 上，重新 `conda activate` 一次通常就會有。

## 使用方法

`--compact` 這個旗標（輸出成一行 JSON，不然預設會印成多行縮排）要放在子指令**後面**，例如 `crawler fetch <url> --compact`，放在最前面沒有效果（argparse 的子指令機制限制）。

### `fetch` — 抓一篇文章

```bash
crawler fetch "https://www.ft.com/content/xxxx" -o ./articles -c finance -i
```
- `-o` / `--out-dir`：存檔資料夾
- `-i` / `--incremental`：已經抓過（MongoDB 的 `fetched_articles` 裡查得到）就跳過
- `-c` / `--category`：自己標記分類（自由文字，例如 `finance`），程式不會自動判斷，只是存進資料庫的欄位
- `--sites-js`：改用別份 sites.js（沒有短旗標，少用）

### `batch` — 一次抓多篇

```bash
crawler batch "https://a.com/1" "https://a.com/2" -n 5 -c finance
# 或用檔案（每行一個 URL，# 開頭當註解）：
crawler batch -f urls.txt -o ./articles -c finance
```
- `-f` / `--file`：URL 清單檔
- `-n` / `--concurrency`：併發數（預設 5）
- `-c` / `--category`：同 `fetch`，自由文字標記，不影響抓取行為

### `discover` — 找某網站最近的文章連結（不抓內文）

```bash
crawler discover ft.com -d 7d -l 20
crawler discover ft.com -d 7d -l 20 -c markets   # 鎖定「市場與投資」分類的版面
```
- `-d` / `--since`：`today`、`Nd`（例如 `7d`）、或 `YYYY-MM-DD`
- `-l` / `--limit`：最多抓幾筆
- `-c` / `--category`：`config/site_categories.json` 裡的正式分類代碼（用 `crawler categories` 查有哪些、哪些網站有對應版面），會鎖定去抓該分類在這個網站上的專屬版面，不是自由文字；給不認得的代碼會被當成沒指定分類處理，不會噴錯
- `--sites-js`：改用別份 sites.js（沒有短旗標，少用）

### `categories` — 列出正式分類代碼、媒體類型、每個網站的分類版面對應

```bash
crawler categories
```
沒有其他參數。回傳三塊：
- `categories`：正式分類代碼與中文說明（`macro_policy`／`markets`／`banking_credit`／`corporate`／`technology`／`other`）
- `site_types`：媒體類型代碼（`journal`／`daily`／`newswire`／`broadcast`）
- `sites`：每個網站的媒體類型，以及它有對應版面的分類（`discover -c`／`sites -c` 只對這裡列出的分類生效，其他分類等於沒鎖定）

### `sites` — 對指定網站清單各自 discover + 批次抓（不用任何 API key）

```bash
crawler sites ft.com wsj.com -d 7d -l 15 -n 5 -c markets -p
```
- `sites`：要抓的網域清單（可以給多個，用空格分開）
- `-p` / `--progress`：把抓取進度即時印到 stderr
- `-l` 是**每個網站**各自的上限，不是全部加起來的上限
- `-c` / `--category`：如果是 `crawler categories` 列出的正式代碼，會鎖定每個網站對應的分類版面去抓（同時也存進資料庫的 `category` 欄位）；不是正式代碼就退化成跟 `fetch` 一樣的自由文字標記，不影響抓取範圍
- 沒有對應分類版面（或網域完全沒被辨識）的網站會被跳過，回傳結果裡的 `skipped_domains` 會列出來

### `search` — 用關鍵字跨站搜尋 + 批次抓（需要 `BRAVE_API_KEY`）

```bash
export BRAVE_API_KEY="你的key"   # 去 https://brave.com/search/api/ 申請
crawler search "inflation" -s ft.com -d 7d -l 10 -c finance
```
- `-s` / `--site`：限定搜尋在單一網站內（不給就是跨全部支援的網站搜尋）
- `-c` / `--category`：自由文字標記（跟 `fetch`／`batch` 一樣，不會鎖定搜尋範圍）
- 沒設 `BRAVE_API_KEY` 會直接回報 `{"ok": false, "error": "BRAVE_API_KEY not set", ...}`，不會假裝成功

### `install-browser` — 安裝 Playwright 用的 Chromium（少數站台需要瀏覽器繞過才用得到）

```bash
crawler install-browser
```

### 在 Python 裡直接呼叫（不透過 CLI）

```python
import asyncio
from crawl.actions import fetch, batch, discover, crawl_sites, crawl_search, install_browser, list_categories

result = asyncio.run(fetch("https://www.ft.com/content/xxxx", category="finance"))
```
`install_browser()`／`list_categories()` 是同步函式，其他都要 `await`／`asyncio.run()`。

## 測試

```bash
pip install -e ".[test]"
pytest --cov=src --cov-report=term-missing
```
160+ 個測試、90% 覆蓋率，全部用假的 HTTP／瀏覽器物件跑（資料庫測試用 `mongomock` 假物件），不會打到真實網路或連到真的 MongoDB。

## 已知限制

- `reuters.com`／`wsj.com`／`ft.com` 這幾家有部署商用機器人防禦（DataDome／Cloudflare Bot Management／Akamai），這個工具的 UA/Referer 偽裝手法成功率有限，而且同一個網址每次結果可能不一樣（機率式風險評分，不是固定規則）。目前逐站實測的成功率跟資料品質細節見 [`docs/PROJECT_PLAN.md`](docs/PROJECT_PLAN.md)，不在這裡重複列數字（會跟那邊的紀錄不同步）。
- `search` 指令需要自行申請 `BRAVE_API_KEY`。
- `category` 欄位沒有自動分類邏輯，需要呼叫時自己傳。
