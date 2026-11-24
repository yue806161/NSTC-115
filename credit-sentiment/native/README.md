# 用作者的 Source-LDA 程式跑 Topic 階段（兩主題設計）

主題模型用的是 repo 根目錄的 [source-lda/](../../source-lda/README.md)：作者原始程式的修改版（不刪主題、非信用主題命名為 `not_credit_risk`）。這個資料夾放執行它的腳本。

設定：1 個信用主題＋1 個非信用主題（`-K=1`）、λ 固定 1（`-mu=1 -sigma=0`）、每輪 1,000 次疊代、`-P=1`、不加 `-raw`（輸出原生格式）。信用主題比例 ≥ 0.5 的文章算挑中。

## 腳本

| 腳本 | 用途 |
|---|---|
| `fetch_knowledge_sources.py` | 下載信用主題的先驗（23 篇 Wikipedia 條目合成一篇），一次就好 |
| `build_credit_labels.py` | 依 ProQuest 主題標籤產生 `<topic.out_dir>/credit_labels.csv`，給 `eval_native.py` 評估用 |
| `export_orig.py` | 把我們的語料和信用先驗轉成作者程式的輸入格式（input.dat 一篇一行、ks.dat 信用先驗、ids.txt 文章 id）。先用 held-out 切分拿掉約 10% 文章 |
| `cascade_native.py` | 執行作者程式，預設跑一輪（D20）。第三個參數給輪數可以跑多輪（每輪挑中的文章進下一輪），多輪目前只是備案 |
| `eval_native.py` | 把原生輸出整理成 `topic_words.csv`、`articles.csv`，對照 ProQuest 信用標籤算 AUC、precision、recall，並把每輪的 phi.dat 複製到 `phi/` |
| `load_selection.py` | 把某一輪挑中的文章寫進 `topic_selection`，接著就能跑 sentiment、aggregate |

## 流程（在 `credit-sentiment/` 下執行）

先編譯作者程式（見 [source-lda/README.md](../../source-lda/README.md)），再：

```bash
D=output/s2-4_2026-11-22_v0.5.0_2k/original_code
python native/export_orig.py $D/data_d17 --config config.v1_2k.yaml
python native/cascade_native.py $D/data_d17 $D/cascade_native_d17
python native/eval_native.py $D/cascade_native_d17 --config config.v1_2k.yaml
python native/load_selection.py $D/cascade_native_d17 --round 1 --config config.v1_2k.yaml
python -m csent.sentiment --config config.v1_2k.yaml --save-sentences
python -m csent.aggregate --config config.v1_2k.yaml
```

- `export_orig.py`、`eval_native.py`、`load_selection.py` 用 `--config` 指定設定檔，沒給時讀 `config.yaml`。2026-11-24 以前前兩支寫死讀 `config.v1_2k.yaml`，所以舊的執行資料夾裡有 `run_native_with_config.py` 包一層。
- `eval_native.py` 需要 `<topic.out_dir>/credit_labels.csv`（`native/build_credit_labels.py` 產生）。
- `load_selection.py` 會把 `topic_selection` 換成這一輪的結果，不在這次執行裡的舊資料列會刪掉。輸出到 MongoDB 時要加 `--write`。
- Windows 上 `cascade_native.py` 會把 `D:\Program\msys64\mingw64\bin` 加進 PATH，否則 exe 存檔時會 bad_alloc；位置不同就設 `MINGW_BIN`。
- 結果放在 `output/`（不進 git）。目前第四階段用的是第 1 輪挑中的 928 篇。2026-11-22 的三輪結果（多輪篩選，現在是備案）見 `output/s2-4_2026-11-22_v0.5.0_2k/original_code/cascade_native_d17/README.md`。
