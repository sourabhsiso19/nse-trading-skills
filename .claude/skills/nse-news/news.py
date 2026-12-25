"""nse-news: official company announcements from NSE, and how far each stock has moved.

    python3 news.py HCC RELIANCE          # these stocks; with no names, your watchlist and plan
    python3 news.py --all-companies       # every important announcement in the feed
    python3 news.py ABC --practice
"""
import argparse
import datetime as dt
import html
import re
import xml.etree.ElementTree as ET

import nse_market as market
import nse_rules as nse

MOVING = 3.0
# (label, important, words in the subject or text)
TAGS = (("results", True, r"financial result|integrated filing|outcome of board"),
        ("board meeting", True, r"board meeting"),
        ("order won", True, r"bagging|receiving of order|secures|order worth|contract"),
        ("deal", True, r"acquisition|merger|amalgamation|demerger|scheme of arrangement|memorandum|stake|joint venture"),
        ("regulatory", True, r"actions? (?:initiated|taken)|orders? passed|penalty|sebi order|search|seizure"),
        ("legal", True, r"litigation|dispute|insolvency|default|fraud"),
        ("fund raising", True, r"raising of fund|fund raising|issue of securities|preferential|qip|rights issue"),
        ("credit rating", True, r"credit rating"),
        ("people", True, r"resignation|change in (?:director|management)|appointment|auditor"),
        ("dividend, bonus or split", True, r"dividend|bonus|split|sub-division|buy ?back"),
        ("exchange query", True, r"spurt in volume|price movement|clarification"),
        ("routine", False, r"trading window|regulation 57|payment of interest|interest payment|newspaper|declaration of nav|certificate|loss of share|analyst.*meet"))
WORDS = re.compile(r"\b(limited|ltd|the|india|and|company|co)\b|[^a-z0-9 ]")


def key(name):
    return " ".join(WORDS.sub(" ", html.unescape(name).lower()).split())


def tag(subject, text):
    for source in (subject, text):              # the filing's own subject decides first
        for label, important, pattern in TAGS:
            if re.search(pattern, source, re.I):
                return label, important
    return "other", True


def read_feed(xml):
    out = []
    try:
        items = ET.fromstring(xml).iter("item")
    except ET.ParseError:
        raise nse.Refused("NSE's announcements feed could not be read. Try again in a few minutes.")
    for i in items:
        text = html.unescape(html.unescape(i.findtext("description") or ""))
        text, _, subject = text.partition("|SUBJECT:")
        try:
            when = dt.datetime.strptime((i.findtext("pubDate") or "").strip(), "%d-%b-%Y %H:%M:%S")
        except ValueError:
            continue
        label, important = tag(subject, text)
        if "Net Asset Value" in text:
            continue
        out.append({"company": html.unescape(i.findtext("title") or "").strip(), "when": when,
                    "text": " ".join(text.split()), "link": (i.findtext("link") or "").strip().replace(
                        "://nsearchives.nseindia.in/", "://nsearchives.nseindia.com/"),
                    "tag": label, "important": important})
    return out


def company_names(symbols):
    names = {r["SYMBOL"]: r["NAME OF COMPANY"] for r in market.archive_rows("equities/EQUITY_L.csv")}
    missing = [s for s in symbols if s not in names]
    if missing:
        raise nse.Refused("Not listed on NSE under that symbol: %s." % ", ".join(missing))
    return {s: names[s] for s in symbols}


def practice_items(clock):
    day = clock.now.replace(hour=0, minute=0)
    return [{"company": "ABC Limited", "symbol": "ABC", "when": day + dt.timedelta(hours=8, minutes=42),
             "text": "ABC Limited has informed the Exchange about receiving an order worth Rs 120 crore.",
             "link": "", "tag": "order won", "important": True},
            {"company": "ABC Limited", "symbol": "ABC", "when": day + dt.timedelta(hours=8, minutes=5),
             "text": "ABC Limited has informed the Exchange about a Board Meeting tomorrow to consider "
                     "quarterly results.", "link": "", "tag": "board meeting", "important": True},
            {"company": "NEEM Limited", "symbol": "NEEM", "when": day + dt.timedelta(hours=9, minutes=1),
             "text": "NEEM Limited has informed the Exchange about closure of the Trading Window.",
             "link": "", "tag": "routine", "important": False}]


def main(argv):
    ap = argparse.ArgumentParser(description="Official NSE announcements for your stocks.")
    ap.add_argument("symbols", nargs="*")
    ap.add_argument("--all-companies", action="store_true")
    ap.add_argument("--routine", action="store_true", help="also show routine filings")
    ap.add_argument("--show", type=int, default=15)
    market.add_clock_options(ap, replay=False)
    a = ap.parse_args(argv)
    clock = market.clock_from(a)
    symbols = [nse.symbol_of(s) for s in a.symbols]
    if not symbols and not a.all_companies:
        watch, plan = nse.load("watchlist.json") or {}, nse.load("plan.json") or {}
        saved = [x for x in (watch, plan) if x.get("practice") == clock.practice]
        symbols = [s for x in saved for s in x.get("symbols", [x.get("symbol")])][:20]
        if not symbols:
            raise nse.Refused("Name the stocks, or run nse-scanner first to make a watchlist.")
    symbols = list(dict.fromkeys(symbols))

    if clock.practice:
        items = [i for i in practice_items(clock) if i["when"] <= clock.now]
        found = [i for i in items if a.all_companies or i["symbol"] in symbols]
    else:
        items = read_feed(market.fetch(market.ARCHIVE + "RSS/Online_announcements.xml"))
        if a.all_companies:
            found = items
        else:
            wanted = {key(name): s for s, name in company_names(symbols).items()}
            found = [dict(i, symbol=wanted[key(i["company"])]) for i in items if key(i["company"]) in wanted]
    found = list({(i["company"], i["text"], i["link"]): i for i in found}.values())      # NSE repeats some items
    hidden = 0 if a.routine else sum(not i["important"] for i in found)
    found = [i for i in found if a.routine or i["important"]]

    print("NEWS (%s)" % clock.label())
    if symbols:
        quotes, _ = market.many(lambda s: market.quote(s, clock), symbols[:20])
        for s, q in quotes.items():
            move = (q["price"] / q["prev_close"] - 1) * 100 if q["prev_close"] else 0
            print("  %-11s %s, %+.1f%% on %s%s" % (s, nse.rupees(nse.num(q["price"])), move, q["time"][:10],
                                                   "  MOVING" if abs(move) >= MOVING else ""))
    for i in sorted(found, key=lambda i: i["when"], reverse=True)[:a.show]:
        print("  [%s] %s  %s" % (i["tag"], i["when"].strftime("%d %b %H:%M"), i.get("symbol") or i["company"]))
        print("      " + (i["text"][:260] + ("..." if len(i["text"]) > 260 else "")))
        if i["link"].startswith("https://"):
            print("      " + i["link"])
    if not found:
        print("  No important announcements in the feed for these stocks.")
    if len(found) > a.show:
        print("  ... and %d more." % (len(found) - a.show))
    if hidden:
        print("  %d routine filing%s hidden, such as trading window notices. Add --routine to see them."
              % (hidden, "" if hidden == 1 else "s"))
    if items:
        print("  The feed covers %s to %s. Older filings are on NSE's website." % (
            min(i["when"] for i in items).strftime("%d %b %H:%M"),
            max(i["when"] for i in items).strftime("%d %b %H:%M")))
    print("An announcement is a fact to know, not a reason to buy or sell. " + nse.EDUCATION)


if __name__ == "__main__":
    nse.run(main)
