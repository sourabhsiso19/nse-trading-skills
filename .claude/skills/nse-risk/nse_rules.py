"""NSE facts shared by nse-exit, nse-budget and nse-risk. Standard library only.

This is the one place that knows about India: IST, trading days, tick size,
price bands and intraday charges. Edit shared/nse_rules.py, then run
`python3 shared/sync.py` to copy it into each skill folder.

    python3 nse_rules.py status        # is the NSE open now?
    python3 nse_rules.py update-list   # download NSE's series and price-band list

Facts checked on 25 December 2026:
  Holidays 2026  NSE circular FAOP71777     Holidays 2027  NSE circular CMTR78111
  Market hours   NSE circular CMTR77754 (normal trading ends 15:30 from 7 Dec 2026)
  Tick sizes     NSE circular CMTR67133
  Charges        Zerodha's published intraday rates; your broker may differ
"""

import csv
import datetime as dt
import json
import os
import re
import sys
import tempfile
import urllib.request
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP

FOLDER = "my-trades"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30), "IST")
OPEN, CLOSE = dt.time(9, 15), dt.time(15, 30)
PRACTICE_TIME = dt.time(10, 15)
PAISA = Decimal("0.01")
LIST_URL = "https://nsearchives.nseindia.com/content/equities/sec_list.csv"
EDUCATION = "Education only, not investment advice."

HOLIDAYS = {
    "2026-01-26": "Republic Day", "2026-03-03": "Holi", "2026-03-26": "Ram Navami",
    "2026-03-31": "Mahavir Jayanti", "2026-04-03": "Good Friday", "2026-04-14": "Ambedkar Jayanti",
    "2026-05-01": "Maharashtra Day", "2026-05-28": "Bakri Id", "2026-06-26": "Muharram",
    "2026-09-14": "Ganesh Chaturthi", "2026-10-02": "Gandhi Jayanti", "2026-10-20": "Dussehra",
    "2026-11-10": "Diwali Balipratipada", "2026-11-24": "Guru Nanak Jayanti", "2026-12-25": "Christmas",
    "2027-01-26": "Republic Day", "2027-03-10": "Id-Ul-Fitr", "2027-03-22": "Holi",
    "2027-03-26": "Good Friday", "2027-04-14": "Ambedkar Jayanti", "2027-04-15": "Ram Navami",
    "2027-04-19": "Mahavir Jayanti", "2027-05-17": "Bakri Id", "2027-06-16": "Muharram",
    "2027-10-29": "Diwali Laxmi Pujan",
}
CALENDAR_YEARS = (2026, 2027)

# (highest price for this tick, tick)
TICKS = ((Decimal("1000"), Decimal("0.05")), (Decimal("5000"), Decimal("0.10")),
         (Decimal("10000"), Decimal("0.50")), (Decimal("20000"), Decimal("1")))

EXAMPLE_LIMITS = {
    "capital": 100000, "max_loss_per_trade": 500, "max_loss_per_day": 1500, "max_trades_per_day": 3,
    "min_reward_risk": 1.5, "cash_buffer_pct": 10, "max_position_pct": 75, "max_order_value": 80000,
    "first_entry": "09:35", "last_entry": "14:30", "out_by": "15:05", "blocked_symbols": [],
    "brokerage_pct": 0.03, "brokerage_cap": 20,
}


class Refused(Exception):
    """A plain-English reason why the tool will not go on."""


# ------------------------------------------------------------------ numbers

def num(value, what="value"):
    try:
        d = Decimal(re.sub(r"[₹,\s]", "", str(value)))
    except InvalidOperation:
        raise Refused("%s must be a number, got %r." % (what, value))
    if not d.is_finite():
        raise Refused("%s must be a number, got %r." % (what, value))
    return d


def positive(value, what="value"):
    d = num(value, what)
    if d <= 0:
        raise Refused("%s must be more than zero." % what)
    return d


def rupees(value):
    """Indian grouping: 100000 -> ₹1,00,000. Paise are shown only when there are any."""
    d = Decimal(value).quantize(PAISA, ROUND_HALF_UP)
    sign, d = ("-" if d < 0 else ""), abs(d)
    whole, paise = str(d).split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        head = re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", head)
        whole = head + "," + tail
    return sign + "₹" + whole + ("" if paise == "00" else "." + paise)


def tick_for(price):
    """NSE sets each stock's tick from last month's closing price. The current price gives
    the same answer except for a stock that has crossed a boundary this month."""
    price = Decimal(price)
    if price < 250:
        return Decimal("0.01")
    for top, tick in TICKS:
        if price <= top:
            return tick
    return Decimal("5")


