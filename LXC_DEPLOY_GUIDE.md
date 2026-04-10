# LXC 伺服器部署指南 (Ubuntu/Debian) 🚀

本文件將引導你在 LXC 容器中從零開始部署樂透機器人。

## 1. 系統環境準備

在你的 LXC 終端機執行：

```bash
# 更新系統套件
apt update && apt upgrade -y

# 安裝必要工具（Python, pip, venv, Git）
apt install -y python3 python3-pip python3-venv git
```

## 2. 取得程式碼

如果你已經上傳到 GitHub，請執行：

```bash
cd /root
git clone <你的 GitHub 倉庫網址> taiwan-lottery-bot
cd taiwan-lottery-bot
```

## 3. 設定虛擬環境

為了不影響系統 Python，我們使用虛擬環境：

```bash
# 建立虛擬環境
python3 -m venv venv

# 安裝套件
./venv/bin/pip install -r requirements.txt
```

## 4. 設定環境變數 (.env)

手動建立並編輯你的 `.env` 檔案：

```bash
nano .env
```

在檔案中貼入你的 Token：
```env
TELEGRAM_BOT_TOKEN=你的_TOKEN_放在這裡
```
*(按 Ctrl+O 儲存，Ctrl+X 離開)*

## 5. 設定系統服務 (systemd)

將專案中的 `lottery_bot.service` 複製到系統目錄，並啟動它：

```bash
# 1. 複製服務檔
cp lottery_bot.service /etc/systemd/system/

# 2. 重新整理服務清單
systemctl daemon-reload

# 3. 設定開機自動啟動
systemctl enable lottery_bot

# 4. 立即啟動機器人
systemctl start lottery_bot
```

## 6. 如何監控與管理

- **查看機器人狀態**：`systemctl status lottery_bot`
- **查看即時日誌**：`journalctl -u lottery_bot -f`
- **重啟機器人**：`systemctl restart lottery_bot`
- **停止機器人**：`systemctl stop lottery_bot`

---

## 💡 常見問題

1. **路徑不正確**：如果你不是將專案放在 `/root/taiwan-lottery-bot`，請先編輯 `lottery_bot.service` 檔案中的路徑，再執行 `systemctl daemon-reload`。
2. **資料庫權限**：確保 LXC 內的使用者對該目錄有寫入權限（若是用 root 則沒問題）。
