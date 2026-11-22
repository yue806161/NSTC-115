# NSTC-115 信用風險新聞情緒 pipeline

把國科會 115 計劃的程式整合成一個 repo：從抓新聞、匯入資料庫，到 Source-LDA 挑出信用新聞、FinBERT 算情緒、彙總成時間序列。

## 資料夾

| 資料夾 | 內容 | 原本的 repo |
|---|---|---|
| [text-signals/](text-signals/readme.md) | 新聞爬蟲（CLI `crawler`），文章存到 MongoDB | yue806161/NSTC-115-CreditRisk_TextSignals（`feature/bpc-fetch-eval` 分支） |
| [news-to-db/](news-to-db/README.md) | 把 ProQuest 匯出的 FT、WSJ `.txt` 拆成欄位，寫進 MongoDB／SQLite | yue806161/news-to-db |
| [credit-sentiment/](credit-sentiment/README.md) | 清理 → Source-LDA 挑信用文章 → FinBERT 情緒 → 彙總 | yue806161/credit-sentiment |
| [source-lda/](source-lda/README.md) | Source-LDA 論文作者的 C++ 程式，改成不刪主題（AGPL-3.0） | 複製自 ucla-scai/Source-LDA bc58ea9 |

三個自己的專案用 `git subtree` 合進來，原本的 commit 紀錄都還在。匯入前的 commit 路徑沒有子資料夾前綴，所以 `git log -- credit-sentiment/` 只看得到匯入之後的；要看某個專案的完整舊紀錄，先用 `git log --oneline --merges` 找到「import credit-sentiment」那個 merge commit，再看 `git log <merge commit>^2`。`source-lda/` 是從作者 repo 複製進來的（沒有連到作者的 repo），git 歷史裡先是原版，下一個 commit 是我們的修改。

## Pipeline

| 步驟（Figure 2） | 位置 | 指令 |
|---|---|---|
| Text：抓新聞、匯入資料庫 | `news-to-db/`（`text-signals/` 是另一個新聞來源） | `python main.py <txt>` |
| Content：NER 移除實體、清理、移除 LM 情緒詞 | `credit-sentiment/` | `python -m csent.clean` |
| Topic：Source-LDA 挑信用文章 | `credit-sentiment/`、`source-lda/` | `python -m csent.topic.corpus`，再用 `native/` 的腳本執行作者程式，見 [native/README.md](credit-sentiment/native/README.md) |
| Sentiment：FinBERT（`yiyanghkust/finbert-tone`） | `credit-sentiment/` | `python -m csent.sentiment` |
| 彙總 | `credit-sentiment/` | `python -m csent.aggregate` |

`credit-sentiment` 的設定檔用相對路徑讀 `../news-to-db/Data/sqlite/`，所以資料夾要維持現在的相對位置。

## 下載

```bash
git clone https://github.com/yue806161/NSTC-115.git
cd NSTC-115
```

Topic 階段要先編譯作者程式（需要 GSL、C++11），見 [source-lda/README.md](source-lda/README.md)。

## 環境

| 環境 | 用在 | 建立方式 |
|---|---|---|
| `NSTC-115-text-project` | news-to-db、credit-sentiment | `mamba env create -f news-to-db/environment.yml`，再 `mamba env update -n NSTC-115-text-project -f credit-sentiment/environment.yml` |
| `NSTC-115-1` | text-signals | `pip install -e "text-signals[test]"`，見 [text-signals/readme.md](text-signals/readme.md) |

本地 Windows 的 credit-sentiment 環境叫 `NSTC-115-2`。

## 不進 git 的資料

原始新聞、資料庫、模型輸出、論文 PDF、LM 詞表都不進 git，各專案的 `.gitignore` 有列出。換電腦時要自己複製：

- `news-to-db/Data/`（ProQuest txt、SQLite）
- `credit-sentiment/output/`、`resource/`、`refference/`（`figure2.png` 除外）
- `text-signals/articles/`、`data/`、`config/sites_cache.json`
- `source-lda/src/src_lda_noprune(.exe)`：編譯產生

## 測試

```bash
cd credit-sentiment && python -m pytest      # NSTC-115-text-project 環境
cd text-signals && pytest                    # NSTC-115-1 環境
```
