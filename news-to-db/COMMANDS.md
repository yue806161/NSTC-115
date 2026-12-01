# news-to-db 指令說明

專案簡介、環境安裝、資料庫欄位見 [README.md](README.md)。

## 總覽

| 指令 | 用途 | 會改到什麼 |
|---|---|---|
| `python main.py [import] [路徑 ...]` | 解析 txt，寫入資料庫（不寫指令名稱時就是 import） | 資料庫；也會把不標準的檔名改掉 |
| `python main.py fix-names [路徑 ...]` | 把檔名改成標準格式 | 原始檔的檔名 |
| `python main.py organize [路徑 ...]` | 修正檔名後，依年/月整理資料夾 | 原始檔的位置 |
| `python main.py clean-empty` | 從資料庫刪除沒有內文的文章 | 資料庫 |
| `python main.py stats` | 各來源的筆數、容量與狀態，可指定年月 | 不改任何東西 |

- 每個指令都可以加 `-h` 看完整選項，例如 `python main.py stats -h`。
- 每個指令都接受 `--config 檔案`，改用另一份設定檔（預設是 `main.py` 旁邊的 [config.yaml](config.yaml)）。
- 預設值都來自 config.yaml；命令列給的選項優先。

### 常用流程

新下載一批匯出檔，放進 `Data/FT` 或 `Data/WSJ` 之後：

```bash
python main.py organize --dry-run     # 1. 先看會改名、搬動哪些檔案
python main.py organize               # 2. 統一檔名，搬進 <來源>/<YYYY>/<MM>/
python main.py stats --by month       # 3. 確認每月筆數、空內文、日期範圍
python main.py                        # 4. 匯入 MongoDB（--db sqlite / both 可改目標）
```

已經在資料庫裡、但沒有內文的舊資料：

```bash
python main.py clean-empty --dry-run  # 先算有幾篇
python main.py clean-empty            # 刪除
```

## 設定檔 config.yaml

| 設定 | 預設 | 用在 | 說明 |
|---|---|---|---|
| `paths.data_dir` | `Data` | import、fix-names、organize、stats | 放來源資料夾（`FT/`、`WSJ/`）的地方 |
| `paths.sqlite_path` | `Data/sqlite/news.db` | import、clean-empty、stats | `--db sqlite` / `both` 用的 SQLite 檔 |
| `sources.<資料夾>.collection` | `FT: FinancialTimes`、`WSJ: WSJ` | import、clean-empty、stats | 來源資料夾對應的 MongoDB collection |
| `sources.<資料夾>.title` | `Financial Times`、`Wall Street Journal` | stats（SQLite） | `publication_title` 含這段文字（忽略空格、大小寫）就算這個來源 |
| `mongo.uri` | `null` | 用到 MongoDB 的指令 | `null` 時用環境變數 `MONGODB_URI`，再沒有就 `mongodb://localhost:27017` |
| `mongo.db` | `115_Text_Project` | 同上 | MongoDB 資料庫名稱 |
| `mongo.timeout_ms` | `5000` | 同上 | 連不上時等多久（毫秒） |
| `empty_full_text.placeholders` | `無法使用`、`无法使用`、`Not available` | import、clean-empty、stats | 全文等於這些字（忽略空格、大小寫、結尾的「。」「.」）就算沒有內文 |
| `import.db` | `mongo` | import | `mongo` / `sqlite` / `both` |
| `import.keep_empty` | `false` | import | `true` = 連沒有內文的文章也匯入 |
| `import.fix_names` | `true` | import | 匯入前先統一檔名 |
| `clean_empty.db` | `mongo` | clean-empty | `mongo` / `sqlite` / `both` |
| `stats.db` | `files` | stats | `files` / `sqlite` / `mongo` |

