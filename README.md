# 台灣樂透統計助手 V2.0.0

Telegram 介面、SQLite 開獎紀錄與歷史統計研究工具，支援大樂透、威力彩及今彩539。篩選結果是研究樣本，不是開獎預測；公平且獨立的開獎中，同一彩券的每種合法完整組合機率相同。

## V2.0 變更

- 期別依日期及數值排序；舊的民國 99 年期別不會排在民國 115 年之前。
- 匯入 CSV 前做 SQLite 一致性備份，僅新增缺少的期別；遇到同一期內容衝突，整批回滾，不覆寫、不清空既有資料。
- 比對不限資料庫內的號碼順序；完整組合比對可顯示重複紀錄。資料庫缺失、空白、資料錯誤時不再顯示「未出現過」。
- 同步時驗證全部結果，交易成功才回報新增數量。以台灣時間在執行時決定月份，預設查詢當月及上月；網路請求有連線／讀取逾時和有限次數重試。
- 每 12 小時自動同步；若停機超過兩個月，使用明確起始月份補查。來源可用範圍及缺期仍需核對，不保證自動補齊所有歷史紀錄。
- 所有查詢、產生樣本及回測使用背景執行緒；每位使用者最多一個手動工作、全域最多兩個，另有單一同步鎖。
- 白名單有錯誤時停止啟動；留空仍維持舊版的公開使用行為。
- 新增歷史回測、描述統計、資料庫狀態、單元測試及 GitHub Actions。

## 安裝（新部署）

建議 Python 3.11 以上，已以 Python 3.12 及 requirements.txt 中的直接依賴測試。

```bash
git clone https://github.com/johnnywu127/taiwan-lottery-bot.git
cd taiwan-lottery-bot
python3 -m venv venv
./venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
```

在本機編輯 .env：

```dotenv
TELEGRAM_BOT_TOKEN=由 BotFather 取得的 Token
ALLOWED_USER_IDS=123456789
# LOTTERY_DB_PATH=lottery_history.db
```

沿用既有 Bot Token；不要貼到聊天或提交 GitHub。ALLOWED_USER_IDS 是個人 Telegram ID，使用 /myid 可查看。空值等於公開使用；部署建議設定白名單。LOTTERY_DB_PATH 預設沿用原工作目錄的 lottery_history.db，使用其他位置須明確設定。

新部署可選擇匯入 GitHub 附帶的歷史 CSV：

```bash
./venv/bin/python data_importer.py
./venv/bin/python bot.py
```

**既有 PVE 使用者請先閱讀 [LXC_DEPLOY_GUIDE.md](LXC_DEPLOY_GUIDE.md)，不要直接在現有服務中重跑安裝指令或以相同 Token 啟動第二個 bot。**

## Telegram 功能

| 指令 | 功能 |
| --- | --- |
| /start、/help | 功能選單 |
| /myid | 取得個人 ID（不受白名單限制） |
| /sync | 同步當月與上月開獎紀錄 |
| /status | 各彩券筆數、最新已收錄日期、最後同步狀態 |
| /stats | 歷史資料範圍與重複完整組合統計 |
| /backtest | 選擇彩券執行固定參數回測 |
| /backtest daily_cash | 今彩539回測（也支援 lotto649、super_lotto） |
| /cancel | 取消輸入對話 |

資料庫失敗時會報錯，不會把錯誤當成「查無紀錄」。大樂透比對六個主號、威力彩比對六個第一區與一個第二區、今彩539比對五個主號，不是完整的各獎項兌獎工具。

## 資料管理

以下指令需在正確工作目錄、同一個虛擬環境執行：

```bash
./venv/bin/python lottery_scraper.py status
./venv/bin/python lottery_scraper.py backup
./venv/bin/python data_importer.py
# 若缺少較早月份，確認起始年月後，最多補查24個月：
./venv/bin/python lottery_scraper.py sync --since YYYY-MM
```

備份存放於資料庫所在目錄的 backups/，也可替匯入指定 --backup-dir。同步與匯入不會清空資料。衝突或歷史資料不合法時應先備份並與正式來源核對；不自動改寫舊資料。直接執行 scraper 不再插入假開獎資料。覆蓋取得的資料範圍不等同完整的官方開獎紀錄。

## 歷史統計與回測

可用 `./venv/bin/python lottery_statistics.py --game daily_cash` 查看完整描述統計（包含各主號歷史出現次數及近30期覆蓋率），不是預測。

```bash
./venv/bin/python backtester.py --game daily_cash --draws 300 --samples 5 --seed 42
./venv/bin/python backtester.py --game super_lotto --draws 300 --samples 5 --seed 42 --json
```

- 每期先使用先前資料產生等量的隨機及既有過濾樣本，之後才比對該期結果。
- 固定亂數種子，可重現；若過濾無法產生樣本，兩種模式都跳過該配對並標示數量。
- 統計主號命中分布、完整組合命中、威力彩第二區命中、平均主號命中數，與公平模型理論值相比。平均差的95%區間為依每期配對差的常態近似，並非嚴格保證，樣本間及時間相依可能影響解讀。
- 不使用未來資料、不搜尋最佳過濾參數、不提供投注建議；歷史結果不能保證未來。

## 測試

```bash
./venv/bin/python -m unittest discover -s tests -v
./venv/bin/python lottery_filters.py
```

測試使用暫存資料庫與模擬爬蟲／Telegram，不需要 Bot Token、官方 API 或現有 PVE。真正部署前須另外驗證連線及現有資料庫完整性。

## 結構

- bot.py：Telegram 入口、權限、背景工作
- lottery_rules.py：遊戲及資料驗證
- lottery_scraper.py：交易、安全備份、查詢與同步
- data_importer.py：歷史 CSV 增量匯入
- number_generator.py、lottery_filters.py：研究樣本與既有篩選規則
- backtester.py、lottery_statistics.py：歷史回測和描述統計
- lottery_bot.service、LXC_DEPLOY_GUIDE.md：既有部署模板與安全更新流程
