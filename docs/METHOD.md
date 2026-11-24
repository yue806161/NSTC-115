# 方法說明：Source-LDA

論文：Wood, Tan, Wang & Arnold, "Source-LDA: Enhancing probabilistic topic models using prior knowledge sources", ICDE 2017（PDF 在 `reference/Source-LDA.pdf`）。官方程式：[ucla-scai/Source-LDA](https://github.com/ucla-scai/Source-LDA)。

## 模型

主題模型直接用作者的 C++ 程式（D19），放在 repo 根目錄 [source-lda/](../source-lda/README.md)，從 ucla-scai/Source-LDA bc58ea9 複製後只改了編譯問題和「不刪主題」（兩主題設計需要）。

| 部分 | 論文 | 作者程式（`source-lda/src/`） |
|---|---|---|
| 已知主題的先驗 | X_t[w] = 來源 t 中詞 w 的次數 + ε（Definition 3） | `srclda.cpp`：`Load_deltas` |
| λ | 每個已知主題一個 λ ~ N(μ, σ)，先驗變成 X^g(λ)，抽樣時把 λ 積分掉（Eq. 3） | `srclda.cpp`（`-mu`、`-sigma`、`-A`） |
| 校正函數 g | 讓 JS divergence 隨 λ 線性變化（Fig. 4） | `gtpoints.cpp`（`src_lda -g` 先算好存檔，執行時有這個檔才用） |
| 抽樣 | collapsed Gibbs（Algorithm 1） | `srclda.cpp`：`Sample`；多執行緒 `srclda_parallel.cpp` |
| 刪除多餘主題 | Section III-C-3 | `srclda.cpp`：`prune()`（**我們的修改版關掉了**） |
| 輸出 | θ、φ（Eq. 1、Eq. 4） | `theta.dat`、`phi.dat`、`corpus_t.dat`、`vocab.dat` |

執行與評估的腳本見 [credit-sentiment/native/README.md](../credit-sentiment/native/README.md)。

## 論文、官方程式、我們的設定

| 項目 | 論文 | 官方程式（Reuters 指令） | 我們 |
|---|---|---|---|
| α | 50/T | 50/T | 50/T |
| β | 200/V | 200/V | 200/V |
| 疊代 | 1,000 輪後收斂 | 1,000 | 1,000（約 250 輪就收斂） |
| μ、σ | 找 perplexity 局部最小，Reuters 是 0.7、0.3 | 0.7、0.3 | 1、0（`-mu=1 -sigma=0`，依信用標籤選，不是論文的選法，E10） |
| σ 的意義 | 寫法不一致 | 標準差 | 標準差 |
| λ 積分點 | 沒寫 | 25 點，[μ−2σ, μ+2σ] ∩ [0, 1] | 同官方 |
| ε | 很小的正數 | DBL_EPSILON（2.22×10⁻¹⁶） | 同官方 |
| 自由主題 K | 沒寫 | 100 | 1（教授指示，D16） |
| 刪除主題 | 刪掉出現在太少文章裡的主題 | 第 100 輪起每 100 輪刪最小的主題，3/4 輪時剩 K 個 | 不刪（只有 2 個主題；修改版把 `prune()` 關掉） |
| 已知主題 | 整個資料集的 Reuters 類別 → Wikipedia，80 個（49 個出現在樣本） | — | 1 個信用主題（23 篇信用條目合成，教授指示） |
| 文章數 | 2,000 | — | 1,956（v1_2k）；作者程式用 held-out 切分後的 1,771 篇訓練 |

## 論文的知識來源（Reuters 實驗）

`data/reuters/ks.dat` 有 80 個主題，每個主題的文本只有 35～5,800 詞：

| 類別 | 數量 | 例子 |
|---|---|---|
| 總體經濟 | 14 | interest rates、trade、consumer price index、money supply、unemployment |
| 貨幣 | 17 | 日圓、瑞士法郎、港幣、加幣 |
| 能源 | 5 | crude oil、natural gas、gasoline |
| 商品、農產、金屬 | 44 | coffee、gold、copper、wheat、sugar、rubber |

其中 49 個出現在 2,000 篇語料裡，最後只有 15 個留下來（「回傳 100 個主題，其中 15 個有標籤」）。**沒有任何信用相關的主題。**

## 我們的知識來源

見 [DECISIONS.md](DECISIONS.md) D10～D12、D15。

目前只有 1 個信用主題（D16）：23 篇信用相關的 Wikipedia 條目合成一篇文本，清單在 `scripts/fetch_knowledge_sources.py` 的 `CREDIT_TITLES`。

```bash
python scripts/fetch_knowledge_sources.py --config config.v1_2k.yaml   # → <topic.prior_dir>/credit/credit_risk.txt
```

先前試過的 150 個 ProQuest 標籤主題（D10～D12、D15）已依 D16 刪除，紀錄保留在 DECISIONS、EXPERIMENTS E5～E6。

## 不是論文內容的部分

- **挑選信用文章**（`native/load_selection.py`）：信用主題在一篇文章的比例（theta.dat 的 credit_risk）≥ 門檻就算信用相關。Source-LDA 論文只負責產生主題，挑文章是為了接上 FinBERT。
- **多輪篩選**（`native/cascade_native.py`）：把挑中的文章再跑一次模型，不是論文的做法（ISSUES I6）。
- **評估**（`evaluation/`、`native/eval_native.py`、`scripts/build_credit_labels.py`）：用 ProQuest 信用標籤算 AUC、precision、recall，只用來比較設定，不進正式流程。
