# 修改紀錄

依時間排序，記錄改了什麼、為什麼改。決策的完整理由見 [DECISIONS.md](DECISIONS.md)，數據見 [EXPERIMENTS.md](EXPERIMENTS.md)。

## 版本

方法還沒定案，所以用 0.x。改方法或加功能時升次版（第二碼），修 bug 時升修訂版（第三碼）。`output/` 底下每次執行的資料夾名稱會帶版本號（見 README）。

| 版本 | 日期 | 內容 |
|---|---|---|
| v0.1.0 | 2026-11-14 | 第一版，流程接通（Topic 是 placeholder） |
| v0.2.0 | 2026-11-15 | Python 版 Source-LDA、知識來源、快速測試、重構 |
| v0.3.0 | 2026-11-16 | 改成 2 個主題（教授指示） |
| v0.4.0 | 2026-11-20 | 前處理照教授的四步驟（D17） |
| v0.5.0 | 2026-11-22 | 第四階段接上作者程式第 1 輪的結果 |
| v0.6.0 | 2026-11-23 | 併入 NSTC-115，Topic 改用作者程式（D19） |
| v0.7.0 | 2026-11-23 | LDA 只跑一輪，多輪與多主題留作備案（D20、D21） |
| v0.7.1 | 2026-11-23 | news-to-db 匯入時去掉 ProQuest ID、網址裡的空格 |

## 2026-11-14　第一版（commit `b36d0ad`）

- 建立 Figure 2 的流程：Content（清理）→ Topic → Sentiment（spaCy 斷句 ＋ FinBERT）→ 彙總。
- 本地讀 news-to-db 的 SQLite（唯讀），實驗室讀 MongoDB（只讀，結果寫到 `credit_*`，要加 `--write`）。
- Topic 階段先只有 placeholder，讓後面的階段能測。
- 原因：先把資料流接通，主題模型等看完論文再做。

## 2026-11-14～15　資料與清理

| 修改 | 原因 |
|---|---|
| `clean --sample-rate`：用文章 id 的雜湊值固定抽樣 | 本地測試要用固定的同一批文章。v1_2k 用 0.0115，約 2,000 篇，和論文同規模 |
| `filters.date_to` 設上限 | 部分下載檔混進 2026 年的文章 |
| `filters.min_words`：跳過「無法使用。」 | ProQuest 沒有全文（D4） |
| 移除完整的 LM 正負詞表 | D5 |
| 清理改成一次 `nlp.pipe` 串流 | 原本每批重開 worker，很慢 |
| `aggregate` 只算目前被挑中的文章 | 換了挑選方法後，舊的情緒分數不能混進來 |

## 2026-11-14～15　Source-LDA

| 修改 | 原因 |
|---|---|
| 照論文 Section III-C 實作完整 Source-LDA（numba） | 使用者要求照論文做（D6）；沒有現成的 Python 套件 |
| 知識來源先用 30 個手選 Wikipedia 條目 | 論文的知識來源是 Wikipedia。之後在 D10 換掉 |
| 信用主題比例 ≥ 門檻就挑中 | 接上 FinBERT 需要；不是論文內容 |
| 新增 v2（`prior_weight`）、v3（標籤新聞當先驗） | 想改善信用主題被拉走的問題。之後棄用（D7） |
| 加上 held-out perplexity、訓練 log-likelihood、`search_mu_sigma.py` | μ、σ 要照論文用 perplexity 找（D8）；同時檢查收斂 |
| held-out 切分用加鹽的雜湊值 | 抽樣也用 crc32(id)，不加鹽的話抽中的文章會全落在同一邊 |
| 改成官方程式的做法：刪除主題、λ 積分範圍、ε、K = 100 | 論文沒寫清楚的細節照官方程式（D9） |
| 被刪掉的主題在 θ 裡比例為 0 | 被刪掉的主題已經不在模型裡 |
| 知識來源改成 ProQuest 標籤 150 個 ＋ 信用 5 個（`fetch_knowledge_sources.py`） | 照論文的步驟（D10～D12） |
| 訓練每 10 輪印出進度（速度、剩下的主題、預估剩餘時間） | 長時間訓練時要看得到在跑 |
| 記錄每次刪除了哪個主題、第幾輪、當時幾個詞 | 分析信用主題為什麼被刪 |

## 2026-11-15　快速測試與合格指標

