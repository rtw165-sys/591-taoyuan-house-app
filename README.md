# 591 桃園買賣屋智慧查詢與行情分析系統

基於 Python Tkinter、SQLite 與 Matplotlib 開發的桃園售屋查詢、估價與數據視覺化單機版桌面應用程式，並附帶 591 桃園售屋爬蟲腳本。

## 主要功能

- **買房智慧查詢**：支援關鍵字、行政區、房型、房數、資料來源、總價、單價、坪數、屋齡與收藏篩選，含欄位排序、分頁、物件縮圖預覽、房貸試算器與 CSV 匯出（UTF-8 BOM）。
- **賣房估價與刊登**：依同區對標物件進行分層估價（P25 / 中位數 / P75 單價與總價區間）並繪製單價分布圖；支援自建賣房物件的新增、編輯、刪除與即時同步。
- **數據視覺化儀表板**：內建 5 種分析模式（綜合儀表板 2×2、行政區行情比較、總價與單價分布、房型與屋齡分析、坪數與總價關係），支援排除 1%–99% 離群值。
- **我的收藏與物件比較**：管理收藏清單，最多同時並排比較 5 筆物件規格（含主建佔比）。

## 畫面預覽

### 買房智慧查詢
![買房智慧查詢](docs/screenshots/01-search.png)

### 賣房估價與刊登
![賣房估價與刊登](docs/screenshots/02-valuation.png)

### 數據視覺化儀表板
![數據視覺化儀表板](docs/screenshots/03-dashboard.png)

### 我的收藏與物件比較
![我的收藏與物件比較](docs/screenshots/04-compare.png)

## 專案結構

- `app.py`：Tkinter 桌面主程式（`HouseApp`）
- `db_service.py`：SQLite 資料清洗、去重、索引建立、查詢、估價與統計服務（`HouseDatabaseService`）
- `charts.py`：Matplotlib 圖表建構模組
- `get_house.py`：591 桃園售屋單執行緒爬蟲
- `get_house_thread.py`：591 桃園售屋多執行緒爬蟲（`ThreadPoolExecutor`）

## 環境安裝

建議使用 Python 3.10 以上版本（需包含內建 `tkinter` 與 `sqlite3`）：

```bash
pip install -r requirements.txt
```

## 啟動方式

```bash
python app.py
```

首次啟動時，程式會自動讀取同目錄的 `houses.db` 中的原始 `taoyuan` 資料表，並建立與同步 `houses_clean`、`favorites`、`user_listings` 等資料表與索引。

## 注意事項

- `houses.db` 與匯出的 `.csv` 已透過 `.gitignore` 排除，不會提交至 Git 倉庫；請自行備份資料庫檔案。
- `get_house.py` 與 `get_house_thread.py` 會匯入 `tools.get_chrome`，執行爬蟲前需自行補上 `tools.py`。