def to_tick(price, tick, mode="nearest"):
    rounding = {"down": ROUND_FLOOR, "up": ROUND_CEILING, "nearest": ROUND_HALF_UP}[mode]
    return (Decimal(price) / tick).to_integral_value(rounding) * tick


def band_limits(prev_close, band_pct, tick):
    """The day's lowest and highest allowed price, rounded inward to the tick."""
    prev, pct = positive(prev_close, "Previous close"), positive(band_pct, "Price band")
    if pct >= 100:
        raise Refused("Price band is a percentage such as 5, 10 or 20.")
    return (to_tick(prev * (100 - pct) / 100, tick, "up"), to_tick(prev * (100 + pct) / 100, tick, "down"))


def charges(buy, sell, qty, limits):
    """Estimated charges for one intraday round trip, bought and sold on the same day."""
    buy_value, sell_value = Decimal(buy) * qty, Decimal(sell) * qty
    turnover = buy_value + sell_value
    pct, cap = num(limits["brokerage_pct"]), num(limits["brokerage_cap"])
    brokerage = sum(min(v * pct / 100, cap) for v in (buy_value, sell_value))
    exchange = turnover * Decimal("0.0000307")
    sebi = turnover * Decimal("0.000001")
    stt = sell_value * Decimal("0.00025")
    stamp = buy_value * Decimal("0.00003")
    gst = (brokerage + exchange + sebi) * Decimal("0.18")
    return (brokerage + exchange + sebi + stt + stamp + gst).quantize(PAISA, ROUND_CEILING)


def symbol_of(text):
    s = str(text or "").strip().upper()
    if s.endswith(".BO"):
        raise Refused("%s is a BSE code. This pack covers NSE only." % s)
    s = s[:-3] if s.endswith(".NS") else s
    if not re.match(r"^[A-Z0-9][A-Z0-9&\-]{0,19}$", s):
        raise Refused("%r is not an NSE symbol. Use the exchange symbol, such as RELIANCE or M&M." % text)
    return s


# ------------------------------------------------------------------ clock

def closed_reason(day):
    """Why the NSE is shut on this date, or "" on a trading day."""
    if day.year not in CALENDAR_YEARS:
        return "this pack has no NSE holiday list for %d; update shared/nse_rules.py" % day.year
    if day.weekday() >= 5:
        return day.strftime("%A")
    return HOLIDAYS.get(day.isoformat(), "")


def next_trading_day(day):
    day += dt.timedelta(days=1)
    while day.year in CALENDAR_YEARS and closed_reason(day):
        day += dt.timedelta(days=1)
    return day


class Clock:
    """The time every check uses: the real IST clock, a practice clock for demos with made-up
    stocks, or a replay clock that shows a past day as it looked at that time."""

    def __init__(self, now=None, practice=False, at=None, date=None):
        self.practice, self.replay = practice, bool(date)
        self.now = (now or dt.datetime.now(IST)).astimezone(IST).replace(tzinfo=None)
        real = self.now
        if practice and date:
            raise Refused("Use practice mode or a past date, not both.")
        if practice:
            self.now = dt.datetime.combine(next_trading_day(self.now.date()), PRACTICE_TIME)
        elif date:
            try:
                day = dt.date.fromisoformat(date)
            except ValueError:
                raise Refused("The date must look like 2026-11-12, got %r." % date)
            if closed_reason(day):
                raise Refused("The NSE was closed on %s (%s)." % (date, closed_reason(day)))
            self.now = dt.datetime.combine(day, PRACTICE_TIME)
        if at:
            if not (practice or date):
                raise Refused("A time can only be set in practice mode or for a past date.")
            self.now = dt.datetime.combine(self.now.date(), hhmm(at, "The time"))
        if date and self.now > real:
            raise Refused("%s is in the future." % self.now.strftime("%d %b %Y, %H:%M"))
        self.date = self.now.date().isoformat()

    def label(self):
        t = self.now.strftime("%a %d %b %Y, %H:%M IST")
        if self.practice:
            return "PRACTICE MODE. Pretending it is " + t
        return "REPLAY of " + t if self.replay else t


def hhmm(text, what):
    m = re.match(r"^(\d{1,2}):(\d{2})$", str(text))
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise Refused("%s must be a 24-hour time such as 14:30, got %r." % (what, text))
    return dt.time(int(m.group(1)), int(m.group(2)))


# ------------------------------------------------------------------ files

def path(name):
    return os.path.join(FOLDER, name)


