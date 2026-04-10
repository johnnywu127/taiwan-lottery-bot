import sqlite3

def check_db():
    try:
        conn = sqlite3.connect('lottery_history.db')
        cursor = conn.cursor()
        tables = ['lotto649', 'super_lotto', 'daily_cash']
        print("Checking database record counts:")
        for table in tables:
            cursor.execute(f"SELECT count(*) FROM {table}")
            count = cursor.fetchone()[0]
            print(f"- {table}: {count} records")
        conn.close()
    except Exception as e:
        print(f"Error checking database: {e}")

if __name__ == "__main__":
    check_db()
