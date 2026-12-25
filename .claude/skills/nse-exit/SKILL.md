---
name: nse-exit
description: Sets the stop-loss and target for an NSE intraday buy before entry, rounded to valid NSE prices and checked against the day's price band. Use for "where should my stop be", "set my stop and target", "plan my exit", "what is my risk reward", or when someone gives an NSE entry price and wants an exit plan.
---

# nse-exit: decide the way out before you go in

The script does the arithmetic. Never work out a stop, target or tick size yourself, and never change a number the script printed.

## Steps

1. Get the symbol, the planned entry, and one way to place the stop. The default is the middle of the opening range (the high and low from 09:15 to 09:30 IST). Ask only for what is missing.
2. Run the script. `${CLAUDE_SKILL_DIR}` is the folder this file is in. On Windows use `py` or `python` if `python3` is not found.

   ```bash
   python3 "${CLAUDE_SKILL_DIR}/exit_plan.py" --symbol ABC --entry 802 --range-high 800 --range-low 790
   ```

   If nse-entry has just found a breakout, use `--from-entry` alone instead. It reads the stock, price and range.

3. Tell the user the stop, target, risk per share, reward:risk and out-by time in two or three plain sentences, then any Note lines.
4. Offer the next step: nse-budget works out how many shares, or nse-timemachine tests the plan first.

## Options

| Option | Meaning |
| --- | --- |
| `--stop mid` / `low` / `pct:1` / `795` | middle of the range (default), range low, 1% below entry, or an exact price |
| `--target 2R` / `816` | twice the risk (default), or an exact price |
| `--prev-close 790 --band 10` | also check today's circuit limits |
| `--tick 0.10` | only if the broker shows a different tick size |
| `--practice` | pretend it is 10:15 on the next trading day |

Use `--practice` for a demo, a lesson or a made-up stock, and say that you did. Do not use it to get around a closed market for a real trade.

## Rules

- Long trades only. If asked for a short, say this pack does not support it.
- If the script says REFUSED, give the reason and stop. Do not adjust the numbers to get a result.
- Do not say whether a stock is worth buying, and do not predict where it will go.
- Never move a stop further away after entry.
- The plan is saved in `my-trades/plan.json` in the current folder.
