# 專案規劃

## 目標

依照信用情緒論文的 Figure 2，從 FT／WSJ 新聞建構**信用風險情緒指標**：

```
Text（news-to-db）→ Content（清理）→ Topic（Source-LDA 挑出信用新聞）→ Sentiment（FinBERT）→ 依日期彙總
```

- 本地 Windows 用 SQLite 開發測試，最後部署到實驗室 Linux（MongoDB、tmux、AnyDesk 遠端）。
- MongoDB 原始資料只讀，結果寫到 `credit_*` collection。

## 各階段進度

| 階段 | 指令 | 狀態 |
|---|---|---|
| Text | news-to-db | 完成 |
| Content | `python -m csent.clean` | 完成 |
| Topic：語料 | `python -m csent.topic.corpus` | 完成 |
| Topic：知識來源 | `scripts/fetch_knowledge_sources.py` | 完成（暫定，待教授確認） |
| Topic：Source-LDA | `python -m csent.topic.source_lda` | **進行中**：信用主題在刪除主題時全部被刪 |
| Topic：挑選文章 | 同上 | 待 Source-LDA 解決後再調門檻 |
| Sentiment | `python -m csent.sentiment` | 完成（用測試資料跑過） |
| 彙總 | `python -m csent.aggregate` | 完成（頻率待確認） |
| 實驗室部署 | `scripts/run_stage.sh` | 還沒做 |

## 目前卡住的問題

照官方做法訓練時，**信用主題全部被刪掉**（詳見 [EXPERIMENTS.md](EXPERIMENTS.md) E4、E5）：

- 信用主題學到的詞是正確的（例如 bankruptcy：creditor、debtor、court、chapter），問題不是學錯，是**太小**。
- 已知主題加起來約佔一半的詞，但分散在 155 個主題裡，每個平均只有約 850 個詞，比自由主題（約 1,400）小。官方規則是刪掉詞數最少的主題，所以已知主題吃虧，信用主題（合計只佔 0.9%）最先被刪。
- 論文自己也有這個現象：Reuters 的 80 個已知主題最後只剩 15 個。

## 下一步：用 quick 模式測試解決方案

每個方案跑一次 quick 約 3 分鐘，以合格指標比較（見 [DECISIONS.md](DECISIONS.md) D13）。

| 方案 | 做法 | 符合論文嗎 | 要改什麼 |
|---|---|---|---|
| A | 跑完整的 1,000 輪確認 | 完全符合 | 不用改，約 2 小時 |
| B | 自由主題數 K 調小（10～20） | 只改參數 | `--set num_free_topics=20` |
| C | 刪除規則改用論文正文的「文章數門檻」 | 符合論文正文，和官方程式不同 | 新增一個 `PruningRule` 類別 |
| D | 合併重疊的已知主題（150 → 50～80） | 符合 | 重新整理 `scripts/subject_topics.csv` |
| E | 信用主題不刪 | **不符合**，要教授同意 | 新增一個 `PruningRule` 類別 |
| F | 先寬鬆篩選語料（只留財經類） | 方法符合，資料有篩選 | 要教授同意 |

建議順序：C ＋ D → 若仍不合格，再和教授討論 E 或 F。

## 待教授確認

| 項目 | 目前的暫定值 |
|---|---|
| 知識來源（150 個主題清單、5 個信用主題） | `scripts/subject_topics.csv`、`scripts/fetch_knowledge_sources.py` |
| 自由主題數 K | 100（官方 Reuters 設定） |
| 刪除規則（官方程式 vs 論文正文的文章數門檻） | 官方程式 |
| 挑選門檻（信用主題比例） | 0.2 |
| 合格指標 | 見 DECISIONS D13 |
| 彙總頻率 | 日（D） |
| 排除的版面 | 無 |
| μ、σ | 待重新搜尋 |

## 程式結構

```
csent/
  config.py, dates.py, utils.py       設定、日期解析、共用小工具（批次、雜湊抽樣）
  storage/                            資料存取（原始資料只讀）
    sources.py                          ArticleSource 介面：SQLiteSource、MongoSource
    stores.py                           ResultStore 介面：SQLiteStore、MongoStore
    subjects.py                         ProQuest 主題標籤
  clean.py                            Content 階段（CLI）
  topic/
    corpus.py                           BoW 語料：建立（CLI）、載入（Corpus）
    knowledge.py                        知識來源：載入、Wikipedia 下載
    selection.py                        由主題比例挑信用文章（不是論文內容）
    source_lda/
      kernels.py                          numba Gibbs 抽樣核心
      prior.py                            已知主題先驗：g 校正、λ 積分
      pruning.py                          刪除主題規則（PruningRule 介面，可替換）
      model.py                            SourceLDAParams、SourceLDA（訓練）、FittedSourceLDA（結果）
      __main__.py                         訓練＋輸出＋挑選（CLI）
  sentiment.py                        Sentiment 階段（CLI）
  aggregate.py                        彙總（CLI）
  evaluation/                         只給實驗用，不進正式流程
    splits.py, labels.py, metrics.py    held-out 切分、信用標籤、指標與合格判定
scripts/                              一次性或實驗用的指令
  fetch_knowledge_sources.py, subject_topics.csv
  build_credit_labels.py, quick_test.py, search_mu_sigma.py
  run_stage.sh                        實驗室用 tmux 跑某個階段
```

**SOLID 的對應**：

| 原則 | 做法 |
|---|---|
| 單一職責 | 每個模組只做一件事：抽樣核心、先驗、刪除規則、訓練流程、挑選文章、資料存取各自分開 |
| 開放封閉 | 刪除規則是 `PruningRule` 介面，新增規則只要加一個類別，不用改抽樣程式 |
| 里氏替換 | SQLite 和 MongoDB 的讀寫類別有相同介面，任一個都能用在所有階段 |
| 介面隔離 | `ArticleSource`（讀）和 `ResultStore`（寫）分開，只讀的階段不會碰到寫入 |
| 依賴反轉 | `SourceLDA` 接收刪除規則和知識來源物件，不自己決定用哪一種；斷詞方式也從外面傳給 `load_sources` |

## 部署（實驗室）

```bash
git clone https://github.com/yue806161/credit-sentiment.git
cd credit-sentiment
# config.yaml：source.backend 和 output.backend 改成 mongo
export MONGODB_URI=mongodb://...
scripts/run_stage.sh clean --limit 1000 --write
tmux attach -t csent-clean
```
