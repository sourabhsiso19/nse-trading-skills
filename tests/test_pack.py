import datetime as dt
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from decimal import Decimal as D

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKILLS = ROOT / ".claude" / "skills"
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "shared"))
for p in SKILLS.iterdir():
    sys.path.append(str(p))
import alerts  # noqa: E402
import deals  # noqa: E402
import exit_plan  # noqa: E402
import news  # noqa: E402
import nse_market as market  # noqa: E402
import nse_rules as nse  # noqa: E402
import position_size  # noqa: E402
import results  # noqa: E402
import risk_check  # noqa: E402
import scan  # noqa: E402
import sync  # noqa: E402
import timemachine  # noqa: E402

LIMITS = dict(nse.EXAMPLE_LIMITS)
GOOD = {"symbol": "ABC", "entry": "802", "stop": "795", "target": "816", "qty": 63}


def at(text):
    return nse.Clock(dt.datetime.fromisoformat(text).replace(tzinfo=nse.IST))


MONDAY = at("2026-12-28 10:15")


def blocked(order=None, clock=MONDAY, trades=(), nse_list=None, **changes):
    rows, _, _ = risk_check.check(dict(GOOD, **(order or {})), dict(LIMITS, **changes), clock, trades, nse_list)
    return [name for ok, name, _ in rows if not ok]


class Rules(unittest.TestCase):
    def test_ticks(self):
        for price, tick in (("249.99", "0.01"), ("250", "0.05"), ("802", "0.05"), ("1000", "0.05"), ("1228", "0.10"),
                            ("5000", "0.10"), ("5000.5", "0.5"), ("10001", "1"), ("20001", "5")):
            self.assertEqual(nse.tick_for(D(price)), D(tick), price)

    def test_calendar(self):
        self.assertEqual(nse.closed_reason(dt.date(2026, 12, 25)), "Christmas")
        self.assertEqual(nse.closed_reason(dt.date(2026, 12, 26)), "Saturday")
        self.assertEqual(nse.closed_reason(dt.date(2026, 12, 28)), "")
        self.assertIn("2028", nse.closed_reason(dt.date(2028, 1, 3)))
        self.assertEqual(nse.next_trading_day(dt.date(2026, 12, 24)), dt.date(2026, 12, 28))
        self.assertTrue(all(dt.date.fromisoformat(d).weekday() < 5 for d in nse.HOLIDAYS))

    def test_clock_converts_to_ist(self):
        c = nse.Clock(dt.datetime(2026, 12, 28, 4, 45, tzinfo=dt.timezone.utc))
        self.assertEqual(c.now, dt.datetime(2026, 12, 28, 10, 15))

    def test_rupees(self):
        self.assertEqual([nse.rupees(D(x)) for x in ("500", "100000", "12345678.5", "-1500")],
                         ["₹500", "₹1,00,000", "₹1,23,45,678.50", "-₹1,500"])

    def test_charges_by_hand(self):
        # 63 bought at 802 (50,526) and sold at 795 (50,085); turnover 1,00,611
        # brokerage 15.1578+15.0255, exchange 3.0888, SEBI 0.1006, STT 12.5213, stamp 1.5158, GST 6.0071
        self.assertEqual(nse.charges(D(802), D(795), 63, LIMITS), D("53.42"))

    def test_brokerage_cap(self):
        small = dict(LIMITS, brokerage_cap=0)
        diff = nse.charges(D(1000), D(1000), 1000, LIMITS) - nse.charges(D(1000), D(1000), 1000, small)
        self.assertAlmostEqual(diff, D("47.20"), delta=D("0.01"))    # two orders x 20 + GST

    def test_symbols(self):
        self.assertEqual([nse.symbol_of(s) for s in ("reliance.ns", "M&M", "BAJAJ-AUTO", "20MICRONS")],
                         ["RELIANCE", "M&M", "BAJAJ-AUTO", "20MICRONS"])
        for bad in ("RELIANCE.BO", "", "A B", "../x"):
            self.assertRaises(nse.Refused, nse.symbol_of, bad)

    def test_bad_limits_refused(self):
        for bad in ({"max_loss_per_trade": 2000}, {"capital": 0}, {"last_entry": "15:20"}, {"cash_buffer_pct": 100},
                    {"capital": "nan"}):
            self.assertRaises(nse.Refused, nse.check_limits, dict(LIMITS, **bad))


