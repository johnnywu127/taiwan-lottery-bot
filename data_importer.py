import os
import sqlite3
import pandas as pd
import glob
from lottery_scraper import init_db, DB_NAME

# CSV 欄位位置（從第0欄起算）
# 所有彩券格式：遊戲名稱(0), 期別(1), 開獎日期(2), 銷售總額(3), 銷售注數(4), 總獎金(5), 獎號1(6)...
COL_DRAW_ID = 1
COL_DATE    = 2
COL_NUM1    = 6

def import_csv_to_db():
    # 確保資料表已建立
    init_db()
    
    # 清空舊資料，重新匯入以確保資料正確
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("DELETE FROM lotto649")
    cursor.execute("DELETE FROM super_lotto")
    cursor.execute("DELETE FROM daily_cash")
    conn.commit()
    
    history_dir = 'history'
    csv_files = glob.glob(os.path.join(history_dir, "*.csv"))
    
    stats = {'lotto649': 0, 'super_lotto': 0, 'daily_cash': 0}
    errors = []
    
    print(f"開始掃描 {history_dir} 資料夾中的 {len(csv_files)} 個 CSV 檔案...")
    
    for file_path in csv_files:
        filename = os.path.basename(file_path)
        
        # 跳過「加開獎項」（春節大紅包等）
        if "加開獎項" in filename or "大福彩" in filename:
            continue
            
        try:
            # 使用位置索引讀取，避免中文欄位名編碼問題
            df = None
            for encoding in ['utf-8-sig', 'big5', 'cp950', 'utf-8']:
                try:
                    df = pd.read_csv(file_path, encoding=encoding, header=0, index_col=False)
                    if not df.empty and df.shape[1] >= 7:
                        break
                except Exception:
                    continue
            
            if df is None or df.empty:
                errors.append(f"無法讀取: {filename}")
                continue
            
            # 將號碼欄轉為數值（強制解析，不合法的變成 NaN）
            for col_idx in range(COL_NUM1, min(COL_NUM1 + 7, df.shape[1])):
                df.iloc[:, col_idx] = pd.to_numeric(df.iloc[:, col_idx], errors='coerce')
            
            # 只根據第一個號碼欄篩選（跳過空白行/頁尾行）
            df = df[df.iloc[:, COL_NUM1].notna()]
            if df.empty:
                errors.append(f"無有效資料: {filename}")
                continue
            
            # 按照檔名判斷彩券類型並匯入
            if "大樂透" in filename:
                # 欄位: 期別(1), 日期(2), 獎號1-6(6-11), 特別號(12)
                if df.shape[1] < 13:
                    errors.append(f"欄位不足 (大樂透): {filename}")
                    continue
                for _, row in df.iterrows():
                    vals = row.iloc
                    cursor.execute(
                        'INSERT OR IGNORE INTO lotto649 (draw_id, date, num1, num2, num3, num4, num5, num6, special_num) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
                        (str(vals[COL_DRAW_ID]), str(vals[COL_DATE]),
                         int(vals[6]), int(vals[7]), int(vals[8]),
                         int(vals[9]), int(vals[10]), int(vals[11]), int(vals[12]))
                    )
                stats['lotto649'] += len(df)
                
            elif "威力彩" in filename:
                # 欄位: 期別(1), 日期(2), 獎號1-6(6-11), 第二區(12)
                if df.shape[1] < 13:
                    errors.append(f"欄位不足 (威力彩): {filename}")
                    continue
                for _, row in df.iterrows():
                    vals = row.iloc
                    cursor.execute(
                        'INSERT OR IGNORE INTO super_lotto (draw_id, date, num1, num2, num3, num4, num5, num6, second_zone) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
                        (str(vals[COL_DRAW_ID]), str(vals[COL_DATE]),
                         int(vals[6]), int(vals[7]), int(vals[8]),
                         int(vals[9]), int(vals[10]), int(vals[11]), int(vals[12]))
                    )
                stats['super_lotto'] += len(df)
                    
            elif "今彩539" in filename:
                # 欄位: 期別(1), 日期(2), 獎號1-5(6-10)
                if df.shape[1] < 11:
                    errors.append(f"欄位不足 (今彩539): {filename}")
                    continue
                for _, row in df.iterrows():
                    vals = row.iloc
                    cursor.execute(
                        'INSERT OR IGNORE INTO daily_cash (draw_id, date, num1, num2, num3, num4, num5) VALUES (?, ?, ?, ?, ?, ?, ?)',
                        (str(vals[COL_DRAW_ID]), str(vals[COL_DATE]),
                         int(vals[6]), int(vals[7]), int(vals[8]),
                         int(vals[9]), int(vals[10]))
                    )
                stats['daily_cash'] += len(df)
            
            conn.commit()
            
        except Exception as e:
            errors.append(f"{filename}: {e}")
            
    conn.close()
    
    print("\n匯入完成！")
    print(f"  大樂透 : {stats['lotto649']} 筆")
    print(f"  威力彩 : {stats['super_lotto']} 筆")
    print(f"  今彩539: {stats['daily_cash']} 筆")
    
    if errors:
        print(f"\n警告 ({len(errors)} 個檔案有問題):")
        for e in errors[:5]:
            print(f"  - {e}")

if __name__ == "__main__":
    import_csv_to_db()
