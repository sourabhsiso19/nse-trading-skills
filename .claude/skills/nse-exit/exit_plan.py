"""nse-exit: fix the stop-loss and target before buying. Long intraday trades on NSE only.

    python3 exit_plan.py --symbol ABC --entry 802 --range-high 800 --range-low 790
    python3 exit_plan.py --symbol ABC --entry 802 --stop low|pct:1|795 --target 2R|816
    python3 exit_plan.py --from-entry           # use the breakout that nse-entry just found
"""
import argparse
import re

import nse_rules as nse


def plan(symbol, entry, stop="mid", target="2R", high=None, low=None, tick=None,
         prev_close=None, band=None):
    symbol, entry = nse.symbol_of(symbol), nse.positive(entry, "Entry price")
    notes = []
    tick = nse.positive(tick, "Tick size") if tick else nse.tick_for(entry)
    if nse.to_tick(entry, tick) != entry:
        raise nse.Refused("An entry of %s is not a valid NSE price for %s. It moves in steps of %s, so use %s."
                          % (nse.rupees(entry), symbol, nse.rupees(tick), nse.rupees(nse.to_tick(entry, tick))))

    if (high is None) != (low is None):
        raise nse.Refused("Give both the opening range high and low.")
    if high is not None:
        high, low = nse.positive(high, "Range high"), nse.positive(low, "Range low")
        if high <= low:
            raise nse.Refused("The opening range high must be above the low.")

    text = str(stop).strip().lower()
    if text in ("mid", "low"):
        if high is None:
            raise nse.Refused("To place the stop from the opening range I need its high and low (09:15 to 09:30). "
                              "Or give a stop price, or a percentage such as pct:1.")
        raw, rule = ((high + low) / 2, "middle of the opening range") if text == "mid" else (low, "opening range low")
    elif text.startswith("pct:"):
        pct = nse.positive(text[4:], "Stop percentage")
        raw, rule = entry * (100 - pct) / 100, "%s%% below entry" % pct.normalize()
    else:
        raw, rule = nse.positive(text, "Stop price"), "your price"
    stop_price = nse.to_tick(raw, tick, "down")
    if stop_price != raw:
        rule += ", rounded down to a valid price"
    if stop_price >= entry:
        raise nse.Refused("The stop %s is not below the entry %s. For a buy, the stop must be lower."
                          % (nse.rupees(stop_price), nse.rupees(entry)))
    if stop_price <= 0:
        raise nse.Refused("That stop is at or below zero.")
    risk = entry - stop_price
    if risk < entry / 1000:
        raise nse.Refused("The stop is only %s away, under 0.1%% of the price. Normal movement would hit it."
                          % nse.rupees(risk))

    m = re.match(r"^([\d.]+)\s*r$", str(target).strip().lower())
    raw = entry + nse.positive(m.group(1), "Target") * risk if m else nse.positive(target, "Target price")
    target_price = nse.to_tick(raw, tick)
    if target_price <= entry:
        raise nse.Refused("The target %s is not above the entry %s." % (nse.rupees(target_price), nse.rupees(entry)))

    if (prev_close is None) != (band is None):
        raise nse.Refused("Give both the previous close and the price band percentage.")
    if band is not None:
        floor, ceiling = nse.band_limits(prev_close, band, tick)
        if not floor <= entry <= ceiling:
            raise nse.Refused("The entry is outside today's price band, %s to %s."
                              % (nse.rupees(floor), nse.rupees(ceiling)))
        if target_price > ceiling:
            raise nse.Refused("The target %s is above today's upper circuit %s, so it cannot be reached today."
                              % (nse.rupees(target_price), nse.rupees(ceiling)))
        if stop_price <= floor:
            raise nse.Refused("The stop %s is at or below today's lower circuit %s. You may not be able to sell there."
                              % (nse.rupees(stop_price), nse.rupees(floor)))
        notes.append("Price band today: %s to %s." % (nse.rupees(floor), nse.rupees(ceiling)))
    else:
        notes.append("Price band not checked. Give yesterday's close and the band % to check it.")
    return {"symbol": symbol, "entry": str(entry), "stop": str(stop_price), "target": str(target_price),
            "risk": str(risk), "reward_risk": str(round((target_price - entry) / risk, 2)),
            "tick": str(tick), "stop_rule": rule, "stop_choice": text, "range_high": high and str(high),
            "range_low": low and str(low), "prev_close": prev_close and str(prev_close),
            "band": band and str(band)}, notes


def main(argv):
    ap = argparse.ArgumentParser(description="Set the stop and target before you buy (NSE, long, intraday).")
    ap.add_argument("--from-entry", action="store_true", help="read the breakout found by nse-entry")
    ap.add_argument("--symbol")
    ap.add_argument("--entry")
    ap.add_argument("--stop", default="mid", help="mid, low, pct:X or a price")
    ap.add_argument("--target", default="2R", help="such as 2R, or a price")
    ap.add_argument("--range-high")
    ap.add_argument("--range-low")
    ap.add_argument("--prev-close")
    ap.add_argument("--band", help="price band percentage: 2, 5, 10 or 20")
    ap.add_argument("--tick", help="only if your broker shows a different tick size")
    ap.add_argument("--practice", action="store_true", help="pretend it is 10:15 on the next trading day")
    a = ap.parse_args(argv)
    entry_time = None
    if a.from_entry:
        found = nse.load("entry.json")
        if not found:
            raise nse.Refused("nse-entry has not found a breakout yet.")
        a.practice = found["practice"]
        if found["date"] != nse.Clock(practice=a.practice).date:
            raise nse.Refused("The saved breakout is from %s. Run nse-entry again." % found["date"])
        a.symbol, a.entry, entry_time = found["symbol"], found["entry"], found["time"]
        a.range_high, a.range_low = found["range_high"], found["range_low"]
    elif not (a.symbol and a.entry):
        raise nse.Refused("Give the symbol and the planned entry price.")
    clock = nse.Clock(practice=a.practice)
    limits, _ = nse.limits()
    p, notes = plan(a.symbol, a.entry, a.stop, a.target, a.range_high, a.range_low, a.tick, a.prev_close, a.band)
    p.update(date=clock.date, practice=clock.practice, out_by=limits["out_by"], entry_time=entry_time)
    why = nse.closed_reason(clock.now.date())
    if why:
        notes.append("The NSE is closed today (%s), so nse-risk will block this plan. "
                     "For a demo, use practice mode." % why)
    nse.save("plan.json", p)
    print("EXIT PLAN: buy %s (%s)" % (p["symbol"], clock.label()))
    print("  Entry        %s" % nse.rupees(p["entry"]))
    print("  Stop-loss    %s  (%s)" % (nse.rupees(p["stop"]), p["stop_rule"]))
    print("  Target       %s" % nse.rupees(p["target"]))
    print("  Risk         %s a share" % nse.rupees(p["risk"]))
    print("  Reward:risk  %s, before charges" % p["reward_risk"])
    print("  Out by       %s IST, win or lose. Keep this before your broker's auto square-off." % p["out_by"])
    for n in notes:
        print("  Note: " + n)
    print("A stop is a plan, not a guarantee: a fast market can fill it lower. " + nse.EDUCATION)


if __name__ == "__main__":
    nse.run(main)
