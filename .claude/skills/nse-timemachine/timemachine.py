"""nse-timemachine: replay the rest of the day 10,000 times from the stock's own past candles.

    python3 timemachine.py                       # tests my-trades/plan.json (from nse-exit)
    python3 timemachine.py --symbol INFY --entry 1100 --stop 1092 --target 1116 --date 2026-11-12 --at 10:15

How it works
  1. Take up to 60 past sessions of 5-minute candles. Today is never included.
  2. Turn each candle into its move from the candle before it.
  3. One replay starts at the entry price. For each candle left until your out-by time it picks a past
     candle at random from the same time of day, give or take 10 minutes, and applies its move.
  4. If one candle touches both stop and target, it counts as the stop.
  5. Charges and slippage are taken off every result.
  6. Then the same breakout rule is run on those real past sessions, with no simulation.
The same plan and data always give the same answer, because the random numbers start from a fixed seed.
"""
import argparse
import random
from decimal import ROUND_FLOOR

import nse_market as market
import nse_rules as nse

MIN_SESSIONS = 20
WINDOW = 2


def pool_of(sessions, until):
    """pool[slot] = every past candle at that slot, as ratios to the close before it."""
    pool = {s: [] for s in range(1, until)}
    for bars in sessions:
        for s in range(1, until):
            before = bars[s - 1][3]
            _, high, low, close, _ = bars[s]
            pool[s].append((high / before, low / before, close / before))
    return pool


def replay(pool, start, until, entry, stop, target, runs, seed):
    """(target first, stop first, [closing prices of the rest])."""
    rnd = random.Random(seed).random
    plan = [[c for t in range(max(1, s - WINDOW), min(until - 1, s + WINDOW) + 1) for c in pool[t]]
            for s in range(start, until)]
    sizes = [(p, len(p)) for p in plan]
    wins, losses, rest = 0, 0, []
    for _ in range(runs):
        price = entry
        for choices, n in sizes:
            high, low, close = choices[int(rnd() * n)]
            if price * low <= stop:
                losses += 1
                break
            if price * high >= target:
                wins += 1
                break
            price *= close
        else:
            rest.append(price)
    return wins, losses, rest


def past_record(sessions, limits, until, choice, risk_pct, reward):
    """What the same breakout rule did on the real past sessions: (target, stop, neither, [R])."""
    wins, losses, results = 0, 0, []
    for bars in sessions:
        found = market.breakout(bars, limits)
        if not found or found[0] is None or found[0] + 1 >= until:
            continue
        slot, high, low = found
        entry = bars[slot][3]
        stop = {"mid": (high + low) / 2, "low": low}.get(choice, entry * (1 - risk_pct))
        risk = entry - stop
        for s in range(slot + 1, until):
            if bars[s][2] <= stop:
                losses += 1
                results.append(-1.0)
                break
            if bars[s][1] >= entry + reward * risk:
                wins += 1
                results.append(reward)
                break
        else:
            results.append((bars[until - 1][3] - entry) / risk)
    return wins, losses, len(results) - wins - losses, results


def verdict(before, after):
    if after > 0.05:
        return "In past data this kind of plan came out ahead after costs. That can change."
    if after >= -0.05:
        return "Close to break-even after costs."
    if before > -0.05:
        return "Close to a coin flip before costs, and a losing plan after them."
    return "A losing plan in this test, even before costs."


