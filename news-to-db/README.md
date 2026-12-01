# news-to-db

把 ProQuest 匯出的報紙 `.txt`(Financial Times、Wall Street Journal)拆成欄位,寫入資料庫。可用 `--db` 選擇 MongoDB(預設)、SQLite 或兩者都寫。

## 環境安裝

和 credit-sentiment 共用一個環境，定義在 repo 根目錄的 [environment.yml](../environment.yml)：

```bash
mamba env create -f ../environment.yml
mamba activate NSTC-115-text-project
```

環境名稱為 `NSTC-115-text-project`。不想 activate 的話,在指令前加 `mamba run -n NSTC-115-text-project` 即可。

> Windows 上如果專案路徑含中文,`mamba env create -f` 可能讀不到 YAML,把 `environment.yml` 複製到純英文路徑再建即可。

## 資料夾結構

```
Data/
  FT/        Financial Times 的 ProQuest txt(organize 後為 FT/<YYYY>/<MM>/)
  WSJ/       Wall Street Journal 的 ProQuest txt(organize 後為 WSJ/<YYYY>/<MM>/)
  test/      測試解析用的小檔（2026-09-10 匯出），預設不會匯入
  sqlite/    產生的資料庫 news.db(自動建立)

位置、來源資料夾名稱都可以在 config.yaml 改。
```

