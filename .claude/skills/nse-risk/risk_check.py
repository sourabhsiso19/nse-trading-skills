"""nse-risk: PASS or BLOCK, with reasons. Never places an order.

    python3 risk_check.py                       # checks my-trades/order.json (from nse-budget)
    python3 risk_check.py --symbol ABC --entry 802 --stop 795 --target 816 --qty 72 [--practice]
    python3 risk_check.py taken                 # log the order that just passed as taken
    python3 risk_check.py closed ABC [--practice]
    python3 risk_check.py today [--practice]
    python3 risk_check.py reset-practice
"""
import argparse
import os
from decimal import Decimal

import nse_rules as nse


def check(o, limits, clock, trades=(), nse_list=None):
    """[(ok, name, detail)], [things that were not checked]. ok is True or False."""
    rows, unchecked = [], []

    def row(ok, name, detail):
        rows.append((bool(ok), name, detail))

    symbol, entry = nse.symbol_of(o["symbol"]), nse.positive(o["entry"], "Entry")
    stop = nse.positive(o["stop"], "Stop") if o.get("stop") else None
    target = nse.positive(o["target"], "Target") if o.get("target") else None
    qty = nse.num(o["qty"], "Quantity")
    if qty <= 0 or qty != qty.to_integral_value():
        raise nse.Refused("Quantity must be a whole number of shares, 1 or more.")
    qty, now = int(qty), clock.now.time()

    # when
    why = nse.closed_reason(clock.now.date())
    first, last = nse.hhmm(limits["first_entry"], "first_entry"), nse.hhmm(limits["last_entry"], "last_entry")
    if why:
        row(False, "Market day", "the NSE is closed today: %s" % why)
    else:
        row(True, "Market day", "NSE trading day")
        row(first <= now <= last, "Entry time", "%s, your window is %s to %s"
            % (now.strftime("%H:%M"), limits["first_entry"], limits["last_entry"]))
    if o.get("date") and o["date"] != clock.date:
        row(False, "Fresh plan", "this order was planned for %s, make a new plan" % o["date"])

    # what
    row(o.get("side", "buy") == "buy", "Long only", "buy" if o.get("side", "buy") == "buy" else "short selling is not allowed")
    row(o.get("type", "limit") == "limit", "Limit order", "%s order" % o.get("type", "limit"))
    blocked = {str(s).upper() for s in limits["blocked_symbols"]}
    if symbol in blocked:
        row(False, "Blocked list", "%s is on your own blocked list" % symbol)
    listed = None
    if nse_list and nse_list["downloaded"] == dt_today():
        listed = nse_list["stocks"].get(symbol)
        if listed is None and clock.practice:
            unchecked.append("%s is not on NSE's list. Fine for a made-up practice stock." % symbol)
        elif listed is None:
            row(False, "NSE list", "%s is not on NSE's list" % symbol)
        else:
            intraday = listed["series"] == "EQ"
            row(intraday, "Series", "EQ" if intraday else
                "%s series: delivery only or special lots, not for intraday" % listed["series"])
            if listed["remark"]:
                row(False, "Surveillance", listed["remark"])
    else:
        unchecked.append("Trade-to-trade series and surveillance: no NSE list from today. "
                         "Run nse_rules.py update-list, or check in your broker's app.")
    tick = nse.num(o.get("tick") or nse.tick_for(entry))
    wrong = [nse.rupees(x) for x in (entry, stop, target) if x is not None and nse.to_tick(x, tick) != x]
    row(not wrong, "Tick size", "%s is not a multiple of %s" % (", ".join(wrong), nse.rupees(tick)) if wrong
        else "all prices are multiples of %s" % nse.rupees(tick))
    band = o.get("band")
    if not band and listed and listed["band"].isdigit():
        band = listed["band"]
    if band and o.get("prev_close"):
        floor, ceiling = nse.band_limits(o["prev_close"], band, tick)
        ok = floor <= entry <= ceiling and (stop is None or stop > floor) and (target is None or target <= ceiling)
        row(ok, "Price band", "today's band is %s to %s" % (nse.rupees(floor), nse.rupees(ceiling)))
    else:
        unchecked.append("Price band: needs yesterday's close and the band %.")

    # how much
    loss = None
    if stop is None:
        row(False, "Stop-loss", "no stop-loss, so the loss has no limit")
    elif stop >= entry:
        row(False, "Stop-loss", "%s is not below the entry" % nse.rupees(stop))
    else:
        row(True, "Stop-loss", nse.rupees(stop))
        cost = nse.charges(entry, stop, qty, limits)
        loss = (entry - stop) * qty + cost
        most = nse.num(limits["max_loss_per_trade"])
        row(loss <= most, "Loss per trade", "%d x %s + %s charges = %s, your limit is %s"
            % (qty, nse.rupees(entry - stop), nse.rupees(cost), nse.rupees(loss), nse.rupees(most)))
        if target is None:
            row(False, "Reward:risk", "no target")
        elif target <= entry:
            row(False, "Reward:risk", "the target is not above the entry")
        else:
            ratio, least = (target - entry) / (entry - stop), nse.num(limits["min_reward_risk"])
            row(ratio >= least, "Reward:risk", "%s, your minimum is %s" % (round(ratio, 2), least))
        used = sum((nse.num(t["loss_at_stop"]) for t in trades), Decimal(0))
        day = nse.num(limits["max_loss_per_day"])
        row(used + loss <= day, "Loss per day", "%s planned earlier + %s now = %s, your limit is %s"
            % (nse.rupees(used), nse.rupees(loss), nse.rupees(used + loss), nse.rupees(day)))
    row(len(trades) < nse.num(limits["max_trades_per_day"]), "Trades per day", "this would be trade %d of %s"
        % (len(trades) + 1, limits["max_trades_per_day"]))
    if any(t["symbol"] == symbol and t["open"] for t in trades):
        row(False, "Duplicate", "you already have an open %s trade today" % symbol)
    value, capital = entry * qty, nse.num(limits["capital"])
    cap = min(capital * nse.num(limits["max_position_pct"]) / 100, nse.num(limits["max_order_value"]))
    row(value <= cap, "Order value", "%s, your limit is %s" % (nse.rupees(value), nse.rupees(cap)))
    in_use = sum((nse.num(t["entry"]) * t["qty"] for t in trades if t["open"]), Decimal(0))
    free = capital * (100 - nse.num(limits["cash_buffer_pct"])) / 100 - in_use
    row(value <= free, "Cash", "needs %s, %s is free after your buffer and open trades. No margin is used"
        % (nse.rupees(value), nse.rupees(free)))
    return rows, unchecked, loss


