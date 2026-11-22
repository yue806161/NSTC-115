# 用作者原始程式跑 Source-LDA（兩主題設計）

作者的原版程式放在 repo 根目錄的 `source-lda/`（git submodule，指向 [ucla-scai/Source-LDA](https://github.com/ucla-scai/Source-LDA) bc58ea9，**不修改、不 push**）。這個資料夾放我們改過的複本和周邊腳本。

## src_noprune/：作者程式的修改版

從 `source-lda/src/` 複製，授權沿用原本的 AGPL-3.0（`src_noprune/LICENSE`）。改了兩類地方：

| 類別 | 檔案 | 改了什麼 | 原因 |
|---|---|---|---|
| 編譯 | `conceptlda_parallel.cpp`、`eda_parallel.cpp`、`srclda_parallel.cpp`、`gtpoints.cpp` | thread 函式和 `GtPoints::map` 結尾補上 `return` | MinGW 上沒有回傳值會當掉 |
| 編譯 | `utility.h` | 加 `#define _USE_MATH_DEFINES`、`#include <cstdint>` | Windows 上 `M_PI`、`uint32_t` 找不到 |
| 演算法 | `srclda.cpp` | `prune()` 開頭直接 `return` | 原版在第 200 輪會把主題刪到只剩 K 個；兩主題設計不能刪 |
| 演算法 | `srclda.cpp` | 空的主題不隱藏 | 同上 |
| 輸出 | `srclda.cpp` | 非信用主題命名為 `not_credit_risk` | 原版用數字 `0`，不好辨認 |

編譯（Windows 要在 MSYS2 MinGW64 shell，先裝 `mingw-w64-x86_64-gsl`）：

```bash
cd credit-sentiment/native/src_noprune
make        # 產生 src_lda_noprune(.exe)，不進 git
```

## 腳本

| 腳本 | 用途 |
|---|---|
| `export_orig.py` | 把我們的語料和信用先驗轉成作者程式的輸入格式（input.dat、ks.dat、ids.txt） |
| `cascade_native.py` | 跑多輪篩選：`-alg=src -K=1 -mu=1 -sigma=0 -I=1000 -P=1`，每輪信用比例 ≥ 0.5 的文章進下一輪 |
| `eval_native.py` | 把原生輸出整理成 `topic_words.csv`、`articles.csv`，並對照 ProQuest 信用標籤算 AUC、precision、recall |
| `load_selection.py` | 把某一輪挑中的文章寫進 `topic_selection`，接著就能跑 sentiment、aggregate |

## 完整流程（在 `credit-sentiment/` 下執行）

```bash
D=output/v1_2k/original_code
python native/export_orig.py $D/data_d17                                  # 先建好資料夾
python native/cascade_native.py $D/data_d17 $D/cascade_native_d17 3
python native/eval_native.py $D/cascade_native_d17
python native/load_selection.py $D/cascade_native_d17 --round 1 --config config.v1_2k.yaml
python -m csent.sentiment --config config.v1_2k.yaml --save-sentences
python -m csent.aggregate --config config.v1_2k.yaml
```

- `export_orig.py`、`eval_native.py` 固定讀 `config.v1_2k.yaml`。
- Windows 上 `cascade_native.py` 會把 `D:\Program\msys64\mingw64\bin` 加進 PATH，否則 exe 存檔時會 bad_alloc；位置不同就設 `MINGW_BIN`。
- 結果放在 `output/`（不進 git）。2026-11-22 的三輪結果見 `output/v1_2k/original_code/cascade_native_d17/README.md`。
