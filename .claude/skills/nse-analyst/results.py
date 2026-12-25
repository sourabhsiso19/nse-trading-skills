"""nse-analyst: what changed in a company's quarterly results.

    python3 results.py quarters INFY                 # recent quarters, from Yahoo
    python3 results.py filings                       # the newest results filed with NSE
    python3 results.py read THIS.xml [YEAR_AGO.xml]  # exact figures from NSE result files (link or saved file)
    python3 results.py quarters ABC --practice
"""
import argparse
import datetime as dt
import json
import re
import urllib.parse
import xml.etree.ElementTree as ET

import nse_market as market
import nse_rules as nse

YAHOO = "https://query1.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/"
FIELDS = (("revenue", "OperatingRevenue"), ("operating", "OperatingIncome"), ("profit", "NetIncome"))
CRORE = 1e7


def crore(x, sign="₹"):
    if x is None:
        return "-"
    return nse.rupees(nse.num(round(x / CRORE, 0 if abs(x) >= 100 * CRORE else 2))).replace("₹", sign) + " cr"


def change(now, before):
    """+12.0% against a positive base. A loss has no meaningful percentage."""
    if now is None or before is None:
        return "-"
    if before <= 0 or now < 0:
        return "loss to profit" if before <= 0 < now else "profit to loss" if now < 0 < before else "loss"
    return "%+.1f%%" % ((now / before - 1) * 100)


def margin(q, field):
    return None if not q.get("revenue") or q.get(field) is None else 100 * q[field] / q["revenue"]


def quarter_name(day):
    """2026-09-30 -> Q2 FY27 (Jul-Sep 2026). Indian financial years start in April."""
    d = dt.date.fromisoformat(day)
    number = {6: 1, 9: 2, 12: 3, 3: 4}.get(d.month)
    if not number:
        return day
    months = {1: "Apr-Jun", 2: "Jul-Sep", 3: "Oct-Dec", 4: "Jan-Mar"}[number]
    return "Q%d FY%02d (%s %d)" % (number, (d.year + (d.month > 3)) % 100, months, d.year)


def year_ago(day):
    d = dt.date.fromisoformat(day)
    return d.replace(year=d.year - 1).isoformat()


def yahoo_quarters(symbol):
    url = "%s%s.NS?type=%s&period1=1577836800&period2=%d" % (
        YAHOO, urllib.parse.quote(symbol), ",".join("quarterly" + y for _, y in FIELDS),
        dt.datetime.now(dt.timezone.utc).timestamp())
    try:
        series = json.loads(market.fetch(url))["timeseries"]["result"]
    except (ValueError, KeyError, TypeError):
        raise nse.Refused("Yahoo has no results for %s." % symbol)
    out, currencies = {}, set()
    for field, name in FIELDS:
        for part in series:
            for v in part.get("quarterly" + name) or []:
                if v:
                    currencies.add(v.get("currencyCode") or "unknown")
                    out.setdefault(v["asOfDate"], {})[field] = float(v["reportedValue"]["raw"])
    if not out:
        raise nse.Refused("Yahoo has no results for %s. Open the company's result file on NSE and use read." % symbol)
    if len(currencies) != 1:
        raise nse.Refused("Yahoo mixes currencies for %s. Open the company's result file on NSE and use read." % symbol)
    return out, currencies.pop()


PRACTICE = {"2025-09-30": (500, 100, 60), "2025-12-31": (515, 101, 61), "2026-03-31": (540, 104, 62),
            "2026-06-30": (548, 101, 60), "2026-09-30": (560, 100.8, 60.3)}


