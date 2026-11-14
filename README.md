# credit-sentiment

依照 Figure 2（NLP procedure for constructing the credit-focused sentiment measure）建構新聞的信用風險情緒指標：Content → Topic → Sentiment → 彙總。

原始新聞由 [news-to-db](https://github.com/yue806161/news-to-db) 匯入。本專案**只讀**原始資料，結果寫到另外的地方：
- 本地測試：讀 news-to-db 的 SQLite（`mode=ro` 唯讀開啟），結果寫到 `output/results.db`
- 實驗室：讀 MongoDB `FinancialTimes` / `WSJ`（只用 `find`），結果寫到 `credit_*` collection，**必須加 `--write`** 才會真的寫入，否則只印出 dry run

## 環境

沿用 news-to-db 的環境，再加 NLP 套件：

```bash
mamba env update -n NSTC-115-text-project -f environment.yml
python -m spacy download en_core_web_sm
```

- 本地 Windows 的環境名稱是 `NSTC-115-2`。
- 實驗室有 GPU 時，先照 https://pytorch.org 的指令安裝對應 CUDA 的 torch，再跑上面的指令。
- FinBERT 權重第一次執行時會從 HuggingFace 下載。如果實驗室無法連外，先在別台下載好，把 `HF_HOME` 指向快取資料夾。
- **LM 詞表**：從 Notre Dame SRAF 下載 Loughran-McDonald Master Dictionary（CSV），存成 `resource/Loughran-McDonald_MasterDictionary.csv`。這個檔案不進 git。

## 設定

所有參數都在 `config.yaml`。相對路徑以 `config.yaml` 所在資料夾為準。
- `source.backend` / `output.backend`：`sqlite`（本地）或 `mongo`（實驗室）
- `filters.date_from` / `date_to`：只處理這個日期範圍內的文章（部分下載檔混進 2026 年的文章，所以設了上限）
- 標示 **TBD** 的項目（版面過濾、主題模型方法、主題數、門檻、彙總頻率）要等論文確認後再填

## 執行

每個階段都是獨立指令，共用以下選項：

| 選項 | 說明 |
|---|---|
| `--limit N` | 只處理 N 篇，用來試跑、估算時間 |
| `--source FT\|WSJ\|all` | 只處理某一報 |
| `--overwrite` | 已有結果的文章也重算（預設會跳過，所以中斷後可以接著跑） |
| `--write` | 輸出到 MongoDB 時必須加，否則為 dry run |
| `--config PATH` | 使用其他設定檔 |

```bash
python -m csent.clean                       # 2. Content：詞形還原、移除停用詞/實體/國名/LM 情緒詞 → clean_tokens
python -m csent.topic.corpus                # 3a. 建立 BoW 語料 → output/topic/
python -m csent.topic.select --placeholder-all   # 3b. 暫代：主題模型尚未實作，先選全部文章 → topic_selection
python -m csent.sentiment --save-sentences  # 4. spaCy 斷句 + FinBERT → sentiment_articles（及 sentiment_sentences）
python -m csent.aggregate                   # 彙總 → output/sentiment_D.csv
```

- `clean` 找不到 LM 詞表時會停止。只在本地測試時可以加 `--skip-lm`，這樣情緒詞不會被移除。
- `topic.select` 在 `config.yaml` 的 `topic.method` 確定前不會自動挑選文章。`--placeholder-all` 或 `--placeholder-ids FILE` 只用來把後面的階段串起來測試，結果的 `method` 欄位會標記為 `placeholder:*`。

### 實驗室（Linux + tmux）

```bash
git clone https://github.com/yue806161/credit-sentiment.git    # 放在新資料夾
cd credit-sentiment
# 修改 config.yaml：source.backend: mongo、output.backend: mongo
export MONGODB_URI=mongodb://...
scripts/run_stage.sh clean --limit 1000 --write   # 背景 tmux，log 存在 logs/
tmux attach -t csent-clean
```

## 結果表

| 表（Mongo 為 `credit_<表名>`） | 內容 |
|---|---|
| `clean_tokens` | `id`、`source`、`publication_date`、`n_tokens`、`tokens`（清理後的詞） |
| `topic_selection` | `id`、`method`、`score`、`selected` |
| `sentiment_articles` | `id`、`source`、`publication_date`、`n_sentences`、`n_positive`、`n_negative`、`n_neutral`、`score` =（正−負）/總句數 |
| `sentiment_sentences` | 加 `--save-sentences` 才會寫：每一句的內容、標籤、機率 |

`id` 就是原始文章的 ProQuest ID（Mongo 的 `_id`）。

彙總 CSV 依 `period × source`（FT、WSJ、ALL）各一列，包含 `mean_score`（文章分數的平均）和 `pooled_score`（把句數加總後再算）。

## 測試

```bash
python -m pytest
```
