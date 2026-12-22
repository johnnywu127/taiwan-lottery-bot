import csv
from datetime import datetime
from pathlib import Path
import sqlite3
import tempfile
import unittest

from data_importer import import_csv_to_db
from lottery_rules import Draw, parse_ticket
from lottery_scraper import (DataConflict, DataUnavailable, SyncError, backup_database, database_status,
                             find_matches, init_db, insert_draws, load_draws, sync_months, update_latest_draws)


def lotto(period, date, nums=(1, 2, 3, 4, 5, 6), extra=7):
    return Draw.create("lotto649", period, date, nums, extra)


class TestRules(unittest.TestCase):
    def test_strict_numbers(self):
        self.assertEqual(parse_ticket("daily_cash", "5, 4，3 2 1"), ((1,2,3,4,5), None))
        for value in ("1 2 3 4 -5", "1 2 3 4 4", "1 2 3 4 40", "1 2 3 4 a5", "1 2 3"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_ticket("daily_cash", value)

    def test_super_second_zone_independent(self):
        self.assertEqual(parse_ticket("super_lotto", "1 2 3 4 5 6 1"), ((1,2,3,4,5,6), 1))
        for value in ("1 2 3 4 5 6 9", "1 2 3 4 5 39 1"):
            with self.assertRaises(ValueError):
                parse_ticket("super_lotto", value)

    def test_normalization_and_special(self):
        self.assertEqual(lotto("099000105", "2010/12/31", [6,5,4,3,2,1]).draw_id, "99000105")
        self.assertEqual(lotto("1", "2026-03-31T00:00:00+08:00").date, "2026-03-31")
        with self.assertRaises(ValueError):
            lotto("1", "2026-03-31", extra=1)


class FakeCrawler:
    def __init__(self, fail=0, empty=False):
        self.fail = fail
        self.empty = empty
        self.calls = []

    def records(self, game, month):
        self.calls.append((game, tuple(month)))
        if game == "super_lotto" and self.fail:
            self.fail -= 1
            raise OSError("mock network failure")
        if self.empty or month[1] != "12":
            return []
        common = {"期別": "115999001", "開獎日期": "2026-12-10T00:00:00"}
        if game == "lotto649":
            return [{**common,"獎號":[6,5,4,3,2,1],"特別號":7}]
        if game == "super_lotto":
            return [{**common,"第一區":[6,5,4,3,2,1],"第二區":1}]
        return [{**common,"獎號":[5,4,3,2,1]}]

    def lotto649(self, month): return self.records("lotto649", month)
    def super_lotto(self, month): return self.records("super_lotto", month)
    def daily_cash(self, month): return self.records("daily_cash", month)


class TestData(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / "history.db"
        self.now = datetime(2026,12,22)

    def test_missing_database_read_does_not_create(self):
        with self.assertRaises(DataUnavailable):
            find_matches("lotto649", [1,2,3,4,5,6], db_path=self.db)
        self.assertFalse(self.db.exists())

    def test_empty_database_not_a_negative_match(self):
        init_db(self.db)
        with self.assertRaises(DataUnavailable):
            find_matches("lotto649", [1,2,3,4,5,6], db_path=self.db)

    def test_legacy_unsorted_main_and_numeric_order(self):
        init_db(self.db)
        with sqlite3.connect(self.db) as conn:
            conn.execute("INSERT INTO lotto649 VALUES(?,?,?,?,?,?,?,?,?)",
                         ("99000105", "2010/12/31", 6,4,5,2,3,1,7))
        insert_draws([lotto("115000040","2026/03/31")], self.db)
        self.assertEqual(load_draws("lotto649", self.db)[-1].draw_id, "115000040")
        self.assertEqual(database_status(self.db)["games"]["lotto649"]["latest"], "2026-03-31")
        self.assertEqual(len(find_matches("lotto649", [6,5,4,3,2,1], db_path=self.db)), 2)

    def test_insert_idempotent_and_atomic_conflict(self):
        original = lotto("115000040", "2026-03-31")
        self.assertEqual(insert_draws([original], self.db)["lotto649"], 1)
        self.assertEqual(insert_draws([original], self.db)["lotto649"], 0)
        with self.assertRaises(DataConflict):
            insert_draws([lotto("115000041", "2026-04-01"),
                          lotto("115000040", "2026-03-31", extra=8)], self.db)
        self.assertEqual(load_draws("lotto649", self.db), [original])

    def test_backup_preserves_database(self):
        row = lotto("115000040", "2026-03-31")
        insert_draws([row], self.db)
        backup = backup_database(self.db)
        self.assertNotEqual(backup, self.db)
        self.assertEqual(load_draws("lotto649", backup), [row])

    def write_csv(self, rows):
        history = self.root / "csv"
        history.mkdir(exist_ok=True)
        path = history / "大樂透_2026.csv"
        with path.open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(["遊戲名稱","期別","開獎日期","銷售總額","銷售注數","總獎金",
                             "獎號1","獎號2","獎號3","獎號4","獎號5","獎號6","特別號"])
            writer.writerows(rows)
        return history

    def test_csv_import_never_removes_newer_records(self):
        later = lotto("115000041", "2026-04-01")
        insert_draws([later], self.db)
        history = self.write_csv([["大樂透","115000040","2026/03/31",0,0,0,1,2,3,4,5,6,7]])
        self.assertEqual(import_csv_to_db(history, db_path=self.db)["lotto649"], 1)
        self.assertEqual(import_csv_to_db(history, db_path=self.db)["lotto649"], 0)
        self.assertEqual(load_draws("lotto649", self.db)[-1], later)
        self.assertEqual(len(list((self.root / "backups").glob("*.db"))), 2)

    def test_invalid_csv_does_not_touch_database(self):
        original = lotto("115000041", "2026-04-01")
        insert_draws([original], self.db)
        history = self.write_csv([["大樂透","115000040","2026/03/31",0,0,0,1,2,3,4,5,5,7]])
        with self.assertRaises(ValueError):
            import_csv_to_db(history, db_path=self.db)
        self.assertEqual(load_draws("lotto649", self.db), [original])
        self.assertFalse((self.root / "backups").exists())

    def test_current_month_and_year_rollover(self):
        self.assertEqual(sync_months(now=datetime(2026,1,1)), [("2025","12"),("2026","01")])
        self.assertEqual(sync_months("2026-10", self.now),
                         [("2026","10"),("2026","11"),("2026","12")])
        with self.assertRaises(ValueError):
            sync_months("2023-01", self.now)

    def test_sync_retries_and_only_counts_committed(self):
        fake = FakeCrawler(fail=1)
        delays = []
        self.assertEqual(update_latest_draws(fake, db_path=self.db, now=self.now,
                                             attempts=2, sleep=delays.append), 3)
        self.assertEqual(delays, [1])
        self.assertIn(("lotto649", ("2026","11")), fake.calls)
        self.assertEqual(update_latest_draws(fake, db_path=self.db, now=self.now), 0)
        state = database_status(self.db)
        self.assertEqual(state["sync"]["last_status"], "success")
        self.assertEqual(sum(g["count"] for g in state["games"].values()), 3)

    def test_sync_failure_is_explicit_no_partial_writes(self):
        init_db(self.db)
        with self.assertRaises(SyncError):
            update_latest_draws(FakeCrawler(fail=3), db_path=self.db, now=self.now,
                                attempts=1)
        state = database_status(self.db)
        self.assertEqual(sum(g["count"] for g in state["games"].values()), 0)
        self.assertEqual(state["sync"]["last_status"], "error")

    def test_failure_preserves_last_good_sync(self):
        update_latest_draws(FakeCrawler(), db_path=self.db, now=self.now)
        success = database_status(self.db)["sync"]["last_success"]
        with self.assertRaises(SyncError):
            update_latest_draws(FakeCrawler(empty=True), db_path=self.db, now=self.now, attempts=1)
        state = database_status(self.db)
        self.assertEqual(state["sync"]["last_success"], success)
        self.assertEqual(state["sync"]["last_status"], "error")
        self.assertEqual(sum(g["count"] for g in state["games"].values()), 3)

    def test_invalid_legacy_row_not_hidden(self):
        init_db(self.db)
        with sqlite3.connect(self.db) as conn:
            conn.execute("INSERT INTO lotto649 VALUES(?,?,?,?,?,?,?,?,?)",
                         ("1", "2026/03/31", 1,1,2,3,4,5,6))
        with self.assertRaises(DataUnavailable):
            load_draws("lotto649", self.db)


if __name__ == "__main__":
    unittest.main()
