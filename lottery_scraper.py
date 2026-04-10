import sqlite3
import pandas as pd
import requests
import json
from bs4 import BeautifulSoup
from datetime import datetime

DB_NAME = 'lottery_history.db'

def init_db():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    # 建立大樂透歷史紀錄表
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS lotto649 (
            draw_id TEXT PRIMARY KEY,
            date TEXT,
            num1 INTEGER, num2 INTEGER, num3 INTEGER, 
            num4 INTEGER, num5 INTEGER, num6 INTEGER,
            special_num INTEGER
        )
    ''')
    # 建立威力彩歷史紀錄表
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS super_lotto (
            draw_id TEXT PRIMARY KEY,
            date TEXT,
            num1 INTEGER, num2 INTEGER, num3 INTEGER, 
            num4 INTEGER, num5 INTEGER, num6 INTEGER,
            second_zone INTEGER
        )
    ''')
    # 建立今彩539歷史紀錄表
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS daily_cash (
            draw_id TEXT PRIMARY KEY,
            date TEXT,
            num1 INTEGER, num2 INTEGER, num3 INTEGER, 
            num4 INTEGER, num5 INTEGER
        )
    ''')
    conn.commit()
    conn.close()

def get_history(table_name="lotto649"):
    conn = sqlite3.connect(DB_NAME)
    try:
        df = pd.read_sql_query(f"SELECT * FROM {table_name}", conn)
    except:
        df = pd.DataFrame()
    conn.close()
    return df

def get_history_set(table_name="lotto649"):
    """取得歷史紀錄的 Set，加速檢查重複號碼"""
    conn = sqlite3.connect(DB_NAME)
    history_set = set()
    try:
        if table_name == "lotto649":
            cursor = conn.execute("SELECT num1, num2, num3, num4, num5, num6 FROM lotto649")
            for row in cursor:
                history_set.add(tuple(sorted(row)))
        elif table_name == "super_lotto":
            cursor = conn.execute("SELECT num1, num2, num3, num4, num5, num6, second_zone FROM super_lotto")
            for row in cursor:
                # 威力彩第一區要排序，第二區獨立
                nums = sorted(row[:6])
                history_set.add((tuple(nums), row[6]))
        elif table_name == "daily_cash":
            cursor = conn.execute("SELECT num1, num2, num3, num4, num5 FROM daily_cash")
            for row in cursor:
                history_set.add(tuple(sorted(row)))
    except:
        pass
    conn.close()
    return history_set

def check_numbers(table_name, numbers, extra_num=None):
    """檢查特定號碼是否曾在歷史開獎中出現過，回傳期別資訊"""
    conn = sqlite3.connect(DB_NAME)
    result = None
    try:
        s = sorted(numbers)
        
        if table_name == "lotto649":
            query = "SELECT draw_id, date FROM lotto649 WHERE num1=? AND num2=? AND num3=? AND num4=? AND num5=? AND num6=?"
            cursor = conn.execute(query, tuple(s))
            result = cursor.fetchone()
        elif table_name == "super_lotto":
            query = "SELECT draw_id, date FROM super_lotto WHERE num1=? AND num2=? AND num3=? AND num4=? AND num5=? AND num6=? AND second_zone=?"
            cursor = conn.execute(query, tuple(s + [extra_num]))
            result = cursor.fetchone()
        elif table_name == "daily_cash":
            query = "SELECT draw_id, date FROM daily_cash WHERE num1=? AND num2=? AND num3=? AND num4=? AND num5=?"
            cursor = conn.execute(query, tuple(s))
            result = cursor.fetchone()
    except Exception as e:
        print(f"查詢錯誤: {e}")
    conn.close()
    return result

def get_last_draw(table_name="lotto649"):
    """取得最新一期的開獎號碼（用於慣性過濾器）"""
    conn = sqlite3.connect(DB_NAME)
    result = None
    try:
        if table_name == "lotto649":
            cursor = conn.execute(
                "SELECT num1, num2, num3, num4, num5, num6 FROM lotto649 ORDER BY draw_id DESC LIMIT 1"
            )
        elif table_name == "super_lotto":
            cursor = conn.execute(
                "SELECT num1, num2, num3, num4, num5, num6 FROM super_lotto ORDER BY draw_id DESC LIMIT 1"
            )
        elif table_name == "daily_cash":
            cursor = conn.execute(
                "SELECT num1, num2, num3, num4, num5 FROM daily_cash ORDER BY draw_id DESC LIMIT 1"
            )
        row = cursor.fetchone()
        if row:
            result = list(row)
    except Exception as e:
        print(f"取得最近一期失敗: {e}")
    conn.close()
    return result

def get_hot_numbers(table_name="lotto649", last_n=30):
    """取得近 N 期出現過的號碼 Set（熱門號，用於冷號過濾器）"""
    conn = sqlite3.connect(DB_NAME)
    hot_set = set()
    try:
        if table_name == "lotto649":
            cursor = conn.execute(
                f"SELECT num1, num2, num3, num4, num5, num6 FROM lotto649 ORDER BY draw_id DESC LIMIT {last_n}"
            )
        elif table_name == "super_lotto":
            cursor = conn.execute(
                f"SELECT num1, num2, num3, num4, num5, num6 FROM super_lotto ORDER BY draw_id DESC LIMIT {last_n}"
            )
        elif table_name == "daily_cash":
            cursor = conn.execute(
                f"SELECT num1, num2, num3, num4, num5 FROM daily_cash ORDER BY draw_id DESC LIMIT {last_n}"
            )
        for row in cursor:
            hot_set.update(row)
    except Exception as e:
        print(f"取得熱門號失敗: {e}")
    conn.close()
    return hot_set


def update_latest_draws():
    """使用 TaiwanLotteryCrawler 爬取最新開獎紀錄並更新至資料庫"""
    try:
        from TaiwanLottery import TaiwanLotteryCrawler
        crawler = TaiwanLotteryCrawler()
    except ImportError:
        print("未安裝 taiwanlottery 套件，無法進行線上更新。請執行 pip install taiwanlottery")
        return 0
        
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    updated_count = 0
    
    try:
        # 大樂透
        for r in crawler.lotto649():
            draw_id = str(r['期別'])
            date_str = r['開獎日期'].split('T')[0]
            nums = r['獎號']
            spec = r['特別號']
            
            cursor.execute("SELECT 1 FROM lotto649 WHERE draw_id=?", (draw_id,))
            if not cursor.fetchone():
                cursor.execute('''
                    INSERT INTO lotto649 (draw_id, date, num1, num2, num3, num4, num5, num6, special_num)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (draw_id, date_str, nums[0], nums[1], nums[2], nums[3], nums[4], nums[5], spec))
                updated_count += 1

        # 威力彩
        for r in crawler.super_lotto():
            draw_id = str(r['期別'])
            date_str = r['開獎日期'].split('T')[0]
            zone1 = r['第一區']
            zone2 = r['第二區']
            
            cursor.execute("SELECT 1 FROM super_lotto WHERE draw_id=?", (draw_id,))
            if not cursor.fetchone():
                cursor.execute('''
                    INSERT INTO super_lotto (draw_id, date, num1, num2, num3, num4, num5, num6, second_zone)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (draw_id, date_str, zone1[0], zone1[1], zone1[2], zone1[3], zone1[4], zone1[5], zone2))
                updated_count += 1
                
        # 今彩 539
        for r in crawler.daily_cash():
            draw_id = str(r['期別'])
            date_str = r['開獎日期'].split('T')[0]
            nums = r['獎號']
            
            cursor.execute("SELECT 1 FROM daily_cash WHERE draw_id=?", (draw_id,))
            if not cursor.fetchone():
                cursor.execute('''
                    INSERT INTO daily_cash (draw_id, date, num1, num2, num3, num4, num5)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                ''', (draw_id, date_str, nums[0], nums[1], nums[2], nums[3], nums[4]))
                updated_count += 1

        conn.commit()
    except Exception as e:
        print(f"更新過程中發生錯誤: {e}")
        
    conn.close()
    return updated_count

def add_mock_data():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    # 插入一筆假資料以供測試
    try:
        cursor.execute('''
            INSERT INTO lotto649 (draw_id, date, num1, num2, num3, num4, num5, num6, special_num)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', ('113000001', '2024-01-01', 1, 2, 3, 4, 5, 6, 7))
        
        # 威力彩假資料
        cursor.execute('''
            INSERT INTO super_lotto (draw_id, date, num1, num2, num3, num4, num5, num6, second_zone)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', ('113000001', '2024-01-01', 1, 2, 3, 4, 5, 6, 8))
        
        # 今彩539假資料
        cursor.execute('''
            INSERT INTO daily_cash (draw_id, date, num1, num2, num3, num4, num5)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', ('113000001', '2024-01-01', 1, 2, 3, 4, 5))
        conn.commit()
    except sqlite3.IntegrityError:
        pass
    conn.close()

if __name__ == '__main__':
    init_db()
    add_mock_data()
    print("資料庫初始化完成。")
