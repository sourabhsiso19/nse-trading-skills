---
name: nse-scanner
description: Scans NSE stocks for charts that match a fixed rule, such as a 20-day breakout, a bull flag, an oversold bounce, trading near the day's high or an opening range breakout, and saves a watchlist. Use for "scan the market", "find breakouts", "which Nifty 50 stocks are near the day high", "opening range breakout scan", "make a watchlist".
---

# nse-scanner: which charts match a rule

## Steps

`${CLAUDE_SKILL_DIR}` is the folder this file is in. On Windows use `py` or `python` if `python3` is not found.

1. Pick the scan:

   | Scan | Finds | Data |
   | --- | --- | --- |
   | `daily` | 20-day breakout, bull flag, back above the 20-day average, oversold, oversold bounce | NSE daily prices |
   | `near-high` | stocks close to today's high, on a trading day | NSE live prices, 1 to 3 minutes late |
   | `orb` | a 5-minute close above the 09:15 to 09:30 range | Yahoo 5-minute candles |

2. Run it:

   ```bash
   python3 "${CLAUDE_SKILL_DIR}/scan.py" daily --list nifty50
   ```

   `--list` takes `active` (the most traded stocks, default), `nifty50`, `nifty500` or symbols such as `"INFY,TCS"`. `nifty500` takes longer.
3. Say how many stocks matched, list them with the rule each one matched, and mention any that were skipped.
4. Offer the next step: nse-news for announcements, or nse-entry for one stock.

Other options: `--practice` for eight made-up stocks, `--date 2026-11-12 --at 10:15` to replay a past day with `orb`, `--within 0.5` for `near-high`.

## Rules

- A match means the chart fits a rule. It is not a reason to buy. Never rank matches as best, strongest or safest.
- Do not add stocks the script did not return.
- If the script cannot reach NSE and the user has NSE's own connectors in Claude, you may use them to show prices, but say that the scan itself did not run.
- For a class or a video, use `--practice` or a day more than 30 days old.
- The matches are saved in `my-trades/watchlist.json`.