def dt_today():
    return nse.dt.datetime.now(nse.IST).date().isoformat()


KEYS = ("symbol", "entry", "stop", "target", "qty", "side", "type")


def run_check(argv):
    ap = argparse.ArgumentParser(description="Check one order against your limits.")
    for k in ("symbol", "entry", "stop", "target", "qty", "prev-close", "band", "tick"):
        ap.add_argument("--" + k)
    ap.add_argument("--side", default="buy", choices=["buy", "sell"])
    ap.add_argument("--type", default="limit", choices=["limit", "market"])
    ap.add_argument("--practice", action="store_true")
    a = ap.parse_args(argv)
    limits, example = nse.limits()
    if a.symbol or a.entry or a.qty:
        if not (a.symbol and a.entry and a.qty):
            raise nse.Refused("Give at least the symbol, entry and quantity.")
        o = {k: getattr(a, k) for k in KEYS + ("prev_close", "band", "tick")}
        practice = a.practice
    else:
        o = nse.load("order.json")
        if not o:
            raise nse.Refused("There is no order to check. Run nse-budget first, or give the order's numbers.")
        practice = o["practice"] or a.practice
    clock = nse.Clock(practice=practice)
    trades = nse.trades_on(clock)
    rows, unchecked, loss = check(o, limits, clock, trades, nse.load("nse-list.json"))
    failed = [r for r in rows if not r[0]]
    verdict = "BLOCK" if failed else "PASS"
    nse.save("verdict.json", {"verdict": verdict, "date": clock.date, "practice": practice,
                              "order": {k: o.get(k) for k in KEYS}, "loss_at_stop": loss and str(loss)})
    print("%s: %s %s %s at %s (%s)" % (verdict, o.get("side", "buy"), o["qty"], nse.symbol_of(o["symbol"]),
                                      nse.rupees(nse.num(o["entry"])), clock.label()))
    for ok, name, detail in rows:
        print("  %s %-15s %s" % ("ok   " if ok else "BLOCK", name, detail))
    for u in unchecked:
        print("  NOT CHECKED: " + u)
    if nse.limits_note(example):
        print("  Note: " + nse.limits_note(example))
    if failed:
        print("Do not place this order. Fix the reasons above or skip the trade.")
    else:
        print("The order is inside your limits. That is not a view on whether the trade is good.")
    print("These limits are for new trades. Never let them delay closing a position. " + nse.EDUCATION)
    return 1 if failed else 0


