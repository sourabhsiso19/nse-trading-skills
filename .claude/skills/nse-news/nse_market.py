"""Market data for the NSE skills. Standard library only, no keys, no broker.

  NSE's own MCP servers  live quotes (1 to 3 minutes late), daily history, most traded, corporate actions
  NSE's archive files    announcements, results, bulk and block deals, index lists
  Yahoo Finance          5-minute candles, which NSE's servers do not offer. Free, unofficial, can lag
  Practice stocks        eight made-up stocks that work anywhere, with no internet

NSE describes its MCP data as for information and learning, not for real-time trading,
investment advice or commercial products.
"""

import concurrent.futures
import csv
import datetime as dt
import json
import random
import time
import urllib.error
import urllib.parse
import urllib.request

import nse_rules as nse

HISTORY = "https://mcp.nseindia.in/bhavcopy/cm/mcp"
LIVE = "https://mcp.nseindia.in/cmmkt/mcp"
ARCHIVE = "https://nsearchives.nseindia.com/content/"
YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/"
SLOTS = 75                      # 5-minute candles from 09:15 to 15:30
RANGE_SLOTS = 3                 # opening range: 09:15 to 09:30


# ------------------------------------------------------------------ fetching

def fetch(url, body=None):
    host = urllib.parse.urlsplit(url).hostname
    headers = {"User-Agent": "Mozilla/5.0 (nse-trading-skills)", "Accept": "application/json, text/event-stream, */*"}
    data = None
    if body is not None:
        data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data, headers), timeout=40) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise nse.Refused("%s has no data for this request." % host)
            if (e.code == 429 or e.code >= 500) and attempt < 2:
                time.sleep(2 + 3 * attempt)
                continue
            raise nse.Refused("%s refused the request (HTTP %d). Try again in a few minutes." % (host, e.code))
        except OSError as e:
            if attempt < 1 and "403" not in str(e):
                time.sleep(1)
                continue
            raise nse.Refused("Could not reach %s. If you are using Claude on the web, add %s to the allowed "
                              "domains of your environment, or use practice mode." % (host, host))


def nse_tool(server, name, **arguments):
    """Call one tool on NSE's MCP server and return its JSON."""
    text = fetch(server, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                          "params": {"name": name, "arguments": arguments}})
    if text.lstrip().startswith(("event:", "data:")):
        text = [line[5:] for line in text.splitlines() if line.startswith("data:")][-1]
    try:
        reply = json.loads(text)
        result = reply["result"]
        data = json.loads(result["content"][0]["text"])
    except (ValueError, KeyError, IndexError, TypeError):
        raise nse.Refused("NSE's server gave an answer this skill cannot read (%s)." % name)
    if result.get("isError") or (isinstance(data, dict) and data.get("error")):
        raise nse.Refused("NSE's server says: %s" % (data.get("error") if isinstance(data, dict) else data))
    return data


def many(function, symbols):
    """Run function(symbol) for each symbol, four at a time. ({symbol: result}, {symbol: reason})."""
    good, bad = {}, {}

    def one(s):
        try:
            return s, function(s), None
        except nse.Refused as e:
            return s, None, str(e)
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        for s, result, error in pool.map(one, symbols):
            if error:
                bad[s] = error
            else:
                good[s] = result
    if bad and not good:
        raise nse.Refused(next(iter(bad.values())))
    return good, bad


def archive_rows(name):
    return list(csv.DictReader(fetch(ARCHIVE + name).splitlines()))


# ------------------------------------------------------------------ prices

def slot_time(slot):
    """The clock time at which candle number `slot` starts."""
    return (dt.datetime(2000, 1, 1, 9, 15) + dt.timedelta(minutes=5 * slot)).time()