class Exit(unittest.TestCase):
    def test_document_example(self):
        p, _ = exit_plan.plan("ABC", "802", high="800", low="790")
        self.assertEqual((D(p["stop"]), D(p["target"]), D(p["risk"])), (795, 816, 7))

    def test_stop_rounds_down_to_tick(self):
        p, _ = exit_plan.plan("ABC", "1228", stop="pct:1")
        self.assertEqual(D(p["stop"]), D("1215.7"))             # 1215.72 down to a 0.10 step

    def test_refusals(self):
        for kw in (dict(entry="802", stop="802"), dict(entry="802", stop="810"), dict(entry="802", stop="801.9"),
                   dict(entry="802"), dict(entry="802.03", stop="795"), dict(entry="802", stop="795", target="800"),
                   dict(entry="802", stop="795", high="800"), dict(entry="-5", stop="1"), dict(entry="x", stop="1"),
                   dict(entry="802", stop="795", prev_close="750", band="5"),
                   dict(entry="802", stop="795", prev_close="770", band="5")):
            with self.assertRaises(nse.Refused, msg=str(kw)):
                exit_plan.plan("ABC", **kw)


class Budget(unittest.TestCase):
    def test_example(self):
        rows, before = position_size.size(D(802), D(795), LIMITS)
        self.assertEqual([r[2] for r in rows], [63, 93, 99, 112])
        self.assertEqual(before, 71)

    def test_largest_quantity_that_fits(self):
        for entry, stop in (("802", "795"), ("120.5", "119"), ("4010", "3950.5"), ("50", "49.95"), ("802", "100")):
            entry, stop = D(entry), D(stop)
            q = position_size.size(entry, stop, LIMITS)[0][0][2]
            loss = lambda n: position_size.loss_at_stop(entry, stop, n, LIMITS)[2]  # noqa: E731
            self.assertTrue(q == 0 or loss(q) <= 500)
            self.assertGreater(loss(q + 1), 500)

    def test_open_trades_use_cash(self):
        self.assertEqual(position_size.size(D(802), D(795), LIMITS, D(89000))[0][3][2], 1)
        self.assertEqual(position_size.size(D(802), D(795), LIMITS, D(95000))[0][3][2], 0)


class Risk(unittest.TestCase):
    trade = {"symbol": "XYZ", "entry": "100", "qty": 10, "loss_at_stop": "490", "open": False}

    def test_good_order_passes(self):
        self.assertEqual(blocked(), [])

    def test_each_rule_blocks_alone(self):
        for expected, order, kw in (
                ("Loss per trade", {"qty": 64}, {}),
                ("Stop-loss", {"stop": None}, {}),
                ("Stop-loss", {"stop": "802"}, {}),
                ("Reward:risk", {"target": "809"}, {}),
                ("Reward:risk", {"target": None}, {}),
                ("Tick size", {"entry": "802.03"}, {}),
                ("Long only", {"side": "sell"}, {}),
                ("Limit order", {"type": "market"}, {}),
                ("Fresh plan", {"date": "2026-12-24"}, {}),
                ("Price band", {"prev_close": "770", "band": "5"}, {}),
                ("Blocked list", {}, {"blocked_symbols": ["abc"]}),
                ("Market day", {}, {"clock": at("2026-12-26 10:15")}),
                ("Market day", {}, {"clock": at("2026-12-25 10:15")}),
                ("Entry time", {}, {"clock": at("2026-12-28 09:34")}),
                ("Entry time", {}, {"clock": at("2026-12-28 14:31")}),
                ("Trades per day", {}, {"trades": [self.trade] * 3, "max_loss_per_day": 5000}),
                ("Loss per day", {}, {"trades": [dict(self.trade, loss_at_stop="1010")]}),
                ("Duplicate", {}, {"trades": [dict(self.trade, symbol="ABC", open=True)]}),
                ("Cash", {}, {"trades": [dict(self.trade, qty=500, open=True)]}),
                ("Order value", {}, {"max_order_value": 50000})):
            self.assertEqual(blocked(order, **kw), [expected], (expected, order))

    def test_nse_list(self):
        def lst(**k):
            return {"downloaded": risk_check.dt_today(), "stocks": {"ABC": dict(
                {"series": "EQ", "band": "20", "remark": ""}, **k)}}
        self.assertEqual(blocked(nse_list=lst()), [])
        self.assertEqual(blocked(nse_list=lst(series="BE")), ["Series"])
        self.assertEqual(blocked(nse_list=lst(remark="GSM STAGE - I")), ["Surveillance"])
        self.assertEqual(blocked({"symbol": "NOTREAL"}, nse_list=lst()), ["NSE list"])
        old = dict(lst(series="BE"), downloaded="2026-01-01")
        self.assertEqual(blocked(nse_list=old), [])             # stale list is ignored, and reported


