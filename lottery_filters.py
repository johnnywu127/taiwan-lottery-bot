"""
lottery_filters.py
==================
模組化多層次排除法過濾引擎。

每個過濾器接受號碼列表與設定字典，回傳 True（通過）或 False（被排除）。
透過 apply_all_filters() 統一套用所有條件。
"""

from itertools import combinations
from collections import Counter


# ==================== 各彩券設定檔 ====================

LOTTO649_CONFIG = {
    # 結構性過濾器
    'odd_even':    {'enabled': True,  'allowed_ratios': [(2, 4), (3, 3), (4, 2)]},
    'high_low':    {'enabled': True,  'midpoint': 25},    # 1-24 小, 25-49 大，拒絕全大/全小
    'consecutive': {'enabled': True,  'max_run': 3},       # 最多 3 連號
    'sum_range':   {'enabled': True,  'min_sum': 110, 'max_sum': 190},  # 數學期望 150
    'ac_value':    {'enabled': True,  'min_ac': 4},
    'same_ending': {'enabled': True,  'max_same': 2},      # 同尾數最多 2 個
    # 慣性過濾器
    'repeat_last': {'enabled': True,  'max_repeat': 2},    # 與上期最多重複 2 個
    'neighbor':    {'enabled': True,  'max_neighbors': 2}, # 上期鄰號最多 2 個
    # 歷史過濾器
    'cold_numbers':{'enabled': True,  'max_cold': 4, 'last_n': 30},  # 最多 4 個冷號
}

SUPER_LOTTO_CONFIG = {
    # 僅套用在第一區 (1~38 選 6)
    'odd_even':    {'enabled': True,  'allowed_ratios': [(2, 4), (3, 3), (4, 2)]},
    'high_low':    {'enabled': True,  'midpoint': 20},    # 1-19 小, 20-38 大
    'consecutive': {'enabled': True,  'max_run': 3},
    'sum_range':   {'enabled': True,  'min_sum': 80,  'max_sum': 160}, # 數學期望 117
    'ac_value':    {'enabled': True,  'min_ac': 4},
    'same_ending': {'enabled': True,  'max_same': 2},
    'repeat_last': {'enabled': True,  'max_repeat': 2},
    'neighbor':    {'enabled': True,  'max_neighbors': 2},
    'cold_numbers':{'enabled': True,  'max_cold': 4, 'last_n': 30},
}

DAILY_CASH_CONFIG = {
    # 今彩539：1~39 選 5
    'odd_even':    {'enabled': True,  'allowed_ratios': [(1, 4), (2, 3), (3, 2), (4, 1)]},  # 放寬 1:4 也允許
    'high_low':    {'enabled': True,  'midpoint': 20},    # 1-19 小, 20-39 大
    'consecutive': {'enabled': True,  'max_run': 3},
    'sum_range':   {'enabled': True,  'min_sum': 60,  'max_sum': 155}, # 稍微放寬（期望值 100）
    'ac_value':    {'enabled': True,  'min_ac': 3},       # 5 球 AC 上限較低
    'same_ending': {'enabled': True,  'max_same': 2},
    'repeat_last': {'enabled': True,  'max_repeat': 2},
    'neighbor':    {'enabled': True,  'max_neighbors': 2},
    'cold_numbers':{'enabled': True,  'max_cold': 4, 'last_n': 30},  # 5 球放寬至 4
}


# ==================== 結構性過濾器 ====================

def filter_odd_even(nums: list, config: dict) -> bool:
    """
    奇偶比過濾
    排除奇偶比例不在允許清單中的組合。
    大樂透允許：2:4, 3:3, 4:2（拒絕 0:6, 1:5, 5:1, 6:0）
    今彩539允許：1:4, 2:3, 3:2, 4:1（拒絕 0:5, 5:0）
    """
    if not config.get('enabled', True):
        return True
    odd_count = sum(1 for n in nums if n % 2 == 1)
    even_count = len(nums) - odd_count
    allowed = config.get('allowed_ratios', [(2, 4), (3, 3), (4, 2)])
    return (odd_count, even_count) in allowed


