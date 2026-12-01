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
| Text | news-to-db | 完成：985 個 txt，去重後 182,674 篇（v0.7.1 修正 ID 空格）；其中 8,555 篇沒有全文，12-01 起匯入時略過。原始檔已依年/月整理；4 個檔案要重新匯出（I21） |
| Content | `python -m csent.clean` | 完成：教授的四步驟（D17）。整個資料集正在清理（見下方「執行紀錄」） |
| Topic：語料 | `python -m csent.topic.corpus` | 完成 |
| Topic：知識來源 | `native/fetch_knowledge_sources.py` | 完成：教授指示只用 1 個信用主題（23 篇 Wikipedia 條目合成） |
| Topic：Source-LDA | 作者程式（`native/cascade_native.py`，只跑一輪，D19、D20） | 流程完成，**方法待討論**：2 個主題的設計下，信用主題變成「商業新聞那一半」（E7、E9；10k 試跑也一樣） |
| Topic：挑選文章 | `native/load_selection.py` | 作者程式第 1 輪、門檻 0.5：2k 挑中 932 篇（precision 5.0%），10k 挑中 5,458 篇（precision 4.1%） |
| Sentiment | `python -m csent.sentiment` | 完成：2k 試跑 932 篇、16,809 句；10k 試跑 5,458 篇 |
| 彙總 | `python -m csent.aggregate` | 完成：已輸出 `sentiment_D.csv`（頻率待確認） |
| 實驗室部署 | `scripts/run_stage.sh` | 還沒做 |

## 執行紀錄

結果在 `credit-sentiment/output/`，每個資料夾有自己的 README 和 `config.yaml`。

| 資料夾 | 版本 | 篇數 | 內容 |
|---|---|---|---|
| `archive/s2-4_2026-11-22_v0.5.0_2k.zip`（原名 `v1_2k/`） | v0.5.0 | 1,956 | 開發用，E1～E11 的資料；已打包 |
| `archive/s1-4_2026-11-23_v0.6.0_2k.zip` | v0.6.0 | 1,958 | 從 news-to-db 到彙總整個跑一次，已打包；第四階段報告在 `reports/2026-11-24_第四階段報告_2k.docx` |
| `s1-4_2026-11-23_v0.7.1_10k/` | v0.7.1 | 10,483 | 約 1 萬篇計時，推算整個資料集約需 3 天 |
| `s2-4_2026-11-23_v0.7.1_all/`（原名 `full_2026-11-23/`） | v0.7.1 | 約 170,000 | **暫停**（2026-11-24 停下來先跑 2k）：整個資料集，已清理的文章會保留，重跑 `run_full.sh` 就接著做 |
| `s2-4_2026-11-24_v0.7.1_2k/` | v0.7.1 | 1,955 | 用目前版本重跑 2k（約 63 分鐘），`config.2k.yaml` 指向這裡。挑中 932 篇、AUC 0.788；和 v0.6.0 只差 ID 空格影響抽樣的幾篇 |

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
| 能不能讓信用主題更貼近先驗 | 在論文範圍內能調的只有 μ、σ、α（E7 已試，AUC 最高 0.77）。要更強的先驗（例如固定先驗份量）就不符合論文 |
| 語料要不要先篩選 | 如果語料先限縮在財經類，「商業 vs 其他」的切法就不會發生，信用主題才有機會對到信用內容 |
| 挑選門檻 | 暫定 0.5，要依教授的定義決定 |
| μ、σ 怎麼選 | 照論文用 perplexity 選會讓信用主題失效（E10）；能不能改用 μ 1、σ 0 |
| NER 工具 | 用 Stanza（Stanford NLP 的 Python 版），不是 Java 版 Stanford NER（D17） |


## 備案（目前不用）

