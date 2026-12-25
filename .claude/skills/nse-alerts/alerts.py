"""nse-alerts: rings when a price or a time is reached. Never places an order.

    python3 alerts.py from-plan                     # stop, target and out-by time of my-trades/plan.json
    python3 alerts.py add RELIANCE above 1250       # or below 1200
    python3 alerts.py add time 14:55 "Three minutes to go"
    python3 alerts.py check                         # look once
    python3 alerts.py watch                         # look every minute, with a sound, until all have rung
    python3 alerts.py list | clear
    add --practice (and --at 11:20) for made-up stocks

Phone alerts are optional: set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID as environment variables.
"""
import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request

import nse_market as market
import nse_rules as nse


def file_name(clock):
    return "alerts-practice.json" if clock.practice else "alerts.json"


def make(kind, clock, symbol=None, level=None, at=None, note="", quote=None):
    """The day's high and low so far are kept, so a spike between two checks is still noticed."""
    return {"kind": kind, "symbol": symbol, "level": level, "at": at, "note": note, "date": clock.date,
            "high": quote and quote["high"], "low": quote and quote["low"], "rang": None}


def hit(alert, clock, quote):
    """The reason this alert rings now, or None."""
    if alert["kind"] == "time":
        return "it is %s" % clock.now.strftime("%H:%M") if clock.now.strftime("%H:%M") >= alert["at"] else None
    if not quote or not quote["today"]:
        return None
    level, now = float(alert["level"]), nse.rupees(nse.num(quote["price"]))
    if alert["kind"] == "above":
        if quote["price"] >= level:
            return "price is %s" % now
        if quote["high"] >= level > (alert["high"] or quote["high"]):
            return "it touched %s and is now %s" % (nse.rupees(nse.num(quote["high"])), now)
    else:
        if quote["price"] <= level:
            return "price is %s" % now
        if quote["low"] <= level < (alert["low"] or quote["low"]):
            return "it touched %s and is now %s" % (nse.rupees(nse.num(quote["low"])), now)
    return None


def describe(a):
    text = "at %s" % a["at"] if a["kind"] == "time" else "%s %s %s" % (
        a["symbol"], a["kind"], nse.rupees(nse.num(a["level"])))
    return text + (" (%s)" % a["note"] if a["note"] else "")


def sound():
    try:
        if sys.platform == "darwin":
            subprocess.run(["afplay", "/System/Library/Sounds/Glass.aiff"], timeout=10, check=False)
        elif sys.platform == "win32":
            import winsound
            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        else:
            print("\a", end="", flush=True)
    except (OSError, subprocess.SubprocessError, RuntimeError):
        pass


