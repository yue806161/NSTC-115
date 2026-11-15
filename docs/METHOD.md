# 方法說明：Source-LDA

論文：Wood, Tan, Wang & Arnold, "Source-LDA: Enhancing probabilistic topic models using prior knowledge sources", ICDE 2017（PDF 在 `refference/Source-LDA.pdf`）。官方程式：[ucla-scai/Source-LDA](https://github.com/ucla-scai/Source-LDA)。

## 模型

| 部分 | 論文 | 程式位置 |
|---|---|---|
| 已知主題的先驗 | X_t[w] = 來源 t 中詞 w 的次數 + ε（Definition 3） | `topic/source_lda/prior.py` |
| λ | 每個已知主題一個 λ ~ N(μ, σ)，先驗變成 X^g(λ)，抽樣時把 λ 積分掉（Eq. 3） | `prior.py`：`lambda_weights`、`KnownPrior` |
| 校正函數 g | 讓 JS divergence 隨 λ 線性變化（Fig. 4） | `prior.py`：`estimate_g`、`GCalibration` |
| 自由主題 | 對稱先驗 β（Eq. 2） | `kernels.py` |
| 抽樣 | collapsed Gibbs（Algorithm 1） | `kernels.py`：`_sweep` |
| θ、φ | Eq. 1、Eq. 4 | `model.py`：`compute_theta`、`compute_phi` |
| 刪除多餘主題 | Section III-C-3 | `pruning.py` |
| perplexity | held-out 文章用 Gibbs 估計（Section III-C-5a） | `model.py`：`heldout_perplexity`；`kernels.py`：`_sweep_test` |

## 論文、官方程式、我們的設定

| 項目 | 論文 | 官方程式（Reuters 指令） | 我們 |
|---|---|---|---|
| α | 50/T | 50/T | 50/T |
| β | 200/V | 200/V | 200/V |
| 疊代 | 1,000 輪後收斂 | 1,000 | 1,000（約 250 輪就收斂） |
| μ、σ | 找 perplexity 局部最小，Reuters 是 0.7、0.3 | 0.7、0.3 | 0.7、0.3，待重新搜尋 |
| σ 的意義 | 寫法不一致 | 標準差 | 標準差 |
| λ 積分點 | 沒寫 | 25 點，[μ−2σ, μ+2σ] ∩ [0, 1] | 同官方 |
| ε | 很小的正數 | DBL_EPSILON（2.22×10⁻¹⁶） | 同官方 |
| 自由主題 K | 沒寫 | 100 | 100（暫定） |
| 刪除主題 | 刪掉出現在太少文章裡的主題 | 第 100 輪起每 100 輪刪最小的主題，3/4 輪時剩 K 個 | 同官方（可換規則） |
| 已知主題 | Reuters 類別 → Wikipedia，80 個 | — | ProQuest 標籤 → Wikipedia，150 個 ＋ 信用 5 個 |
| 文章數 | 2,000 | — | 1,956（v1_2k） |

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

見 [DECISIONS.md](DECISIONS.md) D10～D12。清單在 `scripts/subject_topics.csv`，下載用 `scripts/fetch_knowledge_sources.py`。

## 不是論文內容的部分

- **挑選信用文章**（`topic/selection.py`）：把信用主題在一篇文章的比例加總當作信用分數，達到門檻就算信用相關。Source-LDA 論文只負責產生主題，挑文章是為了接上 FinBERT。
- **快速測試與合格指標**（`evaluation/`、`scripts/quick_test.py`）：只用來比較設定，不進正式流程。