def filter_high_low(nums: list, config: dict) -> bool:
    """
    大小比過濾
    以 midpoint 為界，排除全大或全小的組合。
    大樂透 midpoint=25：1-24 為小，25-49 為大。
    """
    if not config.get('enabled', True):
        return True
    midpoint = config.get('midpoint', 25)
    low_count = sum(1 for n in nums if n < midpoint)
    high_count = len(nums) - low_count
    return low_count > 0 and high_count > 0


def filter_consecutive(nums: list, config: dict) -> bool:
    """
    連續號過濾
    排除包含超過 max_run 個連號的組合。
    max_run=3 代表允許最多 3 連號（1,2,3 通過；1,2,3,4 排除）。
    """
    if not config.get('enabled', True):
        return True
    max_run = config.get('max_run', 3)
    sorted_nums = sorted(nums)
    current_run = 1
    for i in range(1, len(sorted_nums)):
        if sorted_nums[i] == sorted_nums[i - 1] + 1:
            current_run += 1
        else:
            current_run = 1
        if current_run > max_run:   # 超過 max_run 才排除
            return False
    return True


def filter_sum_range(nums: list, config: dict) -> bool:
    """
    總和區間過濾
    排除號碼加總後超出 [min_sum, max_sum] 的組合。
    僅篩選指定總和區間，不會提高單組中獎機率。
    大樂透：110-190（期望值 150）
    威力彩區一：80-160（期望值 117）
    今彩539：60-155（期望值 100）
    """
    if not config.get('enabled', True):
        return True
    total = sum(nums)
    return config['min_sum'] <= total <= config['max_sum']


def filter_ac_value(nums: list, config: dict) -> bool:
    """
    AC 值（Arithmetic Complexity）過濾
    計算六個號碼兩兩相減的差值集合大小，再減去（n-1）即為 AC 值。
    AC 值描述組合複雜度，不用於預測公平開獎。
    排除 AC 值低於 min_ac 的組合（例如等差數列 AC 值 = 0）。
    公式：AC = len({|a-b| : a,b in nums, a≠b}) - (n-1)
    """
    if not config.get('enabled', True):
        return True
    min_ac = config.get('min_ac', 4)
    diffs = set()
    for a, b in combinations(nums, 2):
        diffs.add(abs(a - b))
    ac = len(diffs) - (len(nums) - 1)
    return ac >= min_ac


def filter_same_ending(nums: list, config: dict) -> bool:
    """
    末位數（尾數）重複過濾
    排除包含 3 個以上相同尾數的號碼（例如 02, 12, 22 同為尾數 2）。
    """
    if not config.get('enabled', True):
        return True
    max_same = config.get('max_same', 2)
    endings = [n % 10 for n in nums]
    counts = Counter(endings)
    return max(counts.values()) <= max_same


# ==================== 慣性過濾器 ====================

def filter_repeat_last(nums: list, last_draw: list, config: dict) -> bool:
    """
    連莊號限制
    排除與上期重複超過 max_repeat 個號碼的組合。
    這只是篩選條件，不代表下一次開獎的機率優勢。
    """
    if not config.get('enabled', True) or last_draw is None:
        return True
    max_repeat = config.get('max_repeat', 2)
    repeat_count = len(set(nums) & set(last_draw))
    return repeat_count <= max_repeat


def filter_neighbor(nums: list, last_draw: list, config: dict) -> bool:
    """
    鄰號過多排除
    計算候選組合中屬於「上期號碼 ±1」的鄰號數量。
    排除超過 max_neighbors 個鄰號的組合。
    """
    if not config.get('enabled', True) or last_draw is None:
        return True
    # 防御 last_draw 中含 None 的情況
    clean_last = [n for n in last_draw if n is not None]
    if not clean_last:
        return True
    max_neighbors = config.get('max_neighbors', 2)
    # 建立鄰號集合（排除上期號碼本身）
    neighbor_set = set()
    for n in clean_last:
        neighbor_set.add(n - 1)
        neighbor_set.add(n + 1)
    neighbor_set -= set(clean_last)
    neighbor_count = sum(1 for n in nums if n in neighbor_set)
    return neighbor_count <= max_neighbors