- **相對路徑以 config.yaml 所在的資料夾為準**，所以從哪個資料夾執行 `python main.py` 結果都一樣。命令列上給的路徑（例如 `python main.py Data/FT/1996`）則照一般習慣，以目前所在的資料夾為準。
- 設定檔裡沒寫的項目會用程式內建的預設值（就是上表的值）。
- `sources` 是整份替換：寫了 `sources` 就要列出所有要用的來源。新增一份報紙（例如 `NYT`）時，在 `sources` 加一項，把檔案放進 `Data/NYT/` 即可。
- config.yaml 會進 git，**不要把 MongoDB 密碼寫在裡面**。帳密放在環境變數：

  ```powershell
  $env:MONGODB_URI = "mongodb://使用者:密碼@主機:27017"
  ```

- 想同時保留多套設定（例如本機和實驗室），複製一份 config.yaml 改名，執行時加 `--config 那份檔案`。
- 設定檔寫錯（找不到檔案、YAML 格式錯、`db` 值不對、`sources` 缺 `collection`）時，指令會印 `error: ...` 並以代碼 2 結束，不會做任何事。

不在設定檔裡、要改程式的：

| 項目 | 位置 |
|---|---|
| 標準檔名格式 `ProQuestDocuments-YYYY-MM-DD第N頁.txt` | [newsdb/files.py](newsdb/files.py) 的 `STANDARD_NAME` 和 `_EXPORT_NAME_RE`（兩者要一起改） |
| txt 欄位名稱（`全文`、`出版日期`…） | [newsdb/parser.py](newsdb/parser.py) 的 `LABEL_MAP` |

## import：匯入資料庫

```bash
python main.py [路徑 ...] [選項]
```

`路徑` 可以是資料夾、單一檔案，或帶萬用字元的檔名，可混用、可給多個。不給路徑時，讀取 `paths.data_dir` 底下每個來源資料夾。

| 想做的事 | 指令 |
|---|---|
| 匯入全部來源 | `python main.py` |
| 整個資料夾（含子資料夾） | `python main.py Data/FT` |
| 只匯入某一年 | `python main.py Data/FT/1996 Data/WSJ/1996` |
| 只匯入某個月 | `python main.py Data/FT/1996/06 Data/WSJ/1996/06` |
| 單一檔案 | `python main.py "Data/FT/1996/05/ProQuestDocuments-1996-05-31第一頁.txt"` |
| 寫入 SQLite | `python main.py --db sqlite` |
| 同時寫入 MongoDB 和 SQLite | `python main.py --db both` |

| 選項 | 預設（config.yaml） | 說明 |
|---|---|---|
| `--db` | `import.db` | `mongo`、`sqlite`、`both` |
| `--sqlite-path` | `paths.sqlite_path` | SQLite 檔 |
| `--mongo-uri` | `mongo.uri` | MongoDB 連線字串 |
| `--mongo-db` | `mongo.db` | MongoDB 資料庫名稱 |
| `--keep-empty` / `--no-keep-empty` | `import.keep_empty` | 是否連沒有內文的文章也匯入 |
| `--fix-names` / `--no-fix-names` | `import.fix_names` | 匯入前是否先統一檔名 |
| `--config` | `config.yaml` | 設定檔 |

- 萬用字元（`*`、`?`、`[`）要用**引號**包住，由程式自己展開。PowerShell / cmd 不會替程式展開，Linux 的 shell 則會提前展開並可能造成錯誤。
- 檔案依路徑中最靠近檔案、名稱和 `sources` 某一項相同的資料夾決定寫入哪個 collection（例如 `Data/FT/1996/06/x.txt` → `FinancialTimes`）。不在任何來源資料夾底下的檔案不會寫入 MongoDB，會印警告並以代碼 1 結束（SQLite 不受影響）。
- 沒有內文的文章預設不匯入，會印出 `Skipped N records with no full text`。像 `Company Amount` 這種很短的表格標題不算空內文，會照常匯入。
- 寫 MongoDB 前要先啟動 MongoDB。連不上時會印 `MongoDB: could not reach ...`，不寫入任何資料並以代碼 1 結束；`--db both` 時 Mongo 失敗不影響 SQLite 寫入。
- 沒有找到任何 txt 時會印 `No .txt files found to parse.` 並以代碼 1 結束。
- 程式不會建立或修改 MongoDB 索引，只用 `proquest_id` 當 `_id` 做 upsert。collection 若已有舊資料，請先確認 `_id` 的格式（`db.FinancialTimes.findOne()`），否則同一篇文章可能以不同 `_id` 重複出現。