- 新增 `scripts/quick_test.py`：smoke（約 1 分鐘）、quick（約 3 分鐘）、full（約 2 小時）三種模式，跑完自動判定合格指標，結果記在 `quick_tests.csv`，不寫入資料庫。
- 新增 `scripts/build_credit_labels.py`：用 ProQuest 的信用標籤當近似答案，算 AUC 和 precision。
- 原因：完整訓練一次要 2 小時，要比較多種解決方案，需要能快速跑、有明確標準的方式（D13）。

## 2026-11-15　重構：只保留 v1、SOLID 結構

**刪除**

| 刪掉的 | 原因 |
|---|---|
| `config.v2.yaml`、`config.v3.yaml` | v2、v3 棄用：不符合論文（D7） |
| `scripts/build_prior_from_subjects.py` | 只給 v3 用 |
| `scripts/fetch_prior_wikipedia.py` | 舊的 30 個手選主題，已被 `fetch_knowledge_sources.py` 取代；下載函式移到 `csent/topic/knowledge.py` |
| `csent/topic/select.py`（placeholder 挑選） | Source-LDA 已經能挑文章，不再需要 |
| `topic.method`、`topic.prior_weight`、`prior_folders`、`.tokens` 支援 | 只給 v2／v3 用 |

**拆分**

| 原本 | 拆成 |
|---|---|
| `csent/db.py` | `csent/storage/sources.py`（只讀）、`stores.py`（結果）、`subjects.py`（主題標籤） |
| `csent/topic/source_lda.py`（510 行） | `source_lda/kernels.py`、`prior.py`、`pruning.py`、`model.py`、`__main__.py`，加上 `topic/knowledge.py`、`topic/selection.py` |
| 腳本裡重複的切分、指標程式 | `csent/evaluation/splits.py`、`labels.py`、`metrics.py` |
| 各處重複的雜湊抽樣 | `csent/utils.py`：`in_hash_sample` |

- 刪除主題規則抽成 `PruningRule` 介面，設定檔用 `topic.pruning` 選擇（目前有 `authors_code`、`none`）。
- `scripts/fetch_prior_subjects.py` 改名為 `fetch_knowledge_sources.py`。
- 文件拆成 `docs/` 下的修改紀錄、決策紀錄、專案規劃、實驗紀錄、方法說明。
- 驗證：14 個測試通過；重構後重跑 smoke，結果和重構前完全相同。

## 2026-11-15　主題清單改從全部文章取

| 修改 | 原因 |
|---|---|
| 新增 `csent/topic/subject_tags.py`：標籤清理、合併、排名 | 原本是臨時腳本，改成正式程式才能重現 |
| 新增 `scripts/build_topic_list.py`：從全部文章的標籤排名產生 `subject_topics.csv` | 照論文，用整個資料集的分類清單（D15） |
| 新增 `scripts/tag_titles.csv`：標籤對應 Wikipedia 條目的人工對照表 | 對應關係要能檢查、修改；遇到沒對應過的標籤，程式會停下來列出 |
| 知識來源改放 `resource/knowledge_sources/`（`topic.prior_dir`） | 新舊清單分開，避免舊檔案混進來；`fetch_knowledge_sources.py` 會列出不在清單裡的多餘檔案 |
| `fetch_wikipedia` 遇到消歧義頁會報錯 | 新清單的 Investigation 抓到的是消歧義頁，改對應到 Criminal investigation |

## 2026-11-16　改成 2 個主題（教授指示）

| 修改 | 原因 |
|---|---|
| 信用先驗合成 1 個主題：`resource/credit_prior/credit/credit_risk.txt`（23 篇條目） | 教授：全部只有 2 個主題，1 個信用、1 個非信用（D16） |
| `fetch_knowledge_sources.py` 只下載信用主題 | 不再設一般主題 |
| 設定：`num_free_topics: 1`、`pruning: none`、`threshold: 0.5`、合格指標的信用主題 ≥ 1 | 配合 2 個主題 |
| 刪除 150 個一般主題的工具和資料：`scripts/build_topic_list.py`、`tag_titles.csv`、`subject_topics.csv`、`csent/topic/subject_tags.py`、`resource/knowledge_sources/` | 依 D16 不再使用 |

## 2026-11-16　多輪篩選實驗

- 新增 `scripts/cascade_test.py`：同樣的 1 信用 ＋ 1 非信用模型，重複跑在上一輪挑中的文章上，每輪對照信用標籤。不寫入資料庫。
- 原因：使用者提議。2 個主題時第 1 輪只能切出「商業新聞」，想看重複切下去能不能切出信用新聞（結果見 EXPERIMENTS E8）。

## 2026-11-16　問題清單