# ==================== 歷史過濾器 ====================

def filter_cold_numbers(nums: list, hot_set: set, config: dict) -> bool:
    """
    冷號過多排除
    hot_set 為近 N 期出現過的號碼。
    不在 hot_set 中的號碼視為冷號。
    排除包含超過 max_cold 個冷號的組合。
    這是近期出現與否的描述，不是預測或頻率排名。
    """
    if not config.get('enabled', True) or not hot_set:
        return True
    max_cold = config.get('max_cold', 4)
    cold_count = sum(1 for n in nums if n not in hot_set)
    return cold_count <= max_cold


# ==================== 主過濾函式 ====================

def apply_all_filters(
    nums: list,
    config: dict,
    last_draw: list = None,
    hot_set: set = None
) -> bool:
    """
    套用所有已啟用的過濾器，全部通過才回傳 True。
    參數：
        nums      : 候選號碼列表（已排序）
        config    : 設定字典（LOTTO649_CONFIG / SUPER_LOTTO_CONFIG / DAILY_CASH_CONFIG）
        last_draw : 上一期的號碼列表（可為 None）
        hot_set   : 近 N 期出現過的號碼 Set（可為 None）
    """
    checks = (
        lambda: filter_odd_even(nums,     config.get('odd_even',     {})),
        lambda: filter_high_low(nums,     config.get('high_low',     {})),
        lambda: filter_consecutive(nums,  config.get('consecutive',  {})),
        lambda: filter_sum_range(nums,    config.get('sum_range',    {})),
        lambda: filter_ac_value(nums,     config.get('ac_value',     {})),
        lambda: filter_same_ending(nums,  config.get('same_ending',  {})),
        lambda: filter_repeat_last(nums,  last_draw, config.get('repeat_last', {})),
        lambda: filter_neighbor(nums,     last_draw, config.get('neighbor',    {})),
        lambda: filter_cold_numbers(nums, hot_set,   config.get('cold_numbers',{})),
    )
    return all(check() for check in checks)


# ==================== 單元測試（直接執行）====================

if __name__ == "__main__":
    import sys
    tests = [
        # (nums, expected, desc)
        ([1, 3, 5, 7, 9, 11],     False, "[ODD_EVEN] all-odd (6:0) - should REJECT"),
        ([2, 4, 6, 8, 10, 12],    False, "[ODD_EVEN] all-even (0:6) - should REJECT"),
        ([1, 2, 15, 20, 35, 48],  True,  "[ODD_EVEN] ratio 3:3 - should PASS"),
        ([1, 2, 3, 4, 11, 32],    False, "[CONSEC] 4 consecutive - should REJECT"),
        ([10, 11, 12, 25, 36, 42],True,  "[CONSEC] 3 consecutive valid sum - should PASS"),
        ([1, 5, 9, 13, 17, 21],   False, "[AC] arithmetic seq AC=0 - should REJECT"),
        ([2, 5, 10, 12, 22, 32],  False, "[ENDING] 3+ same ending digit - should REJECT"),
        ([5, 12, 22, 31, 40, 48], True,  "[GENERAL] normal combo - should PASS"),
    ]

    print("=== lottery_filters Unit Tests ===")
    print()
    all_pass = True
    for nums, expected, desc in tests:
        sorted_nums = sorted(nums)
        result = apply_all_filters(sorted_nums, LOTTO649_CONFIG)
        status = "PASS" if result == expected else "FAIL"
        if result != expected:
            all_pass = False
        print(f"[{status}] {desc}")
        print(f"       nums={sorted_nums} | got={result} | want={expected}")
        print()

    print("=== Summary ===")
    print("All tests passed!" if all_pass else "Some tests FAILED.")
    sys.exit(0 if all_pass else 1)