def main(argv):
    ap = argparse.ArgumentParser(description="Replay a plan 10,000 times.")
    for k in ("symbol", "entry", "stop", "target"):
        ap.add_argument("--" + k)
    ap.add_argument("--runs", type=int, default=10000)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--slippage", type=float, default=0.02, help="%% lost to slippage on each side")
    market.add_clock_options(ap)
    a = ap.parse_args(argv)
    limits, _ = nse.limits()
    typed = [a.symbol, a.entry, a.stop, a.target]
    plan = None if any(typed) else nse.load("plan.json")
    if any(typed):
        if not all(typed):
            raise nse.Refused("Give the symbol, entry, stop and target together, or run nse-exit first.")
        values, choice, begin = typed, "", None
    elif plan:
        values = [plan[k] for k in ("symbol", "entry", "stop", "target")]
        choice, begin = plan.get("stop_choice", ""), plan.get("entry_time")
        a.practice = plan["practice"]
    else:
        raise nse.Refused("There is no plan yet. Run nse-exit first, or give the symbol, entry, stop and target.")
    if not 100 <= a.runs <= 100000:
        raise nse.Refused("The number of replays must be between 100 and 1,00,000.")
    if not 0 <= a.slippage <= 1:
        raise nse.Refused("Slippage must be between 0 and 1 percent.")
    clock = market.clock_from(a)
    if plan and plan["date"] != clock.date:
        raise nse.Refused("The saved plan is for %s. Make a new plan with nse-exit." % plan["date"])
    symbol = nse.symbol_of(values[0])
    entry, stop, target = (nse.positive(v, k) for v, k in zip(values[1:], ("Entry", "Stop", "Target")))
    if not stop < entry < target:
        raise nse.Refused("For a buy, the stop must be below the entry and the target above it.")
    risk = entry - stop
    begin = begin or clock.now.strftime("%H:%M")
    if nse.closed_reason(clock.now.date()):
        begin = limits["first_entry"]                   # on a holiday, test a whole trading day
    until = market.slot_at(limits["out_by"])
    start = max(1, market.slot_at(begin)) if "09:15" <= begin < "15:30" else market.slot_at(limits["first_entry"])
    if start >= until:
        raise nse.Refused("There is no time left before your out-by time, %s." % limits["out_by"])

    days = market.candles(symbol, clock, past=True)
    sessions = [b for d, b in sorted(days.items()) if d < clock.date and all(s in b for s in range(until))][-60:]
    if len(sessions) < MIN_SESSIONS:
        raise nse.Refused("Only %d complete past sessions for %s. At least %d are needed for a fair test."
                          % (len(sessions), symbol, MIN_SESSIONS))
    e, s, t = float(entry), float(stop), float(target)
    wins, losses, rest = replay(pool_of(sessions, until), start, until, e, s, t, a.runs, a.seed)
    reward = (t - e) / float(risk)

    whole = min(nse.num(limits["max_loss_per_trade"]) / risk,
                nse.num(limits["capital"]) * nse.num(limits["max_position_pct"]) / 100 / entry)
    qty = max(1, int(whole.to_integral_value(ROUND_FLOOR)))
    cost = float(nse.charges(entry, entry, qty, limits) / (risk * qty)) + 2 * a.slippage / 100 * e / float(risk)
    average = (wins * reward - losses + sum((p - e) / float(risk) for p in rest)) / a.runs
    history = past_record(sessions, limits, until, choice, float(risk / entry), reward)

    def share(n):
        return "%5.1f%%" % (100.0 * n / a.runs)
    print("TIME MACHINE: %s (%s)" % (symbol, clock.label()))
    print("  Plan: buy %s, stop %s, target %s (%.1fR)" % (
        nse.rupees(entry), nse.rupees(stop), nse.rupees(target), reward))
    print("  %s replays, %s to %s, built from %d past sessions. Seed %d." % (
        "{:,}".format(a.runs), market.slot_time(start).strftime("%H:%M"), limits["out_by"], len(sessions), a.seed))
    print("  Target first  %s" % share(wins))
    print("  Stop first    %s" % share(losses))
    print("  Neither       %s  still open at %s" % (share(len(rest)), limits["out_by"]))
    print("  Average result: %+.2fR a trade before costs, %+.2fR after charges and slippage."
          % (average, average - cost))
    print("  1R is the %s a share you risk. A stop costs 1R and this target earns %.1fR." % (nse.rupees(risk), reward))
    w, l, n, results = history
    if results:
        print("  Real past days: the opening range breakout rule fired on %d of %d days. Target %d, stop %d, "
              "neither %d. Average %+.2fR after costs." % (
                  len(results), len(sessions), w, l, n, sum(results) / len(results) - cost))
    else:
        print("  Real past days: the opening range breakout rule did not fire.")
    print("VERDICT: " + verdict(average, average - cost))
    print("This only knows the past 60 days. It cannot see news or results, and it is not a prediction. "
          + nse.EDUCATION)


if __name__ == "__main__":
    nse.run(main)