- 新增 `docs/ISSUES.md`：目前所有還沒解決的問題，用 issue 格式列出優先順序、相依關係、卡在誰，以及要問教授的問題。
- README 的合格指標說明改成「信用主題留下 ≥ 1/1」，配合 2 個主題的設定。

## 2026-11-20　前處理照教授的四步驟（D17）

| 修改 | 原因 |
|---|---|
| `clean.py` 的 NER 與詞形還原從 spaCy 換成 Stanza（Stanford NLP） | 教授指定 Stanford NER |
| 清理時把移除的實體、LM 情緒詞連同字元位置存進 `clean_tokens.entities`、`sentiment_words` | 步驟 4 要把它們還原到原句 |
| 情緒階段每一句附上句中的實體與情緒詞（`sentiment_sentences.entities`、`sentiment_words`） | 句子層級情緒分類、辨識情緒對象 |
| `load_lm_words` 改回傳 詞 → 正面／負面 | 還原時要知道情緒詞的方向 |
| SQLite 結果檔自動補上新欄位 | 舊的 `results_*.db` 不用刪 |
| 設定檔 `clean`：拿掉 `spacy_model`、`n_process`，新增 `ner_model`、`device` | Stanza 用 GPU 加速，不用多行程 |

## 2026-11-21～22　D17 後重跑與 μ、σ 搜尋

| 修改 | 原因 |
|---|---|
| `NSTC-115-2` 的 PyTorch 換成 CUDA 版（2.14.1+cu126） | 原本是 CPU 版，Stanza 用不到本機的 GTX 1650；清理從每秒 0.28 篇變成約 0.8 篇 |
| v1_2k 的 `clean_tokens` 用 D17 前處理重跑，舊的備份成 `results.before_d17.db` | D17 換了 NER 和詞形還原 |
| FT 結尾的版權句不另外刪除 | 使用者決定（D18） |
| 用新 token 重建語料，重跑 E7、E8 的設定 | 結果見 EXPERIMENTS E9 |
| 作者原始程式的 3 輪篩選用新語料重跑（`output/s2-4_2026-11-22_v0.5.0_2k/original_code/cascade_native_d17/`），新增 `cascade_native.py`、`eval_native.py`；舊的 spaCy 版輸出移到資源回收筒 | 給教授的 phi.dat 要跟上新的前處理；只保留最新版本 |
| 照論文方式在 2 主題設定下搜尋 μ、σ（42 組），舊設定的結果改名為 `mu_sigma_search.e3_old_design.csv` | D8；結果見 EXPERIMENTS E10 |
| ISSUES、PLAN 補上 E9、E10、Stanza 的問題與要問教授的事 | 回報教授前整理 |

## 2026-11-22　第四階段接上作者程式第 1 輪的結果

| 修改 | 原因 |
|---|---|
| 作者程式第 1 輪挑中的 928 篇寫進 `topic_selection`，跑完 Sentiment 和彙總 | 使用者要用只跑一輪 LDA 的結果；數據見 EXPERIMENTS E11 |

## 2026-11-23　併入整合 repo NSTC-115，Topic 改用作者程式（D19）

| 修改 | 原因 |
|---|---|
| credit-sentiment 和 news-to-db、text-signals 用 git subtree 合成一個 repo（NSTC-115），commit 紀錄保留 | 整條 pipeline 放在一起，實驗室只要 clone 一次 |
| 作者的 Source-LDA 放進 repo 根目錄 `source-lda/`：先放原版（bc58ea9），再套用不刪主題和編譯修正 | git 歷史本身記錄改了什麼（AGPL 要求）；不再依賴 submodule |
| 新增 `native/`：`export_orig.py`、`cascade_native.py`、`eval_native.py`（原本只在不進 git 的 output 裡，路徑改成相對路徑），以及 `load_selection.py` | 作者程式的執行、評估，和把挑中的文章接到第四階段 |
| 刪除 Python 版 Source-LDA（`csent/topic/source_lda/`、`selection.py`）、`quick_test.py`、`search_mu_sigma.py`、`cascade_test.py`、`evaluation.pass`、numba | D19：Topic 只用作者程式 |
| 設定檔的 `topic` 只留 `prior_dir`、`dictionary`、`out_dir` | 其他參數只有 Python 版在用；作者程式的參數寫在 `native/cascade_native.py` |
| `refference/figure2.png` 改成進 git | README 有用到這張圖 |
| 從 NSTC-115 移除 text-signals（新聞爬蟲） | 資料來源是 ProQuest（news-to-db），資料已在實驗室電腦，爬蟲用不到；程式留在 git 歷史和原 repo |

