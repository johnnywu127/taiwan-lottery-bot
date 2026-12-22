from datetime import date, timedelta
import random
import unittest
from unittest.mock import patch

from backtester import backtest, evaluate_ticket
from lottery_rules import Draw, GAMES
from lottery_statistics import summarize
from number_generator import random_ticket
from lottery_filters import filter_ac_value


def history(game, n=40):
    rng = random.Random(123)
    rows = []
    for i in range(n):
        main, extra = random_ticket(game, rng)
        if game == "lotto649":
            extra = next(x for x in range(1,50) if x not in main)
        rows.append(Draw.create(game, str(115000001+i),
                                (date(2026,1,1)+timedelta(days=i)).isoformat(),
                                main, extra))
    return rows


class BacktestTests(unittest.TestCase):
    def test_only_past_records_available(self):
        rows = history("daily_cash")
        captured = []
        def inspect(game, prior, rng, *, seen):
            captured.append((prior[-1].draw_id, len(prior), len(seen)))
            return random_ticket(game, rng)
        with patch("backtester.filtered_ticket", side_effect=inspect):
            report = backtest("daily_cash", list(reversed(rows)), limit=3, samples=2)
        self.assertEqual([v[0] for v in captured], [rows[36].draw_id]*2+[rows[37].draw_id]*2+[rows[38].draw_id]*2)
        self.assertEqual([v[1] for v in captured], [37,37,38,38,39,39])
        self.assertEqual(report["metrics"]["filtered"]["count"], 6)

    def test_reproducible_and_equal_sample_count(self):
        for game in GAMES:
            with self.subTest(game=game):
                rows = history(game)
                a = backtest(game, rows, limit=5, samples=3, seed=42)
                b = backtest(game, rows, limit=5, samples=3, seed=42)
                self.assertEqual(a,b)
                self.assertEqual(a["metrics"]["uniform"]["count"], a["metrics"]["filtered"]["count"])
                for m in a["metrics"].values():
                    self.assertEqual(sum(m["matches"].values()), m["count"])
                self.assertEqual(a["fair_mean_main_matches"], GAMES[game].count**2 / GAMES[game].maximum)

    def test_failed_filter_keeps_equal_comparison(self):
        with patch("backtester.filtered_ticket", return_value=None):
            r = backtest("daily_cash", history("daily_cash"), limit=2, samples=3)
        self.assertEqual(r["skipped_pairs"],6)
        self.assertEqual(r["metrics"]["uniform"]["count"],0)
        self.assertIsNone(r["approx_interval_95"])

    def test_super_full_match_requires_second_zone(self):
        row=Draw.create("super_lotto","1","2026-01-01",[1,2,3,4,5,6],7)
        self.assertEqual(evaluate_ticket("super_lotto", (row.numbers,7),row),(6,True,True))
        self.assertEqual(evaluate_ticket("super_lotto", (row.numbers,8),row),(6,False,False))

    def test_reject_short_or_duplicate_history(self):
        with self.assertRaises(ValueError):
            backtest("daily_cash", history("daily_cash",10))
        rows=history("daily_cash")
        with self.assertRaises(ValueError):
            backtest("daily_cash",rows+[rows[-1]])

    def test_descriptive_repeat_count(self):
        a=Draw.create("daily_cash","1","2026-01-01",[1,2,3,4,5])
        b=Draw.create("daily_cash","2","2026-01-02",[5,4,3,2,1])
        result=summarize("daily_cash",[a,b])
        self.assertEqual(result["repeat_occurrences"],1)
        self.assertEqual(result["frequency"][1],2)
        self.assertEqual(result["recent_coverage"],5)

    def test_ac_zero_for_arithmetic_sequence(self):
        self.assertFalse(filter_ac_value([1,4,7,10,13,16],{"min_ac":1}))


if __name__ == "__main__":
    unittest.main()
