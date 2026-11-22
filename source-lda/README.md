# source-lda：作者原始程式（修改版）

來源：[ucla-scai/Source-LDA](https://github.com/ucla-scai/Source-LDA) commit bc58ea9（2017-05-18），論文 Wood, Tan, Wang & Arnold, "Source-LDA: Enhancing probabilistic topic models using prior knowledge sources"（ICDE 2017）。作者原本的使用說明在 [README.upstream.md](README.upstream.md)。

- 只複製了 `src/`、`LICENSE`、作者的 README。作者 repo 裡的 `data/`、`tests/`、論文 PDF（約 115 MB）沒有複製。
- 授權沿用作者的 **AGPL-3.0**（[LICENSE](LICENSE)）。這個資料夾的程式改過，對外散布時必須維持 AGPL 並附上原始碼。我們的 Python 程式是用 `subprocess` 另外開一個程式來執行它，沒有連結在一起。
- git 歷史裡，`chore(source-lda): vendor upstream code at bc58ea9` 是作者原版，下一個 commit 就是我們全部的修改。改過的檔案開頭都有一行 `// Modified 2026-11 for NSTC-115` 說明。

## 改了什麼

| 類別 | 檔案 | 改了什麼 | 原因 |
|---|---|---|---|
| 編譯 | `conceptlda_parallel.cpp`、`eda_parallel.cpp`、`srclda_parallel.cpp`、`gtpoints.cpp` | thread 函式和 `GtPoints::map` 結尾補上 `return` | MinGW 上沒有回傳值會當掉 |
| 編譯 | `utility.h` | 加 `#define _USE_MATH_DEFINES`、`#include <cstdint>` | Windows 上找不到 `M_PI`、`uint32_t` |
| 演算法 | `srclda.cpp` | `prune()` 開頭直接 `return` | 原版在第 200 輪會把主題刪到只剩 K 個；兩主題設計（1 信用＋1 非信用）不能刪 |
| 演算法 | `srclda.cpp` | 空的主題不隱藏 | 同上 |
| 輸出 | `srclda.cpp` | 非信用主題命名為 `not_credit_risk` | 原版用數字 `0`，不好辨認 |
| 編譯 | `src/Makefile` | 輸出檔名改成 `src_lda_noprune` | 和作者原版的執行檔區分 |

「不刪主題」是寫死的，所以原版的刪主題功能不能用。要用原版就從作者的 repo 另外編譯。

## 編譯

需要 GSL 和 C++11。Windows 在 MSYS2 MinGW64 shell 裡先裝 `mingw-w64-x86_64-gsl`：

```bash
cd source-lda/src
make        # 產生 src_lda_noprune(.exe)，不進 git
```

Windows 執行時，`D:\Program\msys64\mingw64\bin` 要在 PATH 裡，否則存檔時會 bad_alloc。用 `credit-sentiment/native/cascade_native.py` 執行的話會自動加；位置不同就設環境變數 `MINGW_BIN`。

## 怎麼用

流程（匯出語料 → 多輪篩選 → 評估 → 寫進 `topic_selection`）見 [credit-sentiment/native/README.md](../credit-sentiment/native/README.md)。