## 2026-11-23　LDA 只跑一輪，多輪與多主題留作備案（D20、D21）

| 修改 | 原因 |
|---|---|
| `native/cascade_native.py` 預設輪數從 3 改成 1；README、native/README 的流程改成只跑一輪 | 教授決定 LDA 只跑一輪，多輪篩選棄用、留作備案（D20） |
| ISSUES 的 I4、I6 改成「留作備案」，給教授的問題 3、4 劃掉；PLAN 新增「備案」一節 | D20、D21：不增加商業、政治等主題，維持 2 個主題 |


## 2026-11-24　整理 repo 的資料夾（結果不變）

| 修改 | 原因 |
|---|---|
| `refference/` 改名成 `reference/`，論文筆記 `CLAUDE.md` 改名成 `NOTES.md` | 修正拼字；檔名要看得出內容 |
| `docs/` 從 `credit-sentiment/` 搬到 repo 根目錄，文件索引移到根目錄 README | PLAN、ISSUES 等是整個計劃的文件 |
| 根目錄新增 `reports/`（不進 git） | 給教授的進度報告集中放，檔名開頭是日期 |
| news-to-db 的本機資料夾 `data/` 改成 `Data/`，`news/` 的測試檔搬到 `Data/test/` | 程式和 README 都寫 `Data/`，Linux 分大小寫會找不到 |
| `native/export_orig.py`、`eval_native.py` 加 `--config` | 原本寫死讀 `config.v1_2k.yaml`，每個執行資料夾都要複製 `run_native_with_config.py` 包一層 |
| `scripts/build_credit_labels.py`、`fetch_knowledge_sources.py` 搬到 `native/` | 只有 Topic 階段用到，和其他 Topic 腳本放一起 |
| 兩份 `environment.yml` 合併成根目錄一份 | news-to-db 那份是 credit-sentiment 的子集，安裝要兩步 |
| `output/v1_2k` 改名 `s2-4_2026-11-22_v0.5.0_2k`，`output/full_2026-11-23` 改名 `s2-4_2026-11-23_v0.7.1_all` | 照執行資料夾的命名規則 |
| `config.v1_2k.yaml` 改名 `config.2k.yaml`，改讀 `full_run_2026-11-23.db`；v0.5.0、v0.6.0 的 2k 執行資料夾打包成 `output/archive/*.zip` | 舊資料夾不是目前版本的結果；2k 改用 v0.7.1 重跑（`output/s2-4_2026-11-24_v0.7.1_2k/`），結果和 v0.6.0 一致 |
| 整個資料集的執行（`s2-4_2026-11-23_v0.7.1_all/`）暫停 | 先跑 2k；已清理的文章會保留，重跑 `run_full.sh` 就接著做 |

## 2026-12-01　news-to-db 加入檔案整理、清理與統計指令（credit-sentiment 結果不變）

| 修改 | 原因 |
|---|---|
| 匯入前把檔名統一成 `ProQuestDocuments-YYYY-MM-DD第N頁.txt`（`fix-names`） | 335 個檔名有 `--`、`.第一頁`、`.txt.txt`、`第一頁txt` 等錯誤；其中 `…05-31.第一頁txt` 沒有 `.txt` 副檔名，以前一直沒被匯入 |
| `organize`：原始檔搬到 `Data/<來源>/<YYYY>/<MM>/`，已對 985 個檔案執行 | 依年月找檔、只匯入某個月比較方便；執行前後每個檔案的雜湊值都相同 |
| 匯入預設略過全文是「無法使用。」或空白的文章，新增 `clean-empty` 從資料庫刪除 | 8,555 篇 WSJ 沒有全文（D4），credit-sentiment 原本靠 `min_words` 跳過 |
| `stats`：各來源的筆數、容量、重複、空內文、日期範圍，可指定年月或逐年/逐月列出 | 檢查有沒有漏檔、錯檔，不用每次手寫 SQL |
| 預設值集中到 `news-to-db/config.yaml`，指令說明移到 `news-to-db/COMMANDS.md` | 路徑、來源、MongoDB 設定原本散在程式各處；相對路徑以設定檔為準，從哪個資料夾執行都一樣 |
| news-to-db 加 pytest 測試（108 個） | 改名、搬檔、刪資料都不能復原，要先在暫存資料上驗證 |

- 用新程式把全部資料重匯一份 SQLite，和 `full_run_2026-11-23.db` 比對：少的 8,555 篇剛好都是空內文，其餘 174,119 篇的 9 個欄位完全相同。
- 發現 4 個檔案的內容和檔名日期對不上（I21）。