def main(argv):
    if argv[:1] == ["taken"]:
        v = nse.load("verdict.json")
        if not v or v["verdict"] != "PASS":
            raise nse.Refused("The last check was not a PASS, so there is nothing to log.")
        clock = nse.Clock(practice=v["practice"])
        if v["date"] != clock.date:
            raise nse.Refused("That PASS was for %s. Check the order again." % v["date"])
        o, log = v["order"], nse.load(nse.log_name(clock), [])
        log.append({"date": clock.date, "symbol": nse.symbol_of(o["symbol"]), "entry": str(nse.num(o["entry"])),
                    "qty": int(nse.num(o["qty"])), "loss_at_stop": v["loss_at_stop"], "open": True})
        nse.save(nse.log_name(clock), log)
        nse.save("verdict.json", None)
        print("Logged%s: %s x %s. No order was placed by this tool." % (" (practice)" if clock.practice else "",
                                                                         o["qty"], log[-1]["symbol"]))
        return 0
    if argv[:1] in (["closed"], ["today"]):
        ap = argparse.ArgumentParser()
        if argv[0] == "closed":
            ap.add_argument("symbol")
        ap.add_argument("--practice", action="store_true")
        a = ap.parse_args(argv[1:])
        clock = nse.Clock(practice=a.practice)
        if argv[0] == "closed":
            symbol, log = nse.symbol_of(a.symbol), nse.load(nse.log_name(clock), [])
            match = [t for t in log if t["date"] == clock.date and t["symbol"] == symbol and t["open"]]
            if not match:
                raise nse.Refused("There is no open %s trade in today's log." % symbol)
            match[0]["open"] = False
            nse.save(nse.log_name(clock), log)
        trades, (limits, _) = nse.trades_on(clock), nse.limits()
        print("TODAY (%s): %d of %s trades, %s of %s daily loss planned" % (
            clock.label(), len(trades), limits["max_trades_per_day"],
            nse.rupees(sum((nse.num(t["loss_at_stop"]) for t in trades), Decimal(0))),
            nse.rupees(limits["max_loss_per_day"])))
        for t in trades:
            print("  %s: %d at %s, %s" % (t["symbol"], t["qty"], nse.rupees(nse.num(t["entry"])),
                                          "open" if t["open"] else "closed"))
        return 0
    if argv == ["reset-practice"]:
        if os.path.exists(nse.path("log-practice.json")):
            os.remove(nse.path("log-practice.json"))
        print("The practice log is empty.")
        return 0
    return run_check(argv)


if __name__ == "__main__":
    nse.run(main)
