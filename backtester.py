"""Chronological, reproducible comparison of existing filters vs uniform draws.

Simulated selections are research samples, not tickets purchased or predicted
winning numbers. No filter tuning on holdout data is performed.
"""
import argparse
from collections import Counter
import json
import math
import random
import statistics

from lottery_rules import GAMES, game_spec
from lottery_scraper import load_draws
from number_generator import filtered_ticket, random_ticket


def evaluate_ticket(game, ticket, actual):
    main, extra = ticket
    matches = len(set(main) & set(actual.numbers))
    second_match = game == "super_lotto" and extra == actual.extra
    full = matches == game_spec(game).count and (game != "super_lotto" or second_match)
    return matches, full, second_match


def backtest(game, draws, *, limit=300, samples=5, min_history=30, seed=42):
    spec = game_spec(game)
    if any(type(n) is not int or n < 1 for n in (limit, samples, min_history)):
        raise ValueError("回測期數、樣本數及起始歷史筆數必須為正整數。")
    if limit > 10_000 or samples > 100:
        raise ValueError("單次回測上限為 10,000 期及每期 100 個樣本。")
    rows = sorted(draws, key=lambda r: r.sort_key)
    if any(r.game != game for r in rows):
        raise ValueError("回測資料混合不同彩券。")
    if len({r.draw_id for r in rows}) != len(rows):
        raise ValueError("回測資料包含重複期別。")
    if len(rows) <= min_history:
        raise ValueError("歷史資料不足，無法進行逐期回測。")
    start = max(min_history, len(rows) - limit)
    past = list(rows[:start])
    seen = {r.combination for r in past}
    rng_uniform, rng_filtered = random.Random(seed), random.Random(seed + 1)
    metrics = {mode: {"matches": Counter(), "full_matches": 0, "second_matches": 0,
                      "count": 0, "sum_matches": 0} for mode in ("uniform", "filtered")}
    differences = []
    skipped = 0
    for actual in rows[start:]:
        paired = []
        for _ in range(samples):
            uniform = random_ticket(game, rng_uniform)
            filtered = filtered_ticket(game, past, rng_filtered, seen=seen)
            if filtered is None:
                skipped += 1
                continue
            scores = {}
            for mode, ticket in (("uniform", uniform), ("filtered", filtered)):
                main_hits, full, second = evaluate_ticket(game, ticket, actual)
                stat = metrics[mode]
                stat["matches"][main_hits] += 1
                stat["full_matches"] += int(full)
                stat["second_matches"] += int(second)
                stat["sum_matches"] += main_hits
                stat["count"] += 1
                scores[mode] = main_hits
            paired.append(scores["filtered"] - scores["uniform"])
        if paired:
            differences.append(statistics.mean(paired))
        # Only now can this draw influence subsequent samples.
        past.append(actual)
        seen.add(actual.combination)

    for stat in metrics.values():
        stat["mean_matches"] = stat["sum_matches"] / stat["count"] if stat["count"] else None
        stat["matches"] = {str(k): stat["matches"].get(k, 0) for k in range(spec.count + 1)}
    diff = statistics.mean(differences) if differences else None
    interval = None
    if len(differences) >= 2:
        radius = 1.96 * statistics.stdev(differences) / math.sqrt(len(differences))
        interval = [diff - radius, diff + radius]
    return {
        "game": game, "date_start": rows[start].date, "date_end": rows[-1].date,
        "evaluated_periods": len(rows) - start, "paired_periods": len(differences),
        "initial_training_periods": start, "samples_per_period": samples, "seed": seed,
        "skipped_pairs": skipped, "metrics": metrics,
        "fair_mean_main_matches": spec.count ** 2 / spec.maximum,
        "fair_full_match_denominator": math.comb(spec.maximum, spec.count) * (8 if game == "super_lotto" else 1),
        "paired_mean_difference": diff, "approx_interval_95": interval,
        "note": "等量模擬、逐期使用過去資料；信賴區間為依期別平均差的常態近似，非未來預測。",
    }


def format_report(report):
    label = game_spec(report["game"]).label
    lines = [f"{label} 歷史回測（研究樣本）",
             f"{report['date_start']} ～ {report['date_end']}",
             f"回測 {report['evaluated_periods']} 期；每期 {report['samples_per_period']} 對模擬",
             f"跳過無法產生配對的樣本：{report['skipped_pairs']}",
             f"公平模型理論平均主號命中數：{report['fair_mean_main_matches']:.3f}", ""]
    for mode, name in (("uniform", "完全隨機"), ("filtered", "既有過濾法")):
        m = report["metrics"][mode]
        mean = f"{m['mean_matches']:.3f}" if m["mean_matches"] is not None else "無有效樣本"
        lines.extend([f"{name}：{m['count']} 組；平均主號命中 {mean}",
                      "主號命中分布：" + " / ".join(f"{k}個:{v}" for k, v in m["matches"].items()),
                      f"完整組合命中：{m['full_matches']}"])
        if report["game"] == "super_lotto":
            lines.append(f"第二區命中：{m['second_matches']}")
    interval = report["approx_interval_95"]
    if interval:
        lines.append(f"每期配對平均差（過濾－隨機）：{report['paired_mean_difference']:+.3f}")
        lines.append(f"近似95%區間：[{interval[0]:+.3f}, {interval[1]:+.3f}]")
    lines.append("回測是歷史研究，不代表未來機率或獲利。")
    return "\n".join(lines)


def run_backtest(game, db_path=None, **kwargs):
    return backtest(game, load_draws(game, db_path), **kwargs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", choices=GAMES, default="daily_cash")
    parser.add_argument("--draws", type=int, default=300)
    parser.add_argument("--samples", type=int, default=5)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--db")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = run_backtest(args.game, args.db, limit=args.draws, samples=args.samples, seed=args.seed)
    print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else format_report(result))
