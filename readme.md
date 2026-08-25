環境名稱:NSTC-115-1

## 相依資料

- `config/sites.js`：bpc-fetch（`src/crawl`）需要的站台繞過策略設定檔，來自 BPC（Bypass Paywalls Clean）瀏覽器擴充功能。`config/sites_cache.json` 是由它衍生的解析快取，不進版控，缺了會自動重新產生。