- 資料夾名稱 **`Data` 要大寫**。Linux 檔案系統分大小寫,`data/` 和 `Data/` 是不同資料夾。
- `Data/` 已在 `.gitignore`,原始新聞全文與資料庫不會被 commit。
- 標準檔名是 `ProQuestDocuments-YYYY-MM-DD第N頁.txt`(例如 `ProQuestDocuments-1996-05-31第一頁.txt`)。存檔時打錯的檔名(`--`、`第N頁` 前多一個 `.`、`.txt.txt`、`第一頁txt` 等)匯入前會自動改回標準檔名,見 [COMMANDS.md](COMMANDS.md#fix-names修正檔名)。
- 檔名不影響解析,日期等資訊都從檔案內容讀取。只有 `organize` 用檔名裡的日期決定放進哪個年/月資料夾。

## 使用方式

所有指令、選項和設定檔說明見 **[COMMANDS.md](COMMANDS.md)**。

| 指令 | 用途 |
|---|---|
| `python main.py [import] [路徑 ...]` | 解析並寫入資料庫（不寫指令名稱時就是 import） |
| `python main.py fix-names [路徑 ...]` | 把檔名改成標準格式 |
| `python main.py organize [路徑 ...]` | 修正檔名後，依年/月整理資料夾 |
| `python main.py clean-empty` | 從資料庫刪除沒有內文的文章 |
| `python main.py stats` | 各來源的筆數、容量與狀態，可指定年月 |

## 設定

預設值集中在 [config.yaml](config.yaml)：資料夾與 SQLite 路徑、來源資料夾與 MongoDB collection 的對應、MongoDB 連線、「沒有內文」的判斷、各指令預設寫哪個資料庫。命令列選項會蓋過設定檔；`--config` 可以改用另一份設定檔。每一項的說明見 [COMMANDS.md 的設定檔一節](COMMANDS.md#設定檔-configyaml)。

MongoDB 帳密不要寫進 config.yaml（會進 git），請用環境變數 `MONGODB_URI`。

## 去重與重複執行

- 以 `ProQuest 文件識別碼`(`proquest_id`)當唯一鍵,用 upsert 寫入(MongoDB 的 `_id` 也是它)。
- 同一篇文章出現在多個檔案(例如匯出日期區間重疊),或整批重跑,都會合併成一筆,不會重複。
- 重跑時內容欄位會被新資料覆蓋;`created_at` 保持第一次寫入的時間。
- 單一檔案解析失敗只會印警告並跳過,不影響其他檔案。

## 資料庫欄位

SQLite 的 `news` 表。MongoDB 文件的欄位相同,只是沒有 `proquest_id` 欄位,ProQuest 文件識別碼存在 `_id`:

| 欄位 | 來源(txt 內的欄位) |
|---|---|
| `proquest_id` | ProQuest 文件識別碼(主鍵) |
| `publication_title` | 出版物名稱 |
| `title` | 標題 |
| `publication_date` | 出版日期,轉成日期:MongoDB 是 Date(UTC 當天 00:00),SQLite 是 `YYYY-MM-DD` 文字。解析不了時為空 |
| `publication_date_raw` | 出版日期的原始文字(例如 `Aug 11, 2026`),永遠保留 |
| `section` | 區段 |
| `url` | 文件 URL |
| `abstract` | 摘要 |
| `full_text` | 全文 |
| `author` | 作者 |
| `created_at` | 第一次寫入資料庫的時間(程式產生,UTC)。MongoDB 是 Date,SQLite 是 ISO 文字 |

舊版 SQLite 缺少 `section`、`created_at`、`publication_date_raw` 時,下次執行會自動補欄位,不需要刪檔重建。

注意:MongoDB 的舊資料若 `publication_date`、`created_at` 還是字串,型別會跟新資料不一致,請清掉 collection 後重匯。

2026-11-23 以前匯入的資料,有約 600 篇的 `proquest_id`(MongoDB 的 `_id`)中間夾著空格(例如 `248 783254`),重匯會變成另一筆不含空格的新文件,舊的那筆不會被覆蓋。SQLite 可以直接把 `proquest_id`、`url` 的空格去掉;MongoDB 的 `_id` 不能改,請清掉 collection 後重匯。

## txt 檔格式與解析方式

- 每筆新聞以一行 60 個底線(`____...`)分隔;檔案最後一段(聯絡我們、條款)不是新聞,會被略過。
- 一筆新聞內,各欄位之間以空行分隔,每個欄位以 `中文欄位名: 內容` 開頭;`全文` 的多個段落之間沒有空行。
- 繁體與簡體中文介面匯出的欄位名稱都認得(例如 `ProQuest 文件識別碼` / `ProQuest 文档 ID`、`全文` / `全文文献`)。
- 匯出檔有時會在文字中間插入空格(例如 `248 783254`、`Fin ancial Times`)。`proquest_id` 和 URL 本來就不會有空格,所以解析時會把空格全部去掉;標題、出版物名稱等其他欄位分不出哪些空格是多出來的,保留原樣。
- 只有已知欄位名稱(白名單)且出現在區塊**第一行**才視為欄位,避免內文中的 `She added: ...` 這類文字被誤判。

## 測試

```bash
python -m pytest tests
```

測試只用暫存資料夾和臨時 SQLite,不會讀寫 `Data/`,也不讀 repo 的 config.yaml(`tests/conftest.py` 會把預設設定檔換成暫存的),不需要 MongoDB。

| 檔案 | 測什麼 |
|---|---|
| `tests/test_files.py` | 檔名正規化規則、`fix-names`(撞名、大小寫、dry-run、重跑)、`organize`(依檔名或內容日期、不覆蓋、清空資料夾) |
| `tests/test_parser_and_stats.py` | 空內文判斷(含 Python 與 MongoDB 規則一致)、年月範圍、stats 的數字與表格 |
| `tests/test_main.py` | 各指令從命令列執行的結果:import、fix-names、organize、clean-empty、stats |
| `tests/test_config.py` | config.yaml 的讀取、合併、驗證、路徑基準,以及各指令是否照設定執行、命令列是否優先 |

MongoDB 的 `stats --db mongo` 需要真的伺服器才能驗證,目前沒有自動測試。

## 專案結構

```
main.py                  入口:import / fix-names / organize / clean-empty / stats
config.yaml              預設設定
COMMANDS.md              指令與設定說明
newsdb/config.py         讀取 config.yaml
newsdb/parser.py         ProQuest txt 解析、空內文判斷
newsdb/files.py          檔名修正、分年分月整理、來源資料夾判斷
newsdb/stats.py          stats 指令的統計與表格輸出
newsdb/db/sqlite_db.py   SQLite 寫入
newsdb/db/mongo_db.py    MongoDB 寫入
tests/                   pytest 測試
```
