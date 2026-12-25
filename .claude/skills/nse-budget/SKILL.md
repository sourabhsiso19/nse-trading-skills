---
name: nse-budget
description: Works out how many shares of an NSE stock to buy so that the loss at the stop, including brokerage and taxes, stays inside the user's limit. Also saves the user's account size and loss limits. Use for "how many shares", "position size", "I can lose 500 on this trade", "my account is 1 lakh", "set my limits", or straight after nse-exit.
---

# nse-budget: how many shares

The stop decides the quantity: the further away it is, the fewer shares. The script counts charges as part of the loss. Never work out a quantity yourself.

## Steps

`${CLAUDE_SKILL_DIR}` is the folder this file is in. On Windows use `py` or `python` if `python3` is not found.

1. If the user states their account size or loss limits, save them first. Without saved limits the script uses example ones and says so.

   ```bash
   python3 "${CLAUDE_SKILL_DIR}/position_size.py" limits --capital 100000 --per-trade 500 --per-day 1500
   ```

   Other settings: `--trades 3`, `--min-reward-risk 1.5`, `--first-entry 09:35`, `--last-entry 14:30`, `--out-by 15:05`. Only change a limit when the user asks for it.

2. Size the plan that nse-exit saved:

   ```bash
   python3 "${CLAUDE_SKILL_DIR}/position_size.py"
   ```

   Or give the numbers: `--symbol ABC --entry 802 --stop 795 --target 816`, plus `--practice` for a demo or a made-up stock.

3. Tell the user the quantity, which limit decided it, and the total loss if the stop fills. If charges reduced the quantity, say by how much.
4. Offer the next step: nse-risk checks the order.

## Rules

- If the answer is zero shares, the trade does not fit. Say so. Never suggest raising a limit or tightening the stop to make it fit.
- The size uses the user's own cash. No margin or leverage.
- Charges are estimates from Zerodha's published intraday rates. `brokerage_pct` and `brokerage_cap` in `my-trades/limits.json` can be changed for another broker.
- Do not say whether a stock is worth buying.
- The order is saved in `my-trades/order.json`. This skill never places it.
