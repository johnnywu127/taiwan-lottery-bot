"""SQLite persistence and verified, transactional online synchronization.

Existing lottery tables are retained. New tables are additive only.
"""
from contextlib import closing
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import logging
import os
from pathlib import Path
import sqlite3
import tempfile
import time

from lottery_rules import Draw, GAMES, game_spec, validate_ticket

DB_NAME = os.getenv("LOTTERY_DB_PATH", "lottery_history.db")
log = logging.getLogger(__name__)


class DataUnavailable(RuntimeError):
    pass


class DataConflict(RuntimeError):
    pass


class SyncError(RuntimeError):
    pass


def db_file(db_path=None):
    return Path(db_path if db_path is not None else DB_NAME)


def connect(db_path=None, *, readonly=False):
    path = db_file(db_path)
    if readonly:
        return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
    return sqlite3.connect(path, timeout=10)


def columns(game):
    spec = game_spec(game)
    return ["draw_id", "date", *[f"num{i}" for i in range(1, spec.count + 1)],
            *([spec.extra_column] if spec.extra_column else [])]


def init_db(db_path=None):
    """Create missing tables only; do not delete or rewrite existing data."""
    with closing(connect(db_path)) as conn, conn:
        for game in GAMES:
            cols = columns(game)
            defs = ["draw_id TEXT PRIMARY KEY", "date TEXT"]
            defs.extend(f"{col} INTEGER" for col in cols[2:])
            conn.execute(f"CREATE TABLE IF NOT EXISTS {game} ({', '.join(defs)})")
        conn.execute("""CREATE TABLE IF NOT EXISTS sync_meta (
            key TEXT PRIMARY KEY, value TEXT NOT NULL
        )""")


def _read_draws(conn, game):
    spec = game_spec(game)
    query = f"SELECT {', '.join(columns(game))} FROM {game}"
    rows = []
    seen = {}
    for row in conn.execute(query):
        draw = Draw.create(game, row[0], row[1], row[2:2+spec.count],
                           row[-1] if spec.extra_column else None)
        if draw.draw_id in seen:
            if seen[draw.draw_id] != draw:
                raise DataConflict(f"{game} 期別 {draw.draw_id} 有衝突。")
            # Legacy leading-zero aliases may represent the same draw.
            continue
        seen[draw.draw_id] = draw
        rows.append(draw)
    return sorted(rows, key=lambda r: r.sort_key)


def load_draws(game, db_path=None, *, require_data=True):
    game_spec(game)
    try:
        with closing(connect(db_path, readonly=True)) as conn:
            rows = _read_draws(conn, game)
    except (sqlite3.Error, ValueError, DataConflict) as exc:
        raise DataUnavailable(f"{game_spec(game).label}資料庫無法讀取或存在無效資料。") from exc
    if require_data and not rows:
        raise DataUnavailable(f"{game_spec(game).label}尚無歷史資料，請先匯入或同步。")
    return rows


def get_history(table_name="lotto649"):
    """Legacy DataFrame interface; unlike v1, database errors are not hidden."""
    import pandas as pd
    draws = load_draws(table_name, require_data=False)
    spec = game_spec(table_name)
    rows = [(r.draw_id, r.date, *r.numbers, *([r.extra] if spec.extra_column else []))
            for r in draws]
    return pd.DataFrame(rows, columns=columns(table_name))


def get_history_set(table_name="lotto649"):
    return {r.combination for r in load_draws(table_name)}


def find_matches(table_name, numbers, extra_num=None, db_path=None):
    main, extra = validate_ticket(table_name, numbers, extra_num)
    key = (main, extra) if table_name == "super_lotto" else main
    return [(r.draw_id, r.date) for r in reversed(load_draws(table_name, db_path))
            if r.combination == key]


def check_numbers(table_name, numbers, extra_num=None):
    """Compatibility interface: return the most recent full match or None."""
    matches = find_matches(table_name, numbers, extra_num)
    return matches[0] if matches else None


def get_last_draw(table_name="lotto649"):
    rows = load_draws(table_name, require_data=False)
    return list(rows[-1].numbers) if rows else None


def get_hot_numbers(table_name="lotto649", last_n=30):
    """Compatibility: union of numbers seen in the last N draws, not frequency."""
    if type(last_n) is not int or last_n <= 0:
        raise ValueError("last_n must be a positive integer")
    return {n for row in load_draws(table_name, require_data=False)[-last_n:] for n in row.numbers}


def _utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _meta(conn, info):
    conn.executemany("INSERT INTO sync_meta(key,value) VALUES (?,?) "
                     "ON CONFLICT(key) DO UPDATE SET value=excluded.value", info.items())