def phone(text):
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        return
    req = urllib.request.Request("https://api.telegram.org/bot%s/sendMessage" % token,
                                 json.dumps({"chat_id": chat, "text": text}).encode(),
                                 {"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=15).close()
    except (OSError, ValueError):
        print("  The phone message could not be sent.")     # never print the address: it holds the token


def check(clock, quiet=False):
    """Ring what has been reached. Returns the number of today's alerts still waiting."""
    alerts = nse.load(file_name(clock), [])
    todays = [a for a in alerts if a["date"] == clock.date and not a["rang"]]
    symbols = sorted({a["symbol"] for a in todays if a["kind"] != "time"})
    quotes, bad = market.many(lambda s: market.quote(s, clock), symbols) if symbols else ({}, {})
    waiting = 0
    for a in todays:
        why = hit(a, clock, quotes.get(a["symbol"]))
        if why:
            a["rang"] = clock.now.strftime("%H:%M")
            text = "ALERT: %s. Now %s." % (describe(a), why)
            print(text, flush=True)
            sound()
            phone(text + (" (practice)" if clock.practice else ""))
        else:
            waiting += 1
    nse.save(file_name(clock), alerts)
    if not quiet:
        for s, q in quotes.items():
            print("  %s %s at %s%s" % (s, nse.rupees(nse.num(q["price"])), q["time"],
                                       "" if q["today"] else ". No price from today yet"))
        print("  %d alert%s still waiting." % (waiting, "" if waiting == 1 else "s"))
    for s, why in bad.items():
        print("  %s not checked: %s" % (s, why))
    return waiting


def main(argv):
    ap = argparse.ArgumentParser(description="Price and time alerts.")
    ap.add_argument("action", choices=["from-plan", "add", "check", "watch", "list", "clear"])
    ap.add_argument("what", nargs="*")
    ap.add_argument("--every", type=int, default=60, help="seconds between checks when watching")
    market.add_clock_options(ap, replay=False)
    a = ap.parse_args(argv)
    if a.action == "from-plan":
        plan = nse.load("plan.json")
        if not plan:
            raise nse.Refused("There is no plan yet. Run nse-exit first.")
        a.practice = plan["practice"]
    clock = market.clock_from(a)
    alerts = nse.load(file_name(clock), [])
    if a.action == "from-plan":
        if plan["date"] != clock.date:
            raise nse.Refused("The saved plan is for %s. Make a new plan with nse-exit." % plan["date"])
        try:
            q = market.quote(plan["symbol"], clock)
            q = q if q["today"] else None
        except nse.Refused:
            q = None
        new = [make("below", clock, plan["symbol"], plan["stop"], note="stop-loss", quote=q),
               make("above", clock, plan["symbol"], plan["target"], note="target", quote=q),
               make("time", clock, at=plan["out_by"], note="close %s now if it is still open" % plan["symbol"])]
        alerts = [x for x in alerts if x["date"] != clock.date or x["note"] not in {n["note"] for n in new}] + new
        nse.save(file_name(clock), alerts)
    elif a.action == "add":
        if len(a.what) >= 2 and a.what[0].lower() == "time":
            new = [make("time", clock, at=nse.hhmm(a.what[1], "The alert time").strftime("%H:%M"),
                        note=" ".join(a.what[2:]))]
        elif len(a.what) == 3 and a.what[1].lower() in ("above", "below"):
            symbol, level = nse.symbol_of(a.what[0]), nse.positive(a.what[2], "The alert price")
            q = market.quote(symbol, clock)
            new = [make(a.what[1].lower(), clock, symbol, str(level), quote=q if q["today"] else None)]
        else:
            raise nse.Refused("Use: add SYMBOL above 1250, add SYMBOL below 1200, or add time 14:55 \"note\".")
        nse.save(file_name(clock), alerts + new)
    elif a.action == "clear":
        nse.save(file_name(clock), [])
        print("All %salerts are cleared." % ("practice " if clock.practice else ""))
        return 0
    elif a.action == "list":
        new = [x for x in alerts if x["date"] == clock.date]
    print("ALERTS (%s)" % clock.label())
    if a.action in ("from-plan", "add", "list"):
        for x in new:
            print("  %s  %s" % ("rang %s" % x["rang"] if x["rang"] else "set       ", describe(x)))
        if not new:
            print("  No alerts for today.")
        print("They are only checked when you run check or watch.")
        return 0
    if a.action == "check":
        check(clock)
        return 0
    if a.practice:
        raise nse.Refused("Watching works in the live market only. In practice, use check with --at.")
    if nse.closed_reason(clock.now.date()):
        raise nse.Refused("The NSE is closed today (%s)." % nse.closed_reason(clock.now.date()))
    print("Watching until 15:30 IST. Keep this window open.", flush=True)
    while clock.now.time() < nse.CLOSE:
        try:
            if check(clock, quiet=True) == 0:
                print("Every alert has rung.")
                return 0
        except nse.Refused as e:
            print("  %s: %s Trying again." % (clock.now.strftime("%H:%M"), e), flush=True)
        time.sleep(max(30, a.every))
        clock = nse.Clock()
    print("The market has closed.")
    return 0


if __name__ == "__main__":
    nse.run(main)
