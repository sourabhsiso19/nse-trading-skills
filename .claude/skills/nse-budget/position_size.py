"""nse-budget: how many shares fit your limits, with charges counted in the loss.

    python3 position_size.py                    # sizes my-trades/plan.json (from nse-exit)
    python3 position_size.py --entry 802 --stop 795 --target 816 --symbol ABC
    python3 position_size.py limits --capital 100000 --per-trade 500 --per-day 1500
"""
import argparse
from decimal import Decimal, ROUND_FLOOR

import nse_rules as nse


def whole(x):
    return max(0, int(Decimal(x).to_integral_value(ROUND_FLOOR)))


def loss_at_stop(entry, stop, qty, limits):
    """(price loss, charges, total) if the stop fills exactly at its price."""
    price_loss, cost = (entry - stop) * qty, nse.charges(entry, stop, qty, limits)
    return price_loss, cost, price_loss + cost


def size(entry, stop, limits, in_use=Decimal(0)):
    """The four limits as [(name, sum, shares)] and the quantity before charges."""
    capital, risk = nse.num(limits["capital"]), entry - stop
    most = nse.num(limits["max_loss_per_trade"])
    before = whole(most / risk)
    by_loss, high = 0, before                       # largest quantity whose loss with charges fits
    while by_loss < high:
        mid = (by_loss + high + 1) // 2
        if loss_at_stop(entry, stop, mid, limits)[2] <= most:
            by_loss = mid
        else:
            high = mid - 1
    position = capital * nse.num(limits["max_position_pct"]) / 100
    order = nse.num(limits["max_order_value"])
    cash = capital * (100 - nse.num(limits["cash_buffer_pct"])) / 100 - in_use
    cash_text = "%s after your cash buffer" % nse.rupees(cash + in_use)
    if in_use:
        cash_text += " and %s in open trades" % nse.rupees(in_use)
    return [
        ("Maximum loss", "%s at the stop, charges included" % nse.rupees(most), by_loss),
        ("Biggest position", "%s%% of capital = %s" % (limits["max_position_pct"], nse.rupees(position)),
         whole(position / entry)),
        ("Biggest order", nse.rupees(order), whole(order / entry)),
        ("Cash available", cash_text, whole(cash / entry)),
    ], before


def set_limits(argv):
    ap = argparse.ArgumentParser(prog="position_size.py limits")
    names = {"capital": "capital", "per_trade": "max_loss_per_trade", "per_day": "max_loss_per_day",
             "trades": "max_trades_per_day", "min_reward_risk": "min_reward_risk", "first_entry": "first_entry",
             "last_entry": "last_entry", "out_by": "out_by"}
    for flag in names:
        ap.add_argument("--" + flag.replace("_", "-"))
    a = vars(ap.parse_args(argv))
    current, _ = nse.limits()
    for flag, key in names.items():
        if a[flag] is None:
            continue
        if ":" in a[flag] or key in ("first_entry", "last_entry", "out_by"):
            current[key] = a[flag]
        else:
            v = nse.positive(a[flag], key)
            current[key] = int(v) if v == v.to_integral_value() else float(v)
    if a["capital"] is not None:
        current["max_order_value"] = int(nse.num(current["capital"]) * 80 / 100)
    nse.save("limits.json", nse.check_limits(current))
    print("YOUR LIMITS (saved in my-trades/limits.json)")
    for k, v in current.items():
        print("  %-20s %s" % (k, v if v != [] else "none"))


def main(argv):
    if argv[:1] == ["limits"]:
        return set_limits(argv[1:])
    ap = argparse.ArgumentParser(description="Work out how many shares fit your limits.")
    ap.add_argument("--symbol")
    ap.add_argument("--entry")
    ap.add_argument("--stop")
    ap.add_argument("--target")
    ap.add_argument("--practice", action="store_true")
    a = ap.parse_args(argv)
    limits, example = nse.limits()
    typed = [a.symbol, a.entry, a.stop, a.target]
    if any(typed):
        if not all(typed):
            raise nse.Refused("Give the symbol, entry, stop and target together, or run nse-exit first.")
        clock = nse.Clock(practice=a.practice)
        entry, stop, target = (nse.positive(getattr(a, k), k.title()) for k in ("entry", "stop", "target"))
        p = {"symbol": nse.symbol_of(a.symbol), "entry": str(entry), "stop": str(stop), "target": str(target),
             "date": clock.date, "practice": clock.practice}
    else:
        p = nse.load("plan.json")
        if p is None:
            raise nse.Refused("There is no plan yet. Run nse-exit first, or give the symbol, entry, stop and target.")
        clock = nse.Clock(practice=a.practice or p["practice"])
        if p["practice"] != clock.practice or p["date"] != clock.date:
            raise nse.Refused("The saved plan is for %s%s. Make a new plan with nse-exit."
                              % (p["date"], " (practice)" if p["practice"] else ""))
        entry, stop, target = (nse.num(p[k]) for k in ("entry", "stop", "target"))
    if not stop < entry < target:
        raise nse.Refused("For a buy, the stop must be below the entry and the target above it.")

    rows, before = size(entry, stop, limits, nse.cash_in_use(clock))
    name, _, qty = min(rows, key=lambda r: r[2])
    print("POSITION SIZE: %s (%s)" % (p["symbol"], clock.label()))
    print("  Entry %s, stop %s, target %s: risk %s a share"
          % (nse.rupees(entry), nse.rupees(stop), nse.rupees(target), nse.rupees(entry - stop)))
    for n, how, shares in rows:
        print("  %-17s %5d shares  %s%s" % (n, shares, how, "   <- decides" if n == name else ""))
    if qty < 1:
        nse.save("order.json", None)
        raise nse.Refused("Not even one share fits your limits (%s). Skip this trade." % name.lower())
    price_loss, cost, total = loss_at_stop(entry, stop, qty, limits)
    gain_cost = nse.charges(entry, target, qty, limits)
    nse.save("order.json", dict(p, side="buy", type="limit", qty=qty))
    print("QUANTITY: %d shares, worth %s" % (qty, nse.rupees(entry * qty)))
    print("  If the stop fills:   lose %s + about %s charges = %s"
          % (nse.rupees(price_loss), nse.rupees(cost), nse.rupees(total)))
    print("  If the target fills: gain %s - about %s charges = %s"
          % (nse.rupees((target - entry) * qty), nse.rupees(gain_cost),
             nse.rupees((target - entry) * qty - gain_cost)))
    if name == "Maximum loss" and before > qty:
        extra = loss_at_stop(entry, stop, before, limits)
        print("  Without charges it would be %d shares, but the real loss would then be about %s."
              % (before, nse.rupees(extra[2])))
    if nse.limits_note(example):
        print("  Note: " + nse.limits_note(example))
    print("Next: check it with nse-risk. " + nse.EDUCATION)


if __name__ == "__main__":
    nse.run(main)