def slots_done(now):
    """How many 5-minute candles of the day are complete at this time."""
    minutes = now.hour * 60 + now.minute - (9 * 60 + 15)
    return max(0, min(SLOTS, minutes // 5))


def slot_at(text):
    """The candle that starts at, or first after, a clock time such as "15:05"."""
    t = nse.hhmm(text, "Time")
    return max(0, min(SLOTS, -((9 * 60 + 15 - t.hour * 60 - t.minute) // 5)))


def candles(symbol, clock, past=False):
    """{date: {slot: (open, high, low, close, volume)}}. Only completed candles, never later than the clock."""
    if clock.practice:
        days = sample(symbol, clock.now.date())
    else:
        day = clock.now.date()
        if past or (dt.datetime.now(nse.IST).date() - day).days > 50:
            span = "range=60d"                                  # the last 60 trading days, all Yahoo keeps
        else:
            start = dt.datetime.combine(day, nse.OPEN, nse.IST).timestamp()
            span = "period1=%d&period2=%d" % (start, start + 12 * 3600)
        days = yahoo("%s%s.NS?interval=5m&%s" % (YAHOO, urllib.parse.quote(symbol), span), symbol)
        if clock.replay and clock.date not in days:
            raise nse.Refused("Yahoo has no 5-minute candles for %s on %s. It keeps about the last 60 trading days."
                              % (symbol, clock.date))
    done = slots_done(clock.now)
    out = {}
    for day, bars in days.items():
        if day == clock.date:
            bars = {s: b for s, b in bars.items() if s < done}
        if day <= clock.date and bars:
            out[day] = bars
    return out


def yahoo(url, symbol):
    try:
        result = json.loads(fetch(url))["chart"]["result"][0]
        times, q = result.get("timestamp") or [], result["indicators"]["quote"][0]
    except (ValueError, KeyError, IndexError, TypeError):
        raise nse.Refused("Yahoo has no candles for %s." % symbol)
    days = {}
    for i, t in enumerate(times):
        row = [q[k][i] for k in ("open", "high", "low", "close")]
        when = dt.datetime.fromtimestamp(t, nse.IST)
        minutes = when.hour * 60 + when.minute - (9 * 60 + 15)
        if None in row or when.second or minutes % 5 or not 0 <= minutes // 5 < SLOTS:
            continue
        days.setdefault(when.date().isoformat(), {})[minutes // 5] = tuple(
            round(x, 2) for x in row) + (q["volume"][i] or 0,)
    return days


def daily(symbol, clock):
    """Daily candles, oldest first, completed days only: [(date, open, high, low, close, volume)]."""
    if clock.practice:
        days = sample(symbol, clock.now.date())
        rows = [(d, b[0][0], max(x[1] for x in b.values()), min(x[2] for x in b.values()), b[SLOTS - 1][3],
                 sum(x[4] for x in b.values())) for d, b in sorted(days.items())]
    else:
        data = nse_tool(HISTORY, "get_stock_history", symbol=symbol, months=3, endDate=clock.date)
        rows = [(r["date"], r["open"], r["high"], r["low"], r["close"], r["volume"]) for r in data.get("data", [])]
        previous = None
        for r in data.get("data", []):
            if previous and abs(r["prevClose"] / previous - 1) > 0.15:
                raise nse.Refused("%s had a split, bonus or similar event on %s, so its past prices do not "
                                  "compare." % (symbol, r["date"]))
            previous = r["close"]
    finished = clock.now.time() >= nse.CLOSE
    return [r for r in rows if r[0] < clock.date or (r[0] == clock.date and finished)]


def quote(symbol, clock):
    """{price, high, low, prev_close, time, today}. NSE's live server, or the made-up stock."""
    if clock.practice:
        days = candles(symbol, clock)
        before = sorted(d for d in days if d < clock.date)[-1]
        today = days.get(clock.date)
        if not today:
            raise nse.Refused("The practice market has not opened yet.")
        last = max(today)
        return {"price": today[last][3], "high": max(b[1] for b in today.values()),
                "low": min(b[2] for b in today.values()), "prev_close": days[before][max(days[before])][3],
                "time": "%s %s" % (clock.date, slot_time(last + 1).strftime("%H:%M")), "today": True}
    s = nse_tool(LIVE, "cm_get_stock_quote", symbol=symbol).get("stock")
    if not s:
        raise nse.Refused("NSE has no live quote for %s." % symbol)
    return {"price": s["lastTradedPrice"], "high": s["highPrice"], "low": s["lowPrice"],
            "prev_close": s["preClosePrice"], "time": s["latestTimestamp"][:16],
            "today": s["latestTimestamp"][:10] == clock.date}


# ------------------------------------------------------------------ the opening range breakout

def opening_range(bars):
    if not all(s in bars for s in range(RANGE_SLOTS)):
        return None
    first = [bars[s] for s in range(RANGE_SLOTS)]
    return max(b[1] for b in first), min(b[2] for b in first)


def breakout(bars, limits):
    """(slot, range high, range low) of the first candle to CLOSE above the opening range, inside the
    entry window. Slot is None when there is none. Returns None without a full opening range."""
    r = opening_range(bars)
    if not r:
        return None
    first = slot_at(limits["first_entry"]) - 1                          # it must close inside the window
    last = slots_done(nse.hhmm(limits["last_entry"], "last_entry")) - 1
    for s in sorted(bars):
        if s >= RANGE_SLOTS and bars[s][3] > r[0]:
            return (s if first <= s <= last else None), r[0], r[1]
    return None, r[0], r[1]


# ------------------------------------------------------------------ which stocks

def stock_list(name, clock):
    """Symbols for "active", "nifty50", "nifty500", or a typed list such as "ABC,LOTUS"."""
    text = (name or "").strip()
    if clock.practice and text.lower() in ("", "active", "nifty50", "nifty500"):
        return list(SAMPLES)
    if text.lower() in ("", "active"):
        data = nse_tool(HISTORY, "get_top_by_volume", date=clock.date, n=50, sortBy="value")
        return [s["symbol"] for s in data["stocks"] if s.get("series") == "EQ"]
    if text.lower() in ("nifty50", "nifty500"):
        return [r["Symbol"] for r in archive_rows("indices/ind_%slist.csv" % text.lower())]
    return list(dict.fromkeys(nse.symbol_of(s) for s in text.replace(",", " ").split()))


# ------------------------------------------------------------------ practice stocks

# name: (previous close, usual 5-minute move in %, daily drift in %)
SAMPLES = {"ABC": (791.0, 0.17, 0.05), "LOTUS": (412.0, 0.15, 0.25), "BANYAN": (1480.0, 0.13, -0.1),
           "KESAR": (236.0, 0.22, 0.35), "NEEM": (98.0, 0.2, -0.7), "TULSI": (655.0, 0.12, 0.0),
           "PEACOCK": (2210.0, 0.16, 0.15), "MONSOON": (3340.0, 0.14, -0.2)}
# ABC's practice day is written by hand so that lessons always show the same story: a breakout at
# 10:00, a rise, then a fall through the stop at 11:20.
ABC_DAY = (
    (793, 797, 790, 796), (796, 800, 794, 798.5), (798.5, 799.5, 795, 796.5), (796.5, 798, 795.5, 797),
    (797, 799, 796, 798.5), (798.5, 800, 797.5, 799), (799, 799.8, 797, 798), (798, 800.5, 797.8, 799.5),
    (799.5, 802.6, 799.2, 802), (802, 803.5, 801, 802.8), (802.8, 803.8, 801.5, 802.2), (802.2, 804, 801.6, 803),
    (803, 806, 802.5, 805.5), (805.5, 808, 805, 807), (807, 809.5, 806, 808.5), (808.5, 810, 806.5, 807),
    (807, 808, 804, 804.5), (804.5, 806, 803, 805), (805, 805.5, 801, 801.5), (801.5, 803, 800, 800.5),
    (800.5, 801.5, 798.5, 799), (799, 800.5, 797.5, 798), (798, 799, 796.5, 797), (797, 798, 795.5, 796),
    (796, 796.5, 794, 794.5))
_cache = {}


def sample(symbol, day):
    """60 past sessions and one practice day for a made-up stock. Same numbers on every computer."""
    if symbol not in SAMPLES:
        raise nse.Refused("%s is not a practice stock. Practice mode has %s." % (symbol, ", ".join(SAMPLES)))
    if (symbol, day) in _cache:
        return _cache[symbol, day]
    close, move, drift = SAMPLES[symbol]
    rnd = random.Random(sum(ord(c) * 31 ** i for i, c in enumerate(symbol)))

    def wobble():
        return sum(rnd.random() for _ in range(12)) - 6         # close to a bell curve, size 1

    def session(price):
        bars = []
        price *= 1 + (drift + 0.35 * wobble()) / 100
        for s in range(SLOTS):
            size = move * (1.9 if s < 3 else 1.3 if s < 12 or s > 68 else 0.9) / 100
            end = price * (1 + size * wobble())
            high = max(price, end) * (1 + size * 0.5 * rnd.random())
            low = min(price, end) * (1 - size * 0.5 * rnd.random())
            bars.append((price, high, low, end, int((3 if s < 3 else 1) * (9000 + 14000 * rnd.random()))))
            price = end
        return bars
    history, price = [], 100.0
    for _ in range(60):
        history.append(session(price))
        price = history[-1][-1][3]
    scale = close / price
    today = session(price)
    tick = float(nse.tick_for(nse.num(close)))

    def tidy(bar, k):
        return tuple(round(round(x * k / tick) * tick, 2) for x in bar[:4]) + (bar[4],)
    past, d = [], day
    while len(past) < 60:
        d -= dt.timedelta(days=1)
        if d.weekday() < 5 and d.isoformat() not in nse.HOLIDAYS:
            past.append(d.isoformat())
    out = {d: {s: tidy(b, scale) for s, b in enumerate(bars)} for d, bars in zip(reversed(past), history)}
    if symbol == "ABC":
        shift = ABC_DAY[-1][3] / today[len(ABC_DAY) - 1][3]
        bars = {s: tuple(float(x) for x in b) + ((41000 if s == 8 else today[s][4]),) for s, b in enumerate(ABC_DAY)}
        bars.update({s: tidy(today[s], shift) for s in range(len(ABC_DAY), SLOTS)})
        out[day.isoformat()] = bars
    else:
        out[day.isoformat()] = {s: tidy(b, scale) for s, b in enumerate(today)}
    _cache[symbol, day] = out
    return out


# ------------------------------------------------------------------ shared options

def add_clock_options(parser, replay=True):
    parser.add_argument("--practice", action="store_true", help="made-up stocks, on the next trading day")
    parser.add_argument("--at", help="time to pretend it is, such as 10:00 (practice or a past date)")
    if replay:
        parser.add_argument("--date", help="replay a past day, such as 2026-11-12")


def clock_from(a):
    return nse.Clock(practice=a.practice, at=a.at, date=getattr(a, "date", None))
