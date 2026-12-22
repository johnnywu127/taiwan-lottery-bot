"""Incremental CSV import: all rows validated before changing the database."""
import argparse
import csv
import io
from pathlib import Path

from lottery_rules import Draw, GAMES, game_spec
from lottery_scraper import backup_database, insert_draws


def read_csv(path, game):
    spec = game_spec(game)
    data = path.read_bytes()
    text = None
    for encoding in ("utf-8-sig", "cp950", "big5"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise ValueError(f"{path.name}: 無法辨識編碼。")
    reader = csv.reader(io.StringIO(text))
    header = next(reader, [])
    needed = 6 + spec.count + int(spec.extra_column is not None)
    expected = [f"獎號{i}" for i in range(1, spec.count + 1)]
    if spec.extra_column:
        expected.append("特別號" if game == "lotto649" else "第二區")
    if len(header) < needed or header[1:3] != ["期別", "開獎日期"] or header[6:needed] != expected:
        raise ValueError(f"{path.name}: 欄位不正確。")
    rows = []
    for lineno, row in enumerate(reader, 2):
        if not any(cell.strip() for cell in row):
            continue
        try:
            if len(row) < needed:
                raise ValueError("欄位不足。")
            if row[0].strip() != spec.label:
                raise ValueError("遊戲類型不符。")
            rows.append(Draw.create(game, row[1], row[2], row[6:6+spec.count],
                                    row[6+spec.count] if spec.extra_column else None))
        except ValueError as exc:
            raise ValueError(f"{path.name} 第 {lineno} 行：{exc}") from exc
    if not rows:
        raise ValueError(f"{path.name}: 無有效紀錄。")
    return rows


def read_history(history_dir="history"):
    rows = []
    for path in sorted(Path(history_dir).glob("*.csv")):
        if "加開獎項" in path.name or "大福彩" in path.name:
            continue
        game = next((key for key, spec in GAMES.items() if path.name.startswith(spec.label)), None)
        if game:
            rows.extend(read_csv(path, game))
    if not rows:
        raise ValueError("找不到可匯入的主要彩券 CSV 資料。")
    return rows


def import_csv_to_db(history_dir="history", *, db_path=None, backup_dir=None):
    rows = read_history(history_dir)
    backup = backup_database(db_path, backup_dir)
    if backup:
        print(f"資料庫已備份：{backup}")
    counts = insert_draws(rows, db_path)
    print("匯入完成，新增筆數（既有紀錄未刪除）：", counts)
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history-dir", default="history")
    parser.add_argument("--db")
    parser.add_argument("--backup-dir")
    args = parser.parse_args()
    import_csv_to_db(args.history_dir, db_path=args.db, backup_dir=args.backup_dir)