def load(name, default=None):
    try:
        with open(path(name), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except (ValueError, UnicodeDecodeError):
        raise Refused("%s is damaged and cannot be read. Fix or delete it." % path(name))


def save(name, data):
    os.makedirs(FOLDER, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=FOLDER)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path(name))


def check_limits(c):
    for k in ("capital", "max_loss_per_trade", "max_loss_per_day", "max_trades_per_day",
              "min_reward_risk", "max_position_pct", "max_order_value"):
        positive(c[k], k)
    for k in ("cash_buffer_pct", "brokerage_pct", "brokerage_cap"):
        if num(c[k], k) < 0:
            raise Refused("%s cannot be negative." % k)
    if num(c["cash_buffer_pct"]) >= 100 or num(c["max_position_pct"]) > 100:
        raise Refused("cash_buffer_pct must be under 100 and max_position_pct at most 100.")
    if num(c["max_loss_per_trade"]) > num(c["max_loss_per_day"]):
        raise Refused("The maximum loss per trade is bigger than the maximum loss per day.")
    if num(c["max_loss_per_day"]) > num(c["capital"]):
        raise Refused("The maximum loss per day is bigger than the whole account.")
    first, last, out = (hhmm(c[k], k) for k in ("first_entry", "last_entry", "out_by"))
    if not OPEN <= first < last < out < CLOSE:
        raise Refused("Times must run in this order: 09:15, first_entry, last_entry, out_by, 15:30.")
    if not isinstance(c["blocked_symbols"], list):
        raise Refused("blocked_symbols must be a list, such as [\"ABC\"].")
    return c


def limits():
    """(your limits, True if these are only the example limits)."""
    mine = load("limits.json")
    if mine is None:
        return dict(EXAMPLE_LIMITS), True
    unknown = set(mine) - set(EXAMPLE_LIMITS) if isinstance(mine, dict) else {"the whole file"}
    if unknown:
        raise Refused("limits.json has a setting this pack does not know: %s." % ", ".join(sorted(unknown)))
    return check_limits(dict(EXAMPLE_LIMITS, **mine)), False


def limits_note(is_example):
    return ("Using EXAMPLE limits (₹1,00,000 account, ₹500 a trade, ₹1,500 a day). "
            "Set your own with nse-budget.") if is_example else ""


def log_name(clock):
    return "log-practice.json" if clock.practice else "log.json"


def trades_on(clock):
    return [t for t in load(log_name(clock), []) if t["date"] == clock.date]


def cash_in_use(clock):
    return sum((num(t["entry"]) * t["qty"] for t in trades_on(clock) if t["open"]), Decimal(0))


# ------------------------------------------------------------------ NSE list

def update_list():
    req = urllib.request.Request(LIST_URL, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            text = r.read().decode("utf-8", "replace")
    except OSError as e:
        raise Refused("Could not download NSE's list (%s). Nothing was changed." % e)
    stocks = {}
    for row in csv.DictReader(text.splitlines()):
        if row.get("Symbol") and row.get("Series") in ("EQ", "BE", "BZ", "SM", "ST"):
            stocks[row["Symbol"].strip()] = {
                "series": row["Series"], "band": (row.get("Band") or "").strip(),
                "remark": (row.get("Remarks") or "").strip().strip("-").strip()}
    if len(stocks) < 1000:
        raise Refused("NSE's list looks incomplete (%d stocks). Nothing was changed." % len(stocks))
    save("nse-list.json", {"downloaded": dt.datetime.now(IST).date().isoformat(), "stocks": stocks})
    return len(stocks)


def main(argv):
    if argv == ["status"]:
        clock = Clock()
        why = closed_reason(clock.now.date())
        if not why and not OPEN <= clock.now.time() < CLOSE:
            why = "outside 09:15 to 15:30"
        print("%s: the NSE is %s." % (clock.label(), "closed (%s)" % why if why else "open"))
        if why:
            before_open = not closed_reason(clock.now.date()) and clock.now.time() < OPEN
            day = clock.now.date() if before_open else next_trading_day(clock.now.date())
            print("Next session: %s, 09:15 IST." % day.strftime("%a %d %b %Y"))
    elif argv == ["update-list"]:
        print("Saved NSE's list: %d stocks." % update_list())
    else:
        raise Refused("Use: nse_rules.py status, or nse_rules.py update-list")


def run(main_function):
    """Run a tool; print a refusal as one plain sentence. 0 = done, 1 = refused or blocked."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")   # so ₹ prints on Windows
    try:
        code = main_function(sys.argv[1:])
    except Refused as e:
        print("REFUSED: %s" % e)
        code = 1
    sys.exit(code or 0)


if __name__ == "__main__":
    run(main)
