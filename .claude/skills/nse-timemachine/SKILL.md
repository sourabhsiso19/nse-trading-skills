---
name: nse-timemachine
description: Replays an NSE intraday buy plan 10,000 times from the stock's own past 5-minute candles and reports how often the target, the stop or neither came first, after charges. Use for "run Time Machine", "test this plan", "how often would this have worked", "backtest my stop and target", "is this trade worth it", or after nse-exit.
---

# nse-timemachine: test the plan on the past

The script runs the replays. Never estimate a chance yourself, and never change a number it printed.

## Steps

`${CLAUDE_SKILL_DIR}` is the folder this file is in. On Windows use `py` or `python` if `python3` is not found.

1. Test the plan that nse-exit saved:

   ```bash
   python3 "${CLAUDE_SKILL_DIR}/timemachine.py"
   ```

   Or give all four numbers:

   ```bash
   python3 "${CLAUDE_SKILL_DIR}/timemachine.py" --symbol INFY --entry 1100 --stop 1092 --target 1116
   ```

   If the user named a stock but gave no prices, ask for an entry, or offer to use the last close with a stop 1% below and a target 2% above. Say which prices you used.
2. Tell the user, in this order: target first, stop first, neither, the average result after costs, and the verdict. Say what 1R is in rupees.
3. Then give the real past days line. Point out when it covers few trades.

## Options

| Option | Meaning |
| --- | --- |
| `--practice` | the made-up stock ABC, needs no internet |
| `--date 2026-11-12 --at 10:15` | pretend it is a past day and time, using only candles from before it (about the last 60 trading days) |
| `--slippage 0.02` | percent lost on each side |
| `--runs 10000`, `--seed 7` | the same seed gives the same answer |

## Rules

- This describes the past 60 trading days. Never call it a prediction, a probability of profit or a win rate to expect.
- It cannot see news, results or a change in the market.
- Do not try different stops and targets until one looks good. If the user asks for that, warn that it fits the plan to the past.
- Do not say whether to take the trade.
- Candles come from Yahoo, because NSE's connectors have no 5-minute candles. If the script says a host is blocked, give the user its message.