def read_filing(xml):
    """The quarter's own figures (context OneD) from an NSE results file."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        raise nse.Refused("That is not an NSE results file in XML. Use the link that ends in .xml.")
    v = {}
    for e in root.iter():
        if e.get("contextRef") == "OneD" and (e.text or "").strip():
            v.setdefault(e.tag.split("}")[-1], e.text.strip())

    def number(*names):
        for n in names:
            if n in v:
                try:
                    return float(v[n])
                except ValueError:
                    pass
        return None
    q = {"name": v.get("NameOfTheCompany", "Unknown company"), "symbol": v.get("Symbol", ""),
         "end": v.get("DateOfEndOfReportingPeriod", ""), "kind": v.get("NatureOfReportStandaloneConsolidated", ""),
         "audited": v.get("WhetherResultsAreAuditedOrUnaudited", ""),
         "revenue": number("RevenueFromOperations", "InterestEarned", "Income"),
         "before_tax": number("ProfitBeforeTax", "ProfitLossFromOrdinaryActivitiesBeforeTax"),
         "profit": number("ProfitLossForPeriod", "ProfitLossForThePeriod"),
         "eps": number("BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations",
                       "BasicEarningsPerShareAfterExtraordinaryItems", "BasicEarningsPerShare"),
         "one_off": number("ExceptionalItemsBeforeTax"), "other_income": number("OtherIncome")}
    if q["revenue"] is None and q["profit"] is None:
        raise nse.Refused("That file has no quarterly figures this skill can read. Open its PDF instead.")
    return q


def open_filing(where):
    if where.startswith("http"):
        host = urllib.parse.urlsplit(where).hostname or ""
        if not re.search(r"(^|\.)nseindia\.(com|in)$", host) or not where.startswith("https://"):
            raise nse.Refused("Only result files from NSE's own site are read.")
        return read_filing(market.fetch(where.replace("nsearchives.nseindia.in", "nsearchives.nseindia.com")))
    try:
        with open(where, encoding="utf-8") as f:
            return read_filing(f.read())
    except (OSError, UnicodeDecodeError):
        raise nse.Refused("Cannot open %s." % where)


def show_quarters(symbol, data, source, currency="INR"):
    sign = {"INR": "₹", "USD": "$"}.get(currency, currency + " ")
    print("RESULTS: %s, from %s" % (symbol, source))
    print("  %-24s %14s %14s %9s %14s %9s" % ("Quarter", "Revenue", "Operating", "Margin", "Net profit", "Margin"))
    for day in sorted(data)[-5:]:
        q = data[day]
        print("  %-24s %14s %14s %9s %14s %9s" % (
            quarter_name(day), crore(q.get("revenue"), sign), crore(q.get("operating"), sign),
            "-" if margin(q, "operating") is None else "%.1f%%" % margin(q, "operating"), crore(q.get("profit"), sign),
            "-" if margin(q, "profit") is None else "%.1f%%" % margin(q, "profit")))
    if currency != "INR":
        print("  These figures are in %s, not rupees. Growth in rupees will differ. For rupees, use the NSE filing."
              % currency)
    last = max(data)
    q, old = data[last], data.get(year_ago(last))
    if old:
        print("  Latest quarter against the same quarter a year ago:")
        print("    Revenue %s, net profit %s" % (change(q.get("revenue"), old.get("revenue")),
                                                 change(q.get("profit"), old.get("profit"))))
        if margin(q, "operating") is not None and margin(old, "operating") is not None:
            print("    Operating margin %.1f%%, was %.1f%%" % (margin(q, "operating"), margin(old, "operating")))
    else:
        print("  NOT COMPARED: the same quarter a year ago (%s) is missing from this source, so there is no "
              "year-on-year figure." % quarter_name(year_ago(last)))


def show_filing(q, old):
    print("RESULTS: %s, %s, %s, %s" % (q["name"], quarter_name(q["end"]) if q["end"] else "quarter not stated",
                                       q["kind"].lower(), q["audited"].lower()))
    if old and (old["symbol"], old["kind"], old["end"]) != (q["symbol"], q["kind"], year_ago(q["end"])):
        raise nse.Refused("The second file is %s, %s, %s. It must be the same company and type, one year earlier."
                          % (old["symbol"], old["kind"].lower(), old["end"]))
    for label, field in (("Revenue", "revenue"), ("Other income", "other_income"), ("Profit before tax", "before_tax"),
                         ("Net profit", "profit")):
        print("  %-18s %14s%s" % (label, crore(q[field]), "   %s, was %s" % (
            change(q[field], old[field]), crore(old[field])) if old else ""))
    if q["eps"] is not None:
        print("  %-18s %14s%s" % ("EPS (basic)", "₹%.2f" % q["eps"],
                                  "   was ₹%.2f" % old["eps"] if old and old["eps"] is not None else ""))
    if margin(q, "profit") is not None:
        print("  %-18s %13.1f%%%s" % ("Net margin", margin(q, "profit"), "   was %.1f%%" % margin(old, "profit")
                                      if old and margin(old, "profit") is not None else ""))
    if q["one_off"]:
        print("  One-off items of %s are included in the profit." % crore(q["one_off"]))
    if not old:
        print("  Add the file from the same quarter last year to see what changed.")


def main(argv):
    ap = argparse.ArgumentParser(description="What changed in the quarter?")
    ap.add_argument("action", choices=["quarters", "filings", "read"])
    ap.add_argument("what", nargs="*")
    ap.add_argument("--practice", action="store_true")
    a = ap.parse_args(argv)
    if a.action == "quarters":
        if len(a.what) != 1:
            raise nse.Refused("Name one stock, such as INFY.")
        symbol = nse.symbol_of(a.what[0])
        if a.practice:
            if symbol != "ABC":
                raise nse.Refused("Practice results exist only for the made-up stock ABC.")
            data = {d: dict(zip(("revenue", "operating", "profit"), (x * CRORE for x in v)))
                    for d, v in PRACTICE.items()}
            show_quarters(symbol, data, "PRACTICE MODE, invented numbers")
        else:
            data, currency = yahoo_quarters(symbol)
            show_quarters(symbol, data, "Yahoo Finance (unofficial, check the filing before relying on it)", currency)
    elif a.action == "filings":
        try:
            items = list(ET.fromstring(market.fetch(
                market.ARCHIVE + "RSS/Integrated_Filing_Financials.xml")).iter("item"))
        except ET.ParseError:
            raise nse.Refused("NSE's results feed could not be read. Try again in a few minutes.")
        print("NEWEST RESULTS FILED WITH NSE")
        for i in items[:20]:
            print("  %s  %s" % ((i.findtext("pubDate") or "").strip()[:17], (i.findtext("title") or "").strip()))
            print("      " + (i.findtext("link") or "").strip())
    else:
        if len(a.what) not in (1, 2):
            raise nse.Refused("Give one NSE results file, or two: this quarter first, then the same quarter last year.")
        show_filing(open_filing(a.what[0]), open_filing(a.what[1]) if len(a.what) == 2 else None)
    print("This reports what the company filed. It does not say the stock is cheap or expensive. " + nse.EDUCATION)


if __name__ == "__main__":
    nse.run(main)
