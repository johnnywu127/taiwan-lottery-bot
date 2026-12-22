"""Generate example combinations for mathematical research, not predictions."""
import random

from lottery_rules import GAMES, game_spec
from lottery_scraper import load_draws
from lottery_filters import apply_all_filters, LOTTO649_CONFIG, SUPER_LOTTO_CONFIG, DAILY_CASH_CONFIG

CONFIGS = {"lotto649": LOTTO649_CONFIG, "super_lotto": SUPER_LOTTO_CONFIG,
           "daily_cash": DAILY_CASH_CONFIG}
MAX_ATTEMPTS = 50_000


def random_ticket(game, rng=None):
    rng = rng if rng is not None else random
    spec = game_spec(game)
    main = tuple(sorted(rng.sample(range(1, spec.maximum + 1), spec.count)))
    extra = rng.randint(1, 8) if game == "super_lotto" else None
    return main, extra


def filtered_ticket(game, previous, rng=None, *, seen=None, max_attempts=MAX_ATTEMPTS):
    """Apply the existing filters only to prior records, never future data."""
    if not previous:
        raise ValueError("過濾模式需要先取得歷史資料。")
    rng = rng if rng is not None else random
    config = CONFIGS[game]
    last = previous[-1].numbers
    recent = config["cold_numbers"]["last_n"]
    hot = {n for row in previous[-recent:] for n in row.numbers}
    if seen is None:
        seen = {row.combination for row in previous}
    for _ in range(max_attempts):
        main, extra = random_ticket(game, rng)
        key = (main, extra) if game == "super_lotto" else main
        if key not in seen and apply_all_filters(main, config, last_draw=last, hot_set=hot):
            return main, extra
    return None


def generate_lotto649():
    return list(random_ticket("lotto649")[0])


def generate_super_lotto():
    main, extra = random_ticket("super_lotto")
    return list(main), extra


def generate_daily_cash():
    return list(random_ticket("daily_cash")[0])


def _example(game):
    return filtered_ticket(game, load_draws(game))


def get_unique_recommendation():
    result = _example("lotto649")
    return list(result[0]) if result else None


def get_unique_super_lotto_recommendation():
    result = _example("super_lotto")
    return (list(result[0]), result[1]) if result else None


def get_unique_daily_cash_recommendation():
    result = _example("daily_cash")
    return list(result[0]) if result else None
