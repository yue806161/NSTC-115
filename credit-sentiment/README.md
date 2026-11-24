# credit-sentiment

依照 Figure 2（NLP procedure for constructing the credit-focused sentiment measure）建構新聞的信用風險情緒指標：Content → Topic → Sentiment → 彙總。

![Figure 2: NLP procedure for constructing the credit-focused sentiment measure](reference/figure2.png)

| 流程圖方塊 | 對應指令 |
|---|---|
| Text：Media sources → Downloader → Database | news-to-db（已完成） |
| Content：Stanford NER 移除實體 → 去標點／停用詞、小寫、詞形還原 → 移除 LM 情緒詞（D17） | `python -m csent.clean` |
| Topic：Credit Risk Prior knowledge → Source-LDA → Generate topic → Select credit-risk related articles | `native/fetch_knowledge_sources.py`、`python -m csent.topic.corpus`，再用作者的 Source-LDA 程式（[native/](native/README.md)） |
| Sentiment：Put the entity, countries, and sentiment words back to original articles → FinBERT | `python -m csent.sentiment`（用原始 full_text，不用清理版） |

原始新聞由同一個 repo 的 [news-to-db](../news-to-db/README.md) 匯入。本專案**只讀**原始資料，結果寫到另外的地方：
- 本地測試：讀 news-to-db 的 SQLite（`mode=ro` 唯讀開啟），結果寫到 `output/` 下的 SQLite
- 實驗室：讀 MongoDB `FinancialTimes` / `WSJ`（只用 `find`），結果寫到 `credit_*` collection，**必須加 `--write`** 才會真的寫入，否則只印出 dry run

## 文件

