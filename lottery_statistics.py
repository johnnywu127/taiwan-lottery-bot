"""Descriptive historical statistics, not forecasts."""
from collections import Counter

from lottery_rules import game_spec
from lottery_scraper import load_draws


def summarize(game, draws):
    rows = sorted(draws, key=lambda row: row.sort_key)
    combinations = Counter(row.combination for row in rows)
    frequencies = Counter(n for row in rows for n in row.numbers)
    spec = game_spec(game)
    return {
        "game": game,
        "count": len(rows),
        "first": rows[0].date if rows else None,
        "latest": rows[-1].date if rows else None,
        "unique_combinations": len(combinations),
        "repeated_combinations": sum(count > 1 for count in combinations.values()),
        "repeat_occurrences": sum(count - 1 for count in combinations.values()),
        "frequency": {n: frequencies[n] for n in range(1, spec.maximum + 1)},
        "recent_coverage": len({n for row in rows[-30:] for n in row.numbers}),
        "recent_periods": min(30, len(rows)),
    }


def historical_summary(game, db_path=None):
    return summarize(game, load_draws(game, db_path))


if __name__ == "__main__":
    import argparse
    import json
    from lottery_rules import GAMES
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", choices=GAMES, default="daily_cash")
    parser.add_argument("--db")
    args = parser.parse_args()
    print(json.dumps(historical_summary(args.game, args.db), ensure_ascii=False, indent=2))
