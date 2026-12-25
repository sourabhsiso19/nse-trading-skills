"""nse-scanner: which charts match a fixed rule. A match is not a reason to buy.

    python3 scan.py daily  [--list active|nifty50|nifty500|"INFY,TCS"]   # daily candles, from NSE
    python3 scan.py near-high [--list ...] [--within 0.5]                # live quotes, from NSE
    python3 scan.py orb    [--list ...] [--date 2026-11-12 --at 10:15]   # 5-minute candles, from Yahoo
    add --practice to scan eight made-up stocks
"""
import argparse

import nse_market as market
import nse_rules as nse


def rsi(closes, n=14):
    """Wilder's RSI of the last close, or None with too little history."""
    if len(closes) < n + 1:
        return None
    moves = [b - a for a, b in zip(closes, closes[1:])]
    up, down = sum(max(m, 0) for m in moves[:n]) / n, sum(max(-m, 0) for m in moves[:n]) / n
    for m in moves[n:]:
        up, down = (up * (n - 1) + max(m, 0)) / n, (down * (n - 1) + max(-m, 0)) / n
    return 100.0 if down == 0 else 100 - 100 / (1 + up / down)


def setups(rows):
    """Names of the daily rules that the last completed day matches."""
    closes, highs, lows = [r[4] for r in rows], [r[2] for r in rows], [r[3] for r in rows]
    found = []
    if len(rows) >= 21 and closes[-1] > max(highs[-21:-1]):
        found.append("20-day breakout")
    if len(rows) >= 16 and closes[-6] / closes[-16] > 1.10 and max(highs[-5:]) / min(lows[-5:]) < 1.05:
        found.append("bull flag")
    if len(rows) >= 21:
        now, before = sum(closes[-20:]) / 20, sum(closes[-21:-1]) / 20
        if closes[-1] > now and closes[-2] <= before:
            found.append("back above 20-day average")
    today, yesterday = rsi(closes), rsi(closes[:-1])
    if today is not None and today < 30:
        found.append("oversold (RSI %.1f)" % today)
    if yesterday is not None and yesterday < 30 and closes[-1] > closes[-2]:
        found.append("oversold bounce")
    return found


def price(x):
    return nse.rupees(nse.num(x))


def scan_daily(symbols, clock):
    data, bad = market.many(lambda s: market.daily(s, clock), symbols)
    hits, last = [], ""
    for s, rows in data.items():
        if len(rows) < 21:
            bad[s] = "fewer than 21 days of history"
            continue
        last = max(last, rows[-1][0])
        found = setups(rows)
        if found:
            hits.append((rows[-1][4] * rows[-1][5], s, "%-11s %11s  %s" % (s, price(rows[-1][4]), ", ".join(found))))
    return sorted(hits, reverse=True), bad, "daily candles up to %s" % last


def scan_near_high(symbols, clock, within):
    data, bad = market.many(lambda s: market.quote(s, clock), symbols)
    hits, stamp = [], ""
    for s, q in data.items():
        stamp = max(stamp, q["time"])
        gap = (q["high"] / q["price"] - 1) * 100 if q["price"] else 99
        if gap <= within and q["price"] > q["prev_close"]:
            hits.append((-gap, s, "%-11s %11s  %.2f%% below its day high %s, up %.1f%% on the day"
                         % (s, price(q["price"]), gap, price(q["high"]), (q["price"] / q["prev_close"] - 1) * 100)))
    return sorted(hits, reverse=True), bad, "quotes as of %s IST" % stamp


def scan_orb(symbols, clock, limits):
    if market.slots_done(clock.now) <= market.RANGE_SLOTS and not nse.closed_reason(clock.now.date()):
        raise nse.Refused("The opening range runs from 09:15 to 09:30. Scan again after 09:35.")
    data, bad = market.many(lambda s: market.candles(s, clock).get(clock.date, {}), symbols)
    hits = []
    for s, bars in data.items():
        found = market.breakout(bars, limits)
        if not found:
            bad[s] = "no complete opening range"
        elif found[0] is not None:
            slot, high, low = found
            hits.append((-slot, s, "%-11s closed at %s at %s, above its range %s to %s. Now %s" % (
                s, price(bars[slot][3]), market.slot_time(slot + 1).strftime("%H:%M"), price(low), price(high),
                price(bars[max(bars)][3]))))
    return sorted(hits, reverse=True), bad, "5-minute candles"


def main(argv):
    ap = argparse.ArgumentParser(description="Find charts that match a rule.")
    ap.add_argument("scan", choices=["daily", "near-high", "orb"])
    ap.add_argument("--list", default="active", help="active, nifty50, nifty500, or symbols")
    ap.add_argument("--within", type=float, default=0.5, help="near-high: %% below the day high")
    ap.add_argument("--show", type=int, default=15)
    market.add_clock_options(ap)
    a = ap.parse_args(argv)
    clock = market.clock_from(a)
    limits, _ = nse.limits()
    why = nse.closed_reason(clock.now.date())
    if a.scan != "daily" and why:
        raise nse.Refused("The NSE is closed today (%s). Use practice mode, or replay a past day with --date." % why)
    if a.scan == "near-high" and clock.replay:
        raise nse.Refused("Live quotes cannot be replayed. Use the daily or orb scan for a past date.")
    symbols = market.stock_list(a.list, clock)
    if a.scan == "daily":
        hits, bad, source = scan_daily(symbols, clock)
    elif a.scan == "near-high":
        hits, bad, source = scan_near_high(symbols, clock, a.within)
    else:
        hits, bad, source = scan_orb(symbols, clock, limits)
    usable = len(symbols) - len(bad)
    print("SCAN: %s (%s)" % (a.scan, clock.label()))
    print("  %d of %d stocks matched, from %s." % (len(hits), usable, source))
    for _, _, text in hits[:a.show]:
        print("  " + text)
    if len(hits) > a.show:
        print("  ... and %d more. Add --show %d to see all." % (len(hits) - a.show, len(hits)))
    if bad:
        print("  Skipped %d: %s" % (len(bad), "; ".join("%s (%s)" % x for x in list(bad.items())[:3])))
    nse.save("watchlist.json", {"date": clock.date, "practice": clock.practice, "scan": a.scan,
                                "symbols": [h[1] for h in hits]})
    print("A match only means the chart fits the rule. It is not a buy call. " + nse.EDUCATION)


if __name__ == "__main__":
    nse.run(main)
