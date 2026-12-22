# PVE / LXC 部署與 V2.0 安全更新

本指南以 Ubuntu/Debian LXC + systemd 為例。既有服務名稱通常為 lottery_bot，但請先查清實際設定。GitHub 的 service 檔只是模板（預設 /opt/myapp），不應直接覆蓋已運作的設定。

## 現有服務：先查詢，不變更

在真正執行機器人的 LXC shell，而非 PVE 主機 shell：

```bash
systemctl status lottery_bot
systemctl show lottery_bot -p WorkingDirectory -p ExecStart -p User
```

依輸出進入實際專案目錄，再查詢：

```bash
git status --short
git branch --show-current
git log -1 --oneline
./venv/bin/python --version
```

V2.0 建議 Python 3.11 以上；如果仍是舊版 Python，先另行準備相容的虛擬環境。確認實際 .env、資料庫位置以及服務使用的 Python 後才更新。不需要更換 Bot Token、重建 Telegram 機器人，亦不要同時使用同一 Token 啟動兩個 polling 行程。

## 先在獨立目錄測試

PR 合併前，不更新原有執行中的工作目錄。可在另一個暫存 clone 中 checkout V2.0 PR 分支，建立獨立 venv、執行測試（不要複製 Token 或啟動 bot）：

```bash
python3 -m venv venv
./venv/bin/python -m pip install -r requirements.txt
./venv/bin/python -m unittest discover -s tests -v
./venv/bin/python data_importer.py --db test-history.db
./venv/bin/python backtester.py --db test-history.db --game daily_cash
```

暫存資料庫與現有正式資料庫必須是不同檔案。

## 已審核、PR 合併後的手動更新

以下為預設 venv、lottery_history.db 和 lottery_bot 的範例。若 systemctl show 或 LOTTERY_DB_PATH 顯示其他位置，需按實際情況替換；不確定時不要執行更新。

1. 確認 Git 工作樹乾淨、部署分支為 main、服務及資料庫路徑正確。安排短暫停機窗口。記下原 commit 和 Python 環境／套件清單，確認有 LXC 快照或可用的備份。
2. 停止服務後，將 .env、資料庫及原依賴清單備份到 Git 目錄以外（勿公開）。以下使用 SQLite backup API，包含 WAL 已提交內容：

```bash
systemctl stop lottery_bot
umask 077
BACKUP_DIR="$(mktemp -d "$HOME/lottery-backup.XXXXXX")"
export BACKUP_DIR
cp -p .env "$BACKUP_DIR/.env"
git rev-parse HEAD > "$BACKUP_DIR/commit.txt"
./venv/bin/python -m pip freeze > "$BACKUP_DIR/requirements-old.txt"
./venv/bin/python - <<'PYCODE'
import os, sqlite3
from pathlib import Path
source = Path("lottery_history.db")
if not source.is_file():
    raise SystemExit("找不到既有 DB，先確認實際 LOTTERY_DB_PATH")
dest = Path(os.environ["BACKUP_DIR"]) / "lottery_history.db"
with sqlite3.connect(source.resolve().as_uri()+"?mode=ro", uri=True) as src:
    with sqlite3.connect(dest) as dst:
        src.backup(dst)
        assert dst.execute("PRAGMA quick_check").fetchone()[0] == "ok"
print("SQLite 備份已驗證")
PYCODE
```

任何一步失敗都不要繼續，先確認舊版服務可以恢復。請保留備份路徑。

3. 合併後拉取 main 並安裝依賴、執行測試：

```bash
git pull --ff-only origin main
./venv/bin/python -m pip install -r requirements.txt
./venv/bin/python -m unittest discover -s tests -v
./venv/bin/python lottery_scraper.py status
```

不必重新匯入資料；有補入歷史 CSV 的需求時才執行新版 data_importer.py（不刪除資料、先備份）。不要執行舊版 data_importer.py 或刪除正式 SQLite 檔。

4. 測試成功後使用原本的 systemd 服務啟動：

```bash
systemctl start lottery_bot
systemctl status lottery_bot
journalctl -u lottery_bot -n 50 --no-pager
```

Telegram 輸入 /start 確認 V2.0.0，再用 /status 核對原有開獎資料筆數及日期；/sync 執行後確認最後同步成功狀態。請勿公開日誌中可能存在的秘密值。

## 回復

若部署後異常，先停止服務。保留新版資料庫及設定另作備份，避免丟掉升級後新同步的資料。再按先前 LXC 快照，或在獨立工作目錄 checkout 備份中的 commit 並重建原套件環境；確認 .env、SQLite 路徑與 systemd 設定相符，才啟動舊版。若必須還原 DB，先停止所有寫入行程並保存當前 DB，再用一致性備份恢復。不應盲目 git reset --hard 或回復舊 DB 而遺失新資料。

## 全新 LXC 部署

使用專用非 root 使用者、Python 3.11+、git 和 venv，依 README 完成 clone、依賴與 .env 設定。將 lottery_bot.service 的 User、WorkingDirectory、ExecStart 改為實際路徑後，才複製到 /etc/systemd/system/ 並執行 daemon-reload、enable/start。既有主機無須重新安裝 systemd 服務。
