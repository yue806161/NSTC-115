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
| Content | `python -m csent.clean` | 完成：已改成教授的四步驟（D17），v1_2k 已重跑 |
| Topic：語料 | `python -m csent.topic.corpus` | 完成（已用 D17 的 token 重建） |
| Topic：知識來源 | `scripts/fetch_knowledge_sources.py` | 完成：教授指示只用 1 個信用主題（23 篇 Wikipedia 條目合成） |
| Topic：Source-LDA | `python -m csent.topic.source_lda` | **進行中**：2 個主題的設計下，信用主題變成「商業新聞那一半」（E7；換成教授的前處理後仍一樣，E9） |
| Topic：挑選文章 | 同上 | 待 Source-LDA 解決後再調門檻 |
| Sentiment | `python -m csent.sentiment` | 完成（用測試資料跑過） |
| 彙總 | `python -m csent.aggregate` | 完成（頻率待確認） |
| 實驗室部署 | `scripts/run_stage.sh` | 還沒做 |

## 目前卡住的問題

完整的問題清單（含優先順序、相依關係、給教授的問題）見 [ISSUES.md](ISSUES.md)。

教授的設計（DECISIONS D16）：全部只有 2 個主題，1 個信用、1 個非信用。實際跑出來（EXPERIMENTS E7）：

- 只有 2 個主題時，每個詞都得分給其中一個。信用先驗的用詞比較接近商業新聞，所以**信用主題吸收了整個商業、市場類的內容**（37～56% 的詞），另一半是政治和一般新聞。
- 對照 ProQuest 信用標籤，最好的一組 AUC 0.77、precision 5.1%（隨機是 2.9%），挑中 900 多篇。等於挑出的是「商業新聞」，不是「信用新聞」。
- 信用新聞在隨機樣本裡只佔約 3%，2 個主題的模型很難把它單獨切出來。
- 照教授的前處理四步驟（D17）重跑後結果幾乎一樣（E9），問題不在前處理。
- 照論文用 perplexity 選 μ、σ（E10），最佳值會讓先驗失效、信用主題變成政治新聞（AUC 0.33）；目前的 μ 1、σ 0 是用信用標籤選的。

## 下一步：要和教授討論

| 問題 | 說明 |
|---|---|
| 2 個主題的結果是否符合預期 | 信用主題目前等於「商業新聞」。教授的原意如果是「信用 vs 非信用」，需要確認這樣的結果能不能用 |
| 多輪篩選要不要採用 | 同樣的 2 主題模型重複跑在上一輪挑中的文章上（E8、E9）：λ 固定 1、跑 3 輪時 precision 約 14～16%（隨機 2.9%）、recall 約 33%，信用主題的用詞也變成 debt、credit、bond、rating。不是論文的做法，要教授同意；輪數和每輪門檻也要定 |
| 增加一個商業新聞的主題 | 改成 3 個主題（信用、商業、其他），讓商業新聞有地方去。違反 2 主題的設計（D16），還沒測試 |
| 能不能讓信用主題更貼近先驗 | 在論文範圍內能調的只有 μ、σ、α（E7 已試，AUC 最高 0.77）。要更強的先驗（例如固定先驗份量）就不符合論文 |
| 語料要不要先篩選 | 如果語料先限縮在財經類，「商業 vs 其他」的切法就不會發生，信用主題才有機會對到信用內容 |
| 挑選門檻 | 暫定 0.5，要依教授的定義決定 |
| μ、σ 怎麼選 | 照論文用 perplexity 選會讓信用主題失效（E10）；能不能改用 μ 1、σ 0 |
| NER 工具 | 用 Stanza（Stanford NLP 的 Python 版），不是 Java 版 Stanford NER（D17） |


## 待教授確認

| 項目 | 目前的暫定值 |
|---|---|
| 信用主題的先驗（23 篇 Wikipedia 條目） | `scripts/fetch_knowledge_sources.py` 的 `CREDIT_TITLES` |
| 主題數 | 2（教授已定） |
| 挑選門檻（信用主題比例） | 0.5 |
| 合格指標 | 見 DECISIONS D13 |
| 彙總頻率 | 日（D） |
| 排除的版面 | 無 |
| μ、σ | 1、0（依信用標籤選，不是論文的選法，E10） |
| NER | Stanza（D17） |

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
  fetch_knowledge_sources.py          信用主題的先驗（Wikipedia）
  build_credit_labels.py, quick_test.py, search_mu_sigma.py, cascade_test.py
  run_stage.sh                        實驗室用 tmux 跑某個階段
native/                               作者原始程式（不刪主題的修改版）和多輪篩選腳本，見 native/README.md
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
git clone https://github.com/yue806161/NSTC-115-pipeline.git
cd NSTC-115-pipeline/credit-sentiment
# config.yaml：source.backend 和 output.backend 改成 mongo
export MONGODB_URI=mongodb://...
scripts/run_stage.sh clean --limit 1000 --write
tmux attach -t csent-clean
```