計劃文件（規劃、問題清單、決策、修改紀錄、實驗、方法）放在 repo 根目錄的 [docs/](../docs/)，索引見[根目錄 README](../README.md#文件)。

## 環境

和 news-to-db 共用一個環境，定義在 repo 根目錄的 [environment.yml](../environment.yml)：

```bash
mamba env create -f ../environment.yml        # 已有環境就改用 mamba env update -n <環境名稱> -f ../environment.yml
python -m spacy download en_core_web_sm
```

- 本地 Windows 的環境名稱是 `NSTC-115-2`。
- 實驗室有 GPU 時，先照 https://pytorch.org 的指令安裝對應 CUDA 的 torch，再跑上面的指令。
- FinBERT 權重第一次執行時會從 HuggingFace 下載。如果實驗室無法連外，先在別台下載好，把 `HF_HOME` 指向快取資料夾。
- **LM 詞表**：從 Notre Dame SRAF 下載 Loughran-McDonald Master Dictionary（CSV），存成 `resource/Loughran-McDonald_MasterDictionary.csv`。不進 git。

## 設定檔

| 設定檔 | 用途 | 結果存放 |
|---|---|---|
| `config.yaml` | 全部文章 | `output/results_test.db`、`output/topic/` |
| `config.2k.yaml` | 約 2,000 篇（論文的規模，`clean --sample-rate 0.0115`），開發和實驗都用這個 | `output/s2-4_2026-11-24_v0.7.1_2k/` |

### 每次執行的資料夾

從頭跑一次 pipeline 時，結果放在 `output/` 底下自己的資料夾，資料夾裡放一份 `config.yaml`。命名規則是 `s<階段>_<日期>_v<版本>_<篇數>`，例如 `s1-4_2026-11-23_v0.7.1_10k`：

- 階段：s1 Text（news-to-db）、s2 Content（清理）、s3 Topic（Source-LDA）、s4 Sentiment（FinBERT ＋ 彙整），寫實際跑了哪幾段，例如 `s3-4`
- 日期：開始跑的那天
- 版本：程式版本，見 [docs/CHANGELOG.md](../docs/CHANGELOG.md) 開頭的版本表
- 篇數：抽樣寫 `2k`、`10k`，整個資料集寫 `all`

`config.2k.yaml` 原名 `config.v1_2k.yaml`（2026-11-24 改名），指向最新的 2k 執行資料夾。舊版本的試跑資料打包在 `output/archive/`（見裡面的 README）。

相對路徑以設定檔所在資料夾為準。標示 **PROVISIONAL / TBD** 的項目要等信用情緒論文或教授確認（見 [docs/PLAN.md](../docs/PLAN.md)）。

## 執行

每個階段都是獨立指令，共用以下選項：

| 選項 | 說明 |
|---|---|
| `--config PATH` | 使用其他設定檔 |
| `--limit N` | 只處理 N 篇，用來試跑、估算時間 |
| `--source FT\|WSJ\|all` | 只處理某一報 |
| `--overwrite` | 已有結果的文章也重算（預設會跳過，所以中斷後可以接著跑） |
| `--write` | 輸出到 MongoDB 時必須加，否則為 dry run |

```bash
python -m csent.clean --sample-rate 0.0115     # Content：Stanford NER 移除實體、清理、移除 LM 情緒詞 → clean_tokens（含被移除的詞與位置，供情緒階段還原）
python native/fetch_knowledge_sources.py      # 信用主題的先驗（23 篇 Wikipedia 條目合成）→ resource/credit_prior/
python -m csent.topic.corpus                   # BoW 語料 → <topic.out_dir>
# Topic：用作者的 Source-LDA 程式挑信用文章，寫進 topic_selection（見 native/README.md）
python native/export_orig.py <資料夾>
python native/cascade_native.py <資料夾> <結果資料夾>          # 只跑一輪（D20）
python native/eval_native.py <結果資料夾>
python native/load_selection.py <結果資料夾> --round 1
python -m csent.sentiment --save-sentences     # spaCy 斷句 + FinBERT → sentiment_articles（及 sentiment_sentences）
python -m csent.aggregate                      # 彙總 → <output.csv_dir>/sentiment_D.csv（只算目前被挑中的文章）
```

- `clean` 找不到 LM 詞表時會停止。只在本地測試時可以加 `--skip-lm`。
- `--sample-rate` 依文章 id 的雜湊值固定抽樣，每次都是同一批文章。不加就處理全部。
- Topic 階段的作者程式要先編譯（[source-lda/README.md](../source-lda/README.md)）。`native/` 的腳本都用 `--config` 指定設定檔。

## 實驗工具

```bash
python native/build_credit_labels.py --config config.2k.yaml --raw-dir ../news-to-db/Data --newsdb ../news-to-db   # 一次就好
python native/cascade_native.py <資料夾> <結果資料夾> 3     # 備案：多輪篩選，每輪挑中的文章再跑一次（D20 不採用）
python native/eval_native.py <結果資料夾>                   # 每輪的 AUC、precision、recall 和主題用詞
```

- `build_credit_labels.py` 依 ProQuest 主題標籤（設定檔的 `evaluation.credit_subjects`）產生 `<topic.out_dir>/credit_labels.csv`，`eval_native.py` 用它算指標。
- 2026-11-23 以前的實驗（E1～E10）是用自己寫的 Python 版 Source-LDA 跑的，那套程式已刪除，紀錄保留在 [docs/EXPERIMENTS.md](../docs/EXPERIMENTS.md)。

## 實驗室（Linux ＋ tmux）

```bash
git clone https://github.com/yue806161/NSTC-115.git    # 整合 repo，credit-sentiment 在裡面
cd NSTC-115/credit-sentiment
# config.yaml：source.backend、output.backend 改成 mongo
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

`id` 就是原始文章的 ProQuest ID（Mongo 的 `_id`）。彙總 CSV 依 `period × source`（FT、WSJ、ALL）各一列，包含 `mean_score`（文章分數的平均）和 `pooled_score`（把句數加總後再算）。

## 測試

```bash
python -m pytest
```
