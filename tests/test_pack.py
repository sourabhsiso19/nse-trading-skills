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
for p in ("nse-exit", "nse-budget", "nse-risk"):
    sys.path.insert(0, str(SKILLS / p))
import exit_plan  # noqa: E402
import nse_rules as nse  # noqa: E402
import position_size  # noqa: E402
import risk_check  # noqa: E402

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
        skill = {"exit_plan": "nse-exit", "position_size": "nse-budget", "risk_check": "nse-risk"}[tool]
        r = subprocess.run([sys.executable, str(SKILLS / skill / (tool + ".py")), *args], cwd=self.dir.name,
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


class Repo(unittest.TestCase):
    def test_copies_and_zips_match(self):
        master = (ROOT / "shared" / "nse_rules.py").read_bytes()
        for skill in SKILLS.iterdir():
            self.assertEqual((skill / "nse_rules.py").read_bytes(), master, "run shared/sync.py")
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