| 方法 | 說明 |
|---|---|
| 多輪篩選（D20） | 同樣的 2 主題模型重複跑在上一輪挑中的文章上（E8、E9）：跑 3 輪時 precision 約 13～16%（隨機 2.9%）、recall 約 31～33%，信用主題的用詞變成 debt、credit、bond、rating。不是論文的做法，目前 LDA 只跑一輪。`native/cascade_native.py` 第三個參數給輪數就能再跑 |
| 增加商業、政治等主題（D21） | 改成 3 個以上的主題（例如信用、商業、政治、其他），讓商業新聞不要都被信用主題吸走。違反 2 主題的設計（D16），還沒測試 |

## 待教授確認

| 項目 | 目前的暫定值 |
|---|---|
| 信用主題的先驗（23 篇 Wikipedia 條目） | `native/fetch_knowledge_sources.py` 的 `CREDIT_TITLES` |
| 主題數 | 2（教授已定） |
| 挑選門檻（信用主題比例） | 0.5 |
| 彙總頻率 | 日（D） |
| 排除的版面 | 無 |
| μ、σ | 1、0（依信用標籤選，不是論文的選法，E10） |
| NER | Stanza（D17） |

## 程式結構

以下路徑以 `credit-sentiment/` 為準；計劃文件在 repo 根目錄的 `docs/`。

```
csent/
  config.py, dates.py, utils.py       設定、日期解析、共用小工具（批次、雜湊抽樣）
  storage/                            資料存取（原始資料只讀）
    sources.py                          ArticleSource 介面：SQLiteSource、MongoSource
    stores.py                           ResultStore 介面：SQLiteStore、MongoStore
    subjects.py                         ProQuest 主題標籤（評估用）
  clean.py                            Content 階段（CLI）
  topic/
    corpus.py                           BoW 語料：建立（CLI）、載入（Corpus）
    knowledge.py                        知識來源：載入、Wikipedia 下載
  sentiment.py                        Sentiment 階段（CLI）
  aggregate.py                        彙總（CLI）
  evaluation/                         只給實驗用，不進正式流程
    splits.py, labels.py, metrics.py    held-out 切分、信用標籤、AUC
native/                               Topic 階段的腳本：執行作者的 Source-LDA（../source-lda/），見 native/README.md
  fetch_knowledge_sources.py          信用主題的先驗（Wikipedia）
  build_credit_labels.py              ProQuest 信用標籤（評估用）
  export_orig.py, cascade_native.py, eval_native.py, load_selection.py
scripts/
  run_stage.sh                        實驗室用 tmux 跑某個階段
../source-lda/                        作者原始程式的修改版（C++，AGPL-3.0），見 source-lda/README.md
```

Topic 模型本身在作者的 C++ 程式裡跑（D19）。2026-11-23 以前用的是自己寫的 Python 版 Source-LDA（numba），E1～E10 都是用它跑的，已刪除。

**SOLID 的對應**：

| 原則 | 做法 |
|---|---|
| 單一職責 | 每個模組只做一件事：清理、語料、知識來源、情緒、彙總、資料存取各自分開 |
| 開放封閉 | 新的資料來源或輸出只要實作 `ArticleSource`／`ResultStore`，各階段不用改 |
| 里氏替換 | SQLite 和 MongoDB 的讀寫類別有相同介面，任一個都能用在所有階段 |
| 介面隔離 | `ArticleSource`（讀）和 `ResultStore`（寫）分開，只讀的階段不會碰到寫入 |
| 依賴反轉 | 各階段透過 `open_source`／`open_store` 拿到讀寫物件，不自己決定用哪一種；斷詞方式也從外面傳給 `load_sources` |

## 部署（實驗室）

```bash
git clone https://github.com/yue806161/NSTC-115.git
cd NSTC-115/credit-sentiment
# config.yaml：source.backend 和 output.backend 改成 mongo
export MONGODB_URI=mongodb://...
scripts/run_stage.sh clean --limit 1000 --write
tmux attach -t csent-clean
```