class Commands(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def run_tool(self, tool, *args, code=0):
        script = next(SKILLS.glob("*/%s.py" % tool))
        r = subprocess.run([sys.executable, str(script), *args], cwd=self.dir.name,
                           capture_output=True, encoding="utf-8",
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        self.assertEqual(r.stderr, "")
        return r.stdout

    def test_webinar_flow(self):
        self.run_tool("position_size", "limits", "--capital", "1,00,000", "--per-trade", "500", "--per-day", "1500")
        self.assertIn("₹816", self.run_tool("exit_plan", "--symbol", "ABC", "--entry", "802", "--range-high", "800",
                                            "--range-low", "790", "--practice"))
        self.assertIn("QUANTITY: 63 shares", self.run_tool("position_size"))
        self.assertIn("PASS: buy 63 ABC", self.run_tool("risk_check"))
        big = ("--symbol", "ABC", "--entry", "802", "--stop", "795", "--target", "816", "--qty", "72", "--practice")
        self.assertIn("BLOCK", self.run_tool("risk_check", *big, code=1))
        self.run_tool("risk_check", "taken", code=1)            # a blocked order cannot be logged
        self.run_tool("risk_check")
        self.run_tool("risk_check", "taken")
        self.run_tool("risk_check", "taken", code=1)            # and a pass is logged only once
        self.assertIn("1 of 3 trades", self.run_tool("risk_check", "today", "--practice"))
        self.assertIn("0 of 3 trades", self.run_tool("risk_check", "today"))   # practice stays separate
        self.assertIn("closed", self.run_tool("risk_check", "closed", "ABC", "--practice"))
        self.run_tool("risk_check", "reset-practice")
        self.assertIn("0 of 3 trades", self.run_tool("risk_check", "today", "--practice"))

    def test_zero_shares_clears_the_old_order(self):
        self.run_tool("position_size", "--symbol", "ABC", "--entry", "802", "--stop", "795", "--target", "816")
        self.run_tool("position_size", "--symbol", "ABC", "--entry", "802", "--stop", "100", "--target", "3000", code=1)
        self.run_tool("risk_check", code=1)


    def test_practice_flow_all_day(self):
        """Scanner, News, Entry, Exit, Time Machine, Budget, Risk and Alerts on made-up stock ABC. No internet."""
        self.assertIn("ABC", self.run_tool("scan", "orb", "--practice"))
        self.assertIn("order won", self.run_tool("news", "--practice"))
        self.assertIn("WAITING", self.run_tool("entry", "ABC", "--practice", "--at", "09:57"))
        self.assertIn("TRIGGERED", self.run_tool("entry", "ABC", "--practice", "--at", "10:00"))
        self.assertIn("₹816", self.run_tool("exit_plan", "--from-entry"))
        first = self.run_tool("timemachine", "--runs", "500")
        self.assertEqual(first, self.run_tool("timemachine", "--runs", "500"))
        self.assertIn("QUANTITY: 63 shares", self.run_tool("position_size"))
        self.assertIn("PASS", self.run_tool("risk_check"))
        self.run_tool("alerts", "from-plan")
        self.assertNotIn("ALERT:", self.run_tool("alerts", "check", "--practice", "--at", "10:30"))
        self.assertIn("stop-loss", self.run_tool("alerts", "check", "--practice", "--at", "11:20"))
        self.assertNotIn("ALERT:", self.run_tool("alerts", "check", "--practice", "--at", "11:25"))   # rings once
        self.assertIn("+12.0%", self.run_tool("results", "quarters", "ABC", "--practice"))
        self.assertIn("RIVERSTONE", self.run_tool("deals", "--practice"))


def flat_day(price=100.0, **changes):
    """76 five-minute candles at one price; changes maps s5=(open, high, low, close)."""
    bars = {s: (price, price, price, price, 1000) for s in range(75)}
    bars.update({int(k[1:]): v + (1000,) for k, v in changes.items()})
    return bars


class Market(unittest.TestCase):
    def test_breakout_needs_a_close_above(self):
        day = dict(s0=(100, 101, 99, 100))
        self.assertIsNone(market.breakout(flat_day(s6=(100, 103, 100, 100.5), **day), LIMITS)[0])   # a wick only
        slot, high, low = market.breakout(flat_day(s6=(100, 103, 100, 102), **day), LIMITS)
        self.assertEqual((slot, high, low), (6, 101, 99))

    def test_practice_symbols_and_unfinished_candles(self):
        clock = nse.Clock(practice=True, at="10:02")
        self.assertEqual(max(market.candles("ABC", clock)[clock.date]), 8)     # 09:55-10:00 is the last finished one
        self.assertRaises(nse.Refused, market.candles, "RELIANCE", clock)

    def test_scanner_rules(self):
        def rows(closes):
            return [("d%d" % i, c, c, c, c, 1) for i, c in enumerate(closes)]
        self.assertIn("20-day breakout", scan.setups(rows([100] * 21 + [101])))
        self.assertEqual(scan.setups(rows([100] * 24)), [])
        self.assertTrue(any("oversold (" in x for x in scan.setups(rows(range(130, 100, -1)))))
        self.assertAlmostEqual(scan.rsi([1, 2] * 7 + [1]), 50.0)

    def test_replay_counts_the_stop_when_both_are_touched(self):
        pool = {s: [(1.05, 0.95, 1.0)] for s in range(1, 70)}
        self.assertEqual(timemachine.replay(pool, 5, 70, 100, 99, 102, 100, 7)[:2], (0, 100))
        pool = {s: [(1.05, 1.0, 1.0)] for s in range(1, 70)}
        self.assertEqual(timemachine.replay(pool, 5, 70, 100, 99, 102, 100, 7)[:2], (100, 0))
        pool = {s: [(1.0, 1.0, 1.0)] for s in range(1, 70)}
        self.assertEqual(timemachine.replay(pool, 5, 70, 100, 99, 102, 100, 7), (0, 0, [100] * 100))

    def test_alerts(self):
        q = {"price": 100, "high": 105, "low": 98, "prev_close": 99, "time": "", "today": True}
        above = alerts.make("above", MONDAY, "ABC", "104", quote=q)
        self.assertIsNone(alerts.hit(above, MONDAY, q))                         # touched before the alert was set
        self.assertIsNotNone(alerts.hit(dict(above, high=103), MONDAY, q))      # touched since
        self.assertIsNone(alerts.hit(dict(above, high=103), MONDAY, dict(q, today=False)))
        self.assertIsNotNone(alerts.hit(alerts.make("below", MONDAY, "ABC", "100"), MONDAY, q))
        self.assertIsNotNone(alerts.hit(alerts.make("time", MONDAY, at="10:15"), MONDAY, None))
        self.assertIsNone(alerts.hit(alerts.make("time", MONDAY, at="10:16"), MONDAY, None))

    def test_news_names_and_tags(self):
        self.assertEqual(news.key("Hindustan Construction Company Limited"), news.key("Hindustan Construction Co. Ltd."))
        self.assertEqual(news.tag("Trading Window", "results"), ("routine", False))
        self.assertEqual(news.tag("Bagging/Receiving of orders/contracts", "")[0], "order won")

    def test_results(self):
        self.assertEqual([results.change(*x) for x in ((112, 100), (5, -1), (-1, 5), (None, 1))],
                         ["+12.0%", "loss to profit", "profit to loss", "-"])
        self.assertEqual(results.quarter_name("2026-09-30"), "Q2 FY27 (Jul-Sep 2026)")
        self.assertEqual(results.quarter_name("2026-03-31"), "Q4 FY26 (Jan-Mar 2026)")
        xml = ('<x xmlns:n="u"><n:Symbol contextRef="OneD">ABC</n:Symbol>'
               '<n:RevenueFromOperations contextRef="FourD">900</n:RevenueFromOperations>'
               '<n:RevenueFromOperations contextRef="OneD">500</n:RevenueFromOperations></x>')
        self.assertEqual(results.read_filing(xml)["revenue"], 500)              # the quarter, not the year to date
        self.assertRaises(nse.Refused, results.open_filing, "https://nseindia.com.evil.example/a.xml")

    def test_deals(self):
        d = [dict(kind="bulk", date="2026-12-24", symbol="ABC", who=w, side=s, qty=q, price=10.0)
             for w, s, q in (("X FUND", "BUY", 100), ("X FUND", "SELL", 40), ("X OTHER", "SELL", 100))]
        self.assertEqual(sorted(r[0] for r in deals.net(d)), [-1000, 600])
        self.assertEqual(deals.related(d), ["ABC (X)"])
        self.assertEqual(deals.read([{"Date": "NO RECORDS"}], "block"), [])


class Repo(unittest.TestCase):
    def test_copies_and_zips_match(self):
        for skill in SKILLS.iterdir():
            for name in sync.shared_files(skill.name):
                self.assertEqual((skill / name).read_bytes(), (ROOT / "shared" / name).read_bytes(),
                                 "run shared/sync.py")
            with zipfile.ZipFile(ROOT / "downloads" / (skill.name + ".zip")) as z:
                files = {f.name: f.read_bytes() for f in skill.iterdir() if f.is_file()}
                self.assertEqual({n.split("/")[1]: z.read(n) for n in z.namelist()}, files, "run shared/make_zips.py")

    def test_skill_headers(self):
        for skill in SKILLS.iterdir():
            head = (skill / "SKILL.md").read_text(encoding="utf-8").split("---")[1]
            self.assertIn("name: %s\n" % skill.name, head)
            self.assertLess(len(re.search(r"description: (.*)", head).group(1)), 1024)


if __name__ == "__main__":
    unittest.main()