執行輸出範例：

```
Found 2 .txt file(s)
  Data/FT/2000/01/ProQuestDocuments-2000-01-01第一頁.txt: 240 records
  Data/FT/2000/01/ProQuestDocuments-2000-01-03第一頁.txt: 251 records
Parsed 491 records total, 491 unique by proquest_id (0 duplicate)
Skipped 3 records with no full text (無法使用。/ blank)
MongoDB 115_Text_Project.FinancialTimes: wrote 491 records (collection now has 491 documents)
```

可以用「Found N .txt file(s)」與每個檔案的筆數確認有沒有漏檔。

## fix-names：修正檔名

```bash
python main.py fix-names --dry-run   # 先看會改哪些
python main.py fix-names             # 處理所有來源資料夾
python main.py fix-names Data/FT/2000
```

| 選項 | 說明 |
|---|---|
| `路徑` | 要處理的資料夾或檔案（預設：所有來源資料夾） |
| `--dry-run` | 只列出會怎麼改，不改名 |
| `--config` | 設定檔 |

把檔名改成標準的 `ProQuestDocuments-YYYY-MM-DD第N頁.txt`：

| 原本 | 改成 |
|---|---|
| `ProQuestDocuments--2000-01-01.第一頁.txt` | `ProQuestDocuments-2000-01-01第一頁.txt` |
| `ProQuestDocuments--2000-07-01.第一頁.txt.txt` | `ProQuestDocuments-2000-07-01第一頁.txt` |
| `ProQuestDocuments-1996-05-31.第一頁txt` | `ProQuestDocuments-1996-05-31第一頁.txt` |
| `ProQuestDocuments-1996-07-02第一頁txt.txt` | `ProQuestDocuments-1996-07-02第一頁.txt` |
| `ProQuestDocuments_1996-6-1 第二页.TXT` | `ProQuestDocuments-1996-06-01第二頁.txt` |

- 各段之間多打或少打的 `-`、`_`、`.`、空格都會統一；月、日補成兩位數；`页` 改成 `頁`；副檔名統一成小寫 `.txt`。
- 看不出是 `ProQuestDocuments-<日期><第N頁>` 的檔名（例如 `x_sample.txt`），或日期不存在（`02-30`）時，只修副檔名，其他不動。
- 改名後的檔名已經有別的檔案時不改，只印警告，請手動確認是不是重複匯出。

## organize：分年、分月整理

```bash
python main.py organize --dry-run    # 先看會改名、搬動幾個檔案
python main.py organize              # 整理所有來源資料夾
```

| 選項 | 說明 |
|---|---|
| `路徑` | 要整理的來源資料夾（預設：所有來源資料夾）。檔案會搬到這個資料夾底下的 `<YYYY>/<MM>/` |
| `--dry-run` | 只報告會怎麼改，不改名也不搬動 |
| `--config` | 設定檔 |

1. 先做一次 fix-names。
2. 每個檔案搬到 `<來源>/<YYYY>/<MM>/`，例如 `Data/FT/2000/ProQuestDocuments--2000-06-30.第一頁.txt` → `Data/FT/2000/06/ProQuestDocuments-2000-06-30第一頁.txt`。
3. 年月取自檔名中的日期；檔名沒有日期時，改用檔案內文章最多的出版月份；兩者都沒有就留在原地並印警告。
4. 搬完後刪除變空的資料夾。目標位置已有同名檔案時不搬，只印警告。重跑不會有任何變動。

有檔案留在原地時以代碼 1 結束。`Data/` 不在 git 裡，搬動後沒有版本可以還原，請先 `--dry-run`。

## clean-empty：刪除沒有內文的文章

```bash
python main.py clean-empty --dry-run              # 只計算數量
python main.py clean-empty                        # 刪 MongoDB 每個來源的 collection
python main.py clean-empty --db sqlite            # 刪 paths.sqlite_path
python main.py clean-empty --db sqlite --sqlite-path Data/sqlite/full_run_2026-11-23.db
python main.py clean-empty --db both
```

