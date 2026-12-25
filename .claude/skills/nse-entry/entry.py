"""nse-entry: waiting, triggered or expired, for an opening range breakout.

    python3 entry.py RELIANCE                          # check once
    python3 entry.py RELIANCE --watch                  # check every minute until it triggers
    python3 entry.py ABC --practice --at 09:57         # made-up stock, any time of day
    python3 entry.py RELIANCE --date 2026-11-12 --at 10:15
"""
import argparse
import time

import nse_market as market
import nse_rules as nse

def check(symbol, clock, limits):
    """(state, lines, entry or None)."""
    def price(x):
        return nse.rupees(nse.num(x))
    if clock.now.time() < nse.dt.time(9, 30):
        return "WAITING", ["The opening range forms from 09:15 to 09:30."], None
    bars = market.candles(symbol, clock).get(clock.date, {})
    found = market.breakout(bars, limits)
    if not found:
        return "WAITING", ["The first three 5-minute candles are not all available yet. "
                           "Yahoo can be a few minutes late."], None
    slot, high, low = found
    last = max(bars)
    lines = ["Opening range: %s to %s." % (price(low), price(high)),
             "Last completed candle closed at %s, at %s." % (
                 price(bars[last][3]), market.slot_time(last + 1).strftime("%H:%M"))]
    behind = market.slots_done(clock.now) - 1 - last
    if behind >= 2:
        lines.append("The data is about %d minutes behind the clock." % (behind * 5))
    if slot is None:
        early = [s for s in bars if s >= market.RANGE_SLOTS and bars[s][3] > high]
        if early and min(early) < market.slot_at(limits["first_entry"]) - 1:
            return "EXPIRED", lines + ["It broke out before your first entry time, %s." % limits["first_entry"]], None
        if clock.now.time() > nse.hhmm(limits["last_entry"], "last_entry"):
            return "EXPIRED", lines + ["No breakout before your last entry time, %s." % limits["last_entry"]], None
        return "WAITING", lines + ["A 5-minute candle must CLOSE above %s." % price(high)], None
    close, when = bars[slot][3], market.slot_time(slot + 1).strftime("%H:%M")
    usual = sum(bars[s][4] for s in range(market.RANGE_SLOTS)) / market.RANGE_SLOTS
    lines.append("The candle that ended at %s closed at %s, above the range." % (when, price(close)))
    if usual and bars[slot][4]:
        lines.append("Its volume was %.1f times the average opening candle." % (bars[slot][4] / usual))
    if clock.now.time() > nse.hhmm(limits["last_entry"], "last_entry"):
        return "EXPIRED", lines + ["It is past your last entry time, %s." % limits["last_entry"]], None
    if last - slot >= 6:
        lines.append("That was %d minutes ago, so the price may have moved away from this entry." % ((last - slot) * 5))
    if any(bars[s][3] <= (high + low) / 2 for s in bars if s > slot):
        return "EXPIRED", lines + ["Since then it has closed back at or below the middle of the range."], None
    entry = nse.to_tick(nse.num(close), nse.tick_for(nse.num(close)))
    return "TRIGGERED", lines, {"symbol": symbol, "entry": str(entry), "time": when, "date": clock.date,
                                "practice": clock.practice, "range_high": str(high), "range_low": str(low)}


def compare_with_nse(symbol, clock, lines):
    """Live only: warn when Yahoo's candles and NSE's own quote disagree."""
    try:
        q = market.quote(symbol, clock)
    except nse.Refused:
        return lines + ["NSE's live quote was not available to compare."]
    if q["today"]:
        lines = lines + ["NSE's quote at %s: %s." % (q["time"][11:], nse.rupees(nse.num(q["price"])))]
    return lines


def main(argv):
    ap = argparse.ArgumentParser(description="Has the stock broken its opening range?")
    ap.add_argument("symbol")
    ap.add_argument("--watch", action="store_true", help="keep checking until it triggers or expires")
    ap.add_argument("--every", type=int, default=60, help="seconds between checks")
    market.add_clock_options(ap)
    a = ap.parse_args(argv)
    symbol, limits = nse.symbol_of(a.symbol), nse.limits()[0]
    if a.watch and (a.practice or a.date):
        raise nse.Refused("Watching works in the live market only. In practice, change --at instead.")
    while True:
        clock = market.clock_from(a)
        why = nse.closed_reason(clock.now.date())
        if why:
            raise nse.Refused("The NSE is closed today (%s). Use practice mode, or replay a past day." % why)
        state, lines, entry = check(symbol, clock, limits)
        if a.watch and state == "WAITING":
            print("%s waiting" % clock.now.strftime("%H:%M"), flush=True)
            time.sleep(max(30, a.every))
            continue
        break
    if not clock.practice and not clock.replay:
        lines = compare_with_nse(symbol, clock, lines)
    print("%s: %s (%s)" % (state, symbol, clock.label()))
    for line in lines:
        print("  " + line)
    if entry and not clock.replay:
        nse.save("entry.json", entry)
        print("Next: set the stop and target with nse-exit, before buying.")
    print("Triggered means the rule was met. It does not mean the trade will work. " + nse.EDUCATION)


if __name__ == "__main__":
    nse.run(main)
