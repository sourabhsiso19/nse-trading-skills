"""nse-bigmoney: large bulk and block deals, by name, from NSE's daily files.

    python3 deals.py                              # the latest day's biggest net buys and sells
    python3 deals.py --who "goldman"              # one buyer or seller
    python3 deals.py --stock DMART
    python3 deals.py --practice

NSE's file holds one day. Each run adds it to my-trades/deals.json, so your own history grows.
"""
import argparse
import datetime as dt

import nse_market as market
import nse_rules as nse

CRORE = 1e7
PRACTICE = (("bulk", "ABC", "RIVERSTONE FUND", "BUY", 900000, 798.0), ("bulk", "ABC", "HILLTOP TRADERS", "SELL", 610000, 797.5),
            ("block", "PEACOCK", "RIVERSTONE FUND", "BUY", 210000, 2215.0), ("block", "NEEM", "RIVERSTONE FUND", "SELL", 4200000, 98.5),
            ("bulk", "KESAR", "QUICKSTEP SECURITIES", "BUY", 1500000, 238.1),
            ("bulk", "KESAR", "QUICKSTEP SECURITIES", "SELL", 1500000, 238.4))


def read(rows, kind):
    out = []
    for r in rows:
        try:
            day = dt.datetime.strptime(r["Date"].strip().title(), "%d-%b-%Y").date().isoformat()
            out.append({"kind": kind, "date": day, "symbol": r["Symbol"].strip(),
                        "who": " ".join(r["Client Name"].split()), "side": r["Buy/Sell"].strip().upper(),
                        "qty": int(r["Quantity Traded"].replace(",", "")),
                        "price": float(r["Trade Price / Wght. Avg. Price"].replace(",", ""))})
        except (KeyError, ValueError, AttributeError):
            continue                                    # "NO RECORDS" and blank lines
    return out


def net(deals):
    """One line per buyer and stock and day: [(net rupees, gross rupees, deal details)]."""
    groups = {}
    for d in deals:
        g = groups.setdefault((d["date"], d["who"], d["symbol"]), {"BUY": 0.0, "SELL": 0.0, "kinds": set()})
        g[d["side"]] = g.get(d["side"], 0.0) + d["qty"] * d["price"]
        g["kinds"].add(d["kind"])
    return [(g["BUY"] - g["SELL"], g["BUY"] + g["SELL"], k, "+".join(sorted(g["kinds"]))) for k, g in groups.items()]


def related(deals):
    """Stocks where names that start with the same word swapped the same quantity: usually one group moving shares."""
    sold = {(d["date"], d["symbol"], d["qty"], d["who"].split()[0]): d["who"] for d in deals if d["side"] == "SELL"}
    return sorted({"%s (%s)" % (d["symbol"], d["who"].split()[0]) for d in deals if d["side"] == "BUY" and d["who"] !=
                   sold.get((d["date"], d["symbol"], d["qty"], d["who"].split()[0]), d["who"])})


def crore(x):
    return nse.rupees(nse.num(round(abs(x) / CRORE, 1))) + " cr"


def main(argv):
    ap = argparse.ArgumentParser(description="Who made the large trades?")
    ap.add_argument("--who", help="part of a buyer's or seller's name")
    ap.add_argument("--stock")
    ap.add_argument("--show", type=int, default=8)
    ap.add_argument("--practice", action="store_true")
    a = ap.parse_args(argv)
    if a.practice:
        clock = nse.Clock(practice=True)
        deals = [dict(zip(("kind", "symbol", "who", "side", "qty", "price"), p), date=clock.date) for p in PRACTICE]
        print("BIG MONEY (PRACTICE MODE, invented deals)")
    else:
        fresh = read(market.archive_rows("equities/bulk.csv"), "bulk") + read(
            market.archive_rows("equities/block.csv"), "block")
        old = nse.load("deals.json", [])
        days = {(d["kind"], d["date"]) for d in fresh}
        deals = [d for d in old if (d["kind"], d["date"]) not in days] + fresh
        nse.save("deals.json", deals)
        if not deals:
            raise nse.Refused("NSE's files list no bulk or block deals.")
        print("BIG MONEY: deals from %s to %s, NSE bulk and block files" % (
            min(d["date"] for d in deals), max(d["date"] for d in deals)))
    filtered = bool(a.who or a.stock)
    if a.who:
        deals = [d for d in deals if a.who.lower() in d["who"].lower()]
    if a.stock:
        symbol = nse.symbol_of(a.stock)
        deals = [d for d in deals if d["symbol"] == symbol]
    if not filtered:
        latest = max(d["date"] for d in deals)
        deals = [d for d in deals if d["date"] == latest]
    if not deals:
        print("  Nothing found. Only large deals are listed, and only for the days above.")
    rows = net(deals)
    churn = [r for r in rows if abs(r[0]) < 0.1 * r[1]]
    rows = [r for r in rows if r not in churn]
    for title, chosen in (("Net buyers", sorted((r for r in rows if r[0] > 0), reverse=True)),
                          ("Net sellers", sorted(r for r in rows if r[0] < 0))):
        if chosen:
            print("  %s:" % title)
        for value, _, (day, who, symbol), kinds in chosen[:a.show]:
            print("    %-11s %12s  %s (%s, %s)" % (symbol, crore(value), who, kinds, day))
        if len(chosen) > a.show:
            print("    ... and %d more." % (len(chosen) - a.show))
    if churn:
        print("  Left out %d where the same name bought and sold about the same amount that day." % len(churn))
    moved = related(deals)
    if moved:
        print("  Buyer and seller names start the same and the quantity matches, so this may be one group moving "
              "its own shares: %s." % ", ".join(moved))
    print("These deals are already done, and the reason is not disclosed. A big buyer is not a reason to copy. "
          + nse.EDUCATION)


if __name__ == "__main__":
    nse.run(main)