| 選項 | 預設（config.yaml） | 說明 |
|---|---|---|
| `--db` | `clean_empty.db` | `mongo`、`sqlite`、`both` |
| `--sqlite-path`、`--mongo-uri`、`--mongo-db` | 同 import | |
| `--dry-run` | 關 | 只計算，不刪除 |
| `--config` | `config.yaml` | 設定檔 |

「沒有內文」的判斷和 import 相同：`full_text` 不存在、空白，或等於 `empty_full_text.placeholders` 其中一項。刪除無法復原，建議先 `--dry-run`。

## stats：筆數、容量與狀態

```bash
python main.py stats                          # 原始檔，全部日期
python main.py stats --year 2000              # 只看 2000 年
python main.py stats --year 2000 --month 6    # 只看 2000 年 6 月
python main.py stats --from 1996-06 --to 1997-03 --by month   # 區間內逐月列出
python main.py stats --by year                # 逐年列出
python main.py stats --db sqlite --sqlite-path Data/sqlite/full_run_2026-11-23.db
python main.py stats --db mongo
```

| 選項 | 預設（config.yaml） | 說明 |
|---|---|---|
| `--db` | `stats.db` | `files`（解析原始檔）、`sqlite`、`mongo` |
| `--data-dir` | `paths.data_dir` | 原始檔所在資料夾（files 模式） |
| `--sqlite-path`、`--mongo-uri`、`--mongo-db` | 同 import | |
| `--year`、`--month` | 全部 | 指定年份，或年份加月份（`--month` 要搭配 `--year`） |
| `--from`、`--to` | 全部 | 日期區間，格式 `YYYY`、`YYYY-MM` 或 `YYYY-MM-DD`，兩端都包含；不能和 `--year` 同時用 |
| `--by` | 不分組 | `year` 或 `month`：每年/每月一列，加上小計 |
| `--config` | `config.yaml` | 設定檔 |

輸出範例：

```
原始檔 Data　日期：全部日期

來源  期間   檔案數  檔案容量   文章數   不重複   重複  空內文   有內文  內文容量        最早        最晚
FT    1996     224  161.9 MB   40,536   40,205    331       0   40,536   86.3 MB  1996-05-31  1996-12-31
FT    2000     311  346.7 MB   76,743   74,809  1,934       0   76,743  169.2 MB  2000-01-01  2000-12-30
...
```

| 欄位 | 說明 |
|---|---|
| 檔案數、檔案容量 | 原始檔的數量和大小（只有 files 模式） |
| 文章數 | 解析出來的文章筆數 |
| 不重複、重複 | 依 `proquest_id`（只有 files 模式；資料庫裡本來就不會重複） |
| 空內文、有內文 | 依 `empty_full_text.placeholders` 判斷 |
| 內文容量 | 有內文文章的全文 UTF-8 大小 |
| 最早、最晚 | 出版日期範圍 |

表格下方會列出狀態提醒，例如檔名不標準的檔案數、出版日期解析不了的文章數；mongo 模式另外列出各 collection 的佔用空間。

- 文章依自己的出版日期篩選與分組。files 模式的檔案數/容量依檔名日期計算，所以檔名日期和內容日期不一致的檔案，兩邊的期間可能不同（例如內容其實是 2026 年的錯誤匯出檔）。
- files 模式要解析所有原始檔，全部日期約需 30 秒；指定年月時只解析檔名日期在範圍內的檔案。
- SQLite 沒有來源欄位，依 `sources.<來源>.title` 比對 `publication_title`，都不符合的歸到「其他」。
- mongo 模式在伺服器端彙總，需要 MongoDB 4.2 以上。

## 結束代碼

| 代碼 | 意思 |
|---|---|
| 0 | 成功 |
| 1 | 執行了但有問題：MongoDB 連不上、找不到 txt 或 SQLite 檔、檔案不在來源資料夾底下、organize 有檔案留在原地 |
| 2 | 參數或設定檔錯誤，什麼都沒做 |
