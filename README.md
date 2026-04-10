# 台灣樂透機器人 (Taiwan Lottery Telegram Bot) 🎰

一個功能強大的 Telegram 機器人，提供隨機推薦、歷史比對以及自動更新最新獎號的功能。

## 🌟 主要功能

- **隨機推薦**：基於歷史數據，產生**從未開出過**的號碼組合。
- **多層次排除法**：推薦算法包含奇偶比、大小比、連號、總和區間、AC值等多種過濾條件。
- **🔍 自選比對**：使用者可以輸入自己的號碼，即時檢查該組合在歷史紀錄中是否曾經開出過（含開獎日期與期別）。
- **🔄 自動更新**：內建爬蟲腳本與自動任務，定時與台灣彩券官網同步最新獎號。
- **資料完整**：整合了自民國 96 年起的大量歷史資料。

## 🛠️ 安裝與安裝

### 1. 取得 Telegram Bot Token
1. 在 Telegram 搜尋 [@BotFather](https://t.me/botfather)。
2. 使用 `/newbot` 指令建立新的機器人。
3. 取得 API Token。

### 2. 環境設定
1. 複製專案到本地：
   ```bash
   git clone <你的-github-倉庫網址>
   cd 台灣樂透程式
   ```
2. 安裝必要套件：
   ```bash
   pip install -r requirements.txt
   ```
3. 建立 `.env` 檔案並填入 Token：
   ```env
   TELEGRAM_BOT_TOKEN=你的-TOKEN-放在這裡
   ```

### 3. 初始化數據 (選用)
如果你有 CSV 歷史資料，可以放入 `history/` 資料夾並執行：
```bash
python data_importer.py
```

### 4. 啟動機器人
```bash
python bot.py
```

## 📝 使用說明

- `/start` - 啟動機器人並顯示導覽選單。
- `/sync` - 手動同步最新的開獎紀錄。
- 點擊選單按鈕，依照提示進行推薦或自選比對。

## 📂 專案結構

- `bot.py` - 機器人主程式與對話邏輯。
- `number_generator.py` - 多層次排除法號碼產生邏輯。
- `lottery_scraper.py` - 資料庫操作與網頁爬蟲。
- `lottery_filters.py` - 模組化過濾條件。
- `data_importer.py` - 歷史 CSV 資料匯入工具。

## ⚠️ 免責聲明

本專案僅供程式開發研究與機率參考，不保證中獎。博弈請適度，切勿過度沉迷。
資料來源參考至台灣彩券官網。
