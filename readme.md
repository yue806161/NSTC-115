環境名稱:NSTC-115-1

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
- `-c` / `--category`：自己標記分類（例如 `finance`），程式不會自動判斷
- `--sites-js`：改用別份 sites.js（沒有短旗標，少用）

### `batch` — 一次抓多篇

```bash
crawler batch "https://a.com/1" "https://a.com/2" -n 5 -c finance
# 或用檔案（每行一個 URL，# 開頭當註解）：
crawler batch -f urls.txt -o ./articles -c finance
```
- `-f` / `--file`：URL 清單檔
- `-n` / `--concurrency`：併發數（預設 5）

### `discover` — 找某網站最近的文章連結（不抓內文）

```bash
crawler discover ft.com -d 7d -l 20
```
- `-d` / `--since`：`today`、`Nd`（例如 `7d`）、或 `YYYY-MM-DD`
- `-l` / `--limit`：最多抓幾筆

### `sites` — 對指定網站清單各自 discover + 批次抓（不用任何 API key）

```bash
crawler sites ft.com wsj.com -d 7d -l 15 -n 5 -c finance -p
```
- `sites`：要抓的網域清單（可以給多個，用空格分開）
- `-p` / `--progress`：把抓取進度即時印到 stderr
- `-l` 是**每個網站**各自的上限，不是全部加起來的上限

### `search` — 用關鍵字跨站搜尋 + 批次抓（需要 `BRAVE_API_KEY`）

```bash
export BRAVE_API_KEY="你的key"   # 去 https://brave.com/search/api/ 申請
crawler search "inflation" -s ft.com -d 7d -l 10 -c finance
```
- `-s` / `--site`：限定搜尋在單一網站內（不給就是跨全部支援的網站搜尋）
- 沒設 `BRAVE_API_KEY` 會直接回報 `{"ok": false, "error": "BRAVE_API_KEY not set", ...}`，不會假裝成功

### `install-browser` — 安裝 Playwright 用的 Chromium（少數站台需要瀏覽器繞過才用得到）

```bash
crawler install-browser
```

### 在 Python 裡直接呼叫（不透過 CLI）

```python
import asyncio
from crawl.actions import fetch, batch, discover, crawl_sites, crawl_search, install_browser

result = asyncio.run(fetch("https://www.ft.com/content/xxxx", category="finance"))
```
`install_browser()` 是同步函式，其他都要 `await`／`asyncio.run()`。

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
