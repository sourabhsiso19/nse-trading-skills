---
name: nse-risk
description: Checks an NSE intraday order against the user's own limits and NSE rules, and answers PASS or BLOCK with reasons. Covers holidays, entry time, stop-loss, loss per trade and per day, number of trades, tick size, price band and trade-to-trade stocks. Use for "check my order", "is this inside my rules", "can I take this trade", "how much have I risked today", and always before an order is placed.
---

# nse-risk: PASS or BLOCK

A BLOCK is final for that order. Never argue with it, soften it, or edit the order or the limits to turn it into a PASS.

## Steps

`${CLAUDE_SKILL_DIR}` is the folder this file is in. On Windows use `py` or `python` if `python3` is not found.

1. For a real stock, refresh NSE's list once a day. If the download fails, carry on and mention what was not checked.

   ```bash
   python3 "${CLAUDE_SKILL_DIR}/nse_rules.py" update-list
   ```

2. Check the order that nse-budget saved, or give the numbers:

   ```bash
   python3 "${CLAUDE_SKILL_DIR}/risk_check.py"
   python3 "${CLAUDE_SKILL_DIR}/risk_check.py" --symbol ABC --entry 802 --stop 795 --target 816 --qty 72 --practice
   ```

   If the user gave no stop, leave `--stop` out so that the check blocks it. If they want a market order, add `--type market`; if they want to short, add `--side sell`. Add `--prev-close` and `--band` when known.

3. Start your answer with PASS or BLOCK. For a BLOCK, list every blocked line in plain words. For a PASS, give the loss at the stop. Then mention each NOT CHECKED line.

## The day's log

| Command | When |
| --- | --- |
| `risk_check.py taken` | the user says they took the trade that just passed |
| `risk_check.py closed ABC` | the user says they closed it |
| `risk_check.py today` | "how much have I risked today?" |
| `risk_check.py reset-practice` | empty the practice log before a demo |

Add `--practice` to `closed` and `today` in practice mode. Each trade counts at its full planned loss for the rest of the day, win or lose.

## Rules

- Use `--practice` for a demo, a lesson or a made-up stock, and say that you did. Never use it to get a real order past a closed market.
- PASS means "inside your limits". It is not a recommendation.
- These checks are for new trades. If the user wants to close a position, do not run a check and do not delay them.
- This skill never places an order.
