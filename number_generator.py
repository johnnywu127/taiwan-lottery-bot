import random
from lottery_scraper import get_history_set, get_last_draw, get_hot_numbers
from lottery_filters import (
    apply_all_filters,
    LOTTO649_CONFIG,
    SUPER_LOTTO_CONFIG,
    DAILY_CASH_CONFIG
)


def generate_lotto649():
    """產生大樂透號碼 (從 1~49 選 6 個號碼)"""
    numbers = random.sample(range(1, 50), 6)
    numbers.sort()
    return numbers


def get_unique_recommendation():
    """
    獲取一組通過所有過濾條件的大樂透號碼。
    套用層次：歷史頭獎 → 結構性 → 慣性 → 統計 → 歷史軌跡
    """
    history_set = get_history_set("lotto649")
    last_draw   = get_last_draw("lotto649")
    hot_set     = get_hot_numbers("lotto649", last_n=LOTTO649_CONFIG['cold_numbers']['last_n'])

    attempts = 0
    while attempts < 50000:
        candidate = generate_lotto649()
        if (tuple(candidate) not in history_set and
                apply_all_filters(candidate, LOTTO649_CONFIG, last_draw=last_draw, hot_set=hot_set)):
            return candidate
        attempts += 1

    return None


def generate_super_lotto():
    """產生威力彩號碼 (1區 1~38 選 6，2區 1~8 選 1)"""
    zone1 = random.sample(range(1, 39), 6)
    zone1.sort()
    zone2 = random.randint(1, 8)
    return zone1, zone2


def get_unique_super_lotto_recommendation():
    """
    獲取一組通過所有過濾條件的威力彩號碼。
    過濾器僅套用在第一區（zone1），第二區為獨立抽籤。
    """
    history_set = get_history_set("super_lotto")
    last_draw   = get_last_draw("super_lotto")   # 回傳的是第一區 6 碼
    hot_set     = get_hot_numbers("super_lotto", last_n=SUPER_LOTTO_CONFIG['cold_numbers']['last_n'])

    attempts = 0
    while attempts < 50000:
        z1, z2 = generate_super_lotto()
        if ((tuple(z1), z2) not in history_set and
                apply_all_filters(z1, SUPER_LOTTO_CONFIG, last_draw=last_draw, hot_set=hot_set)):
            return z1, z2
        attempts += 1

    return None


def generate_daily_cash():
    """產生今彩539號碼 (從 1~39 選 5 個號碼)"""
    numbers = random.sample(range(1, 40), 5)
    numbers.sort()
    return numbers


def get_unique_daily_cash_recommendation():
    """
    獲取一組通過所有過濾條件的今彩539號碼。
    """
    history_set = get_history_set("daily_cash")
    last_draw   = get_last_draw("daily_cash")
    hot_set     = get_hot_numbers("daily_cash", last_n=DAILY_CASH_CONFIG['cold_numbers']['last_n'])

    attempts = 0
    while attempts < 50000:
        candidate = generate_daily_cash()
        if (tuple(candidate) not in history_set and
                apply_all_filters(candidate, DAILY_CASH_CONFIG, last_draw=last_draw, hot_set=hot_set)):
            return candidate
        attempts += 1

    return None


if __name__ == "__main__":
    print("正在測試產生推薦號碼（已套用多層次排除法）...")
    print(f"大樂透 : {get_unique_recommendation()}")
    print(f"威力彩 : {get_unique_super_lotto_recommendation()}")
    print(f"今彩539: {get_unique_daily_cash_recommendation()}")