def insert_draws(draws, db_path=None, *, mark_sync=False):
    """Validate all rows and insert only genuinely new periods in one transaction.

    Existing rows are never overwritten. Conflicts abort the entire write.
    """
    prepared = [Draw.create(r.game, r.draw_id, r.date, r.numbers, r.extra) for r in draws]
    init_db(db_path)
    counts = dict.fromkeys(GAMES, 0)
    with closing(connect(db_path)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = {g: {r.draw_id: r for r in _read_draws(conn, g)} for g in GAMES}
        for row in prepared:
            previous = existing[row.game].get(row.draw_id)
            if previous is not None:
                if previous != row:
                    raise DataConflict(f"{game_spec(row.game).label}期別 {row.draw_id} 資料衝突，未覆寫。")
                continue
            cols = columns(row.game)
            values = (row.draw_id, row.date, *row.numbers)
            if game_spec(row.game).extra_column:
                values += (row.extra,)
            conn.execute(f"INSERT INTO {row.game} ({', '.join(cols)}) VALUES ({','.join('?' for _ in cols)})",
                         values)
            existing[row.game][row.draw_id] = row
            counts[row.game] += 1
        if mark_sync:
            now = _utc_now()
            _meta(conn, {"last_attempt": now, "last_success": now,
                         "last_status": "success", "last_inserted": str(sum(counts.values()))})
    return counts  # only after commit


def backup_database(db_path=None, backup_dir=None):
    """SQLite online backup preserves committed data, including WAL contents."""
    path = db_file(db_path)
    if not path.is_file():
        return None
    directory = Path(backup_dir) if backup_dir else path.parent / "backups"
    directory.mkdir(parents=True, exist_ok=True)
    fd, filename = tempfile.mkstemp(prefix=path.stem + "-", suffix=".db", dir=directory)
    os.close(fd)
    try:
        with closing(connect(db_path, readonly=True)) as source, closing(sqlite3.connect(filename)) as target:
            source.backup(target)
            if target.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise DataUnavailable("備份完整性檢查失敗。")
        return Path(filename)
    except BaseException:
        Path(filename).unlink(missing_ok=True)
        raise


def sync_months(since=None, now=None):
    """Resolve the month at execution time in Taiwan, not module import time."""
    local = now or datetime.now(ZoneInfo("Asia/Taipei"))
    end = local.year * 12 + local.month - 1
    if since is None:
        start = end - 1
    else:
        start_date = datetime.strptime(since, "%Y-%m")
        start = start_date.year * 12 + start_date.month - 1
        if start > end or end - start >= 24:
            raise ValueError("請輸入目前月份至多 24 個月內的起始月份。")
    return [(f"{i // 12:04d}", f"{i % 12 + 1:02d}") for i in range(start, end + 1)]


def _new_crawler():
    # TaiwanLottery 1.5.3 uses requests.get without a timeout; bound each call.
    import requests
    from TaiwanLottery import TaiwanLotteryCrawler

    class TimeoutCrawler(TaiwanLotteryCrawler):
        def get_lottery_result(self, url):
            response = requests.get(url, timeout=(5, 15))
            response.raise_for_status()
            return response.json()

    return TimeoutCrawler()


def _fetch_draws(crawler, months):
    result = []
    for game in GAMES:
        game_rows = []
        for year, month in months:
            records = list(getattr(crawler, game)([year, month]))
            for r in records:
                if game == "super_lotto":
                    nums, extra = r["第一區"], r["第二區"]
                elif game == "lotto649":
                    nums, extra = r["獎號"], r["特別號"]
                else:
                    nums, extra = r["獎號"], None
                row = Draw.create(game, r["期別"], r["開獎日期"], nums, extra)
                if row.date[:7] != f"{year}-{month}":
                    raise SyncError("來源回傳的月份與請求不一致。")
                game_rows.append(row)
        if not game_rows:
            raise SyncError(f"{game_spec(game).label}指定月份無資料。")
        result.extend(game_rows)
    return result


def _record_failure(db_path):
    try:
        init_db(db_path)
        with closing(connect(db_path)) as conn, conn:
            _meta(conn, {"last_attempt": _utc_now(), "last_status": "error"})
    except Exception as exc:
        log.warning("無法記錄同步失敗狀態：%s", type(exc).__name__)


def update_latest_draws(crawler=None, *, db_path=None, attempts=3, sleep=time.sleep, since=None, now=None):
    """Fetch/validate all three games first; publish atomically or raise.

    Retry transient retrieval errors with bounded backoff. Never report a
    count for rolled-back data. The crawler's own available period is used.
    """
    if type(attempts) is not int or attempts < 1:
        raise ValueError("attempts must be a positive integer")
    try:
        months = sync_months(since, now)
        if crawler is None:
            crawler = _new_crawler()
        for attempt in range(attempts):
            try:
                rows = _fetch_draws(crawler, months)
                break
            except Exception:
                if attempt + 1 == attempts:
                    raise
                sleep(2 ** attempt)
        return sum(insert_draws(rows, db_path, mark_sync=True).values())
    except Exception as exc:
        _record_failure(db_path)
        raise SyncError("同步未完成，既有開獎資料未被覆寫；請稍後重試。") from exc


def database_status(db_path=None):
    """Return observed coverage, not a claim that records are current."""
    try:
        with closing(connect(db_path, readonly=True)) as conn:
            games = {}
            for game in GAMES:
                rows = _read_draws(conn, game)
                games[game] = {"count": len(rows),
                               "latest": rows[-1].date if rows else None,
                               "period": rows[-1].draw_id if rows else None}
            table = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sync_meta'").fetchone()
            meta = dict(conn.execute("SELECT key,value FROM sync_meta")) if table else {}
        return {"games": games, "sync": meta}
    except (sqlite3.Error, ValueError, DataConflict) as exc:
        raise DataUnavailable("資料庫無法讀取或存在無效資料。") from exc


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="資料庫管理；不新增測試假資料。")
    parser.add_argument("command", choices=["status", "backup", "sync"])
    parser.add_argument("--db")
    parser.add_argument("--since", help="sync 起始月份 YYYY-MM，最多24個月")
    args = parser.parse_args()
    if args.command == "status":
        print(database_status(args.db))
    elif args.command == "backup":
        print(backup_database(args.db) or "找不到既有資料庫，不會建立空備份。")
    else:
        print("新增筆數：", update_latest_draws(db_path=args.db, since=args.since))
