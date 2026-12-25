---
name: nse-alerts
description: Sets price and time alerts for NSE stocks and rings when a stop, target, price or out-by time is reached. Use for "alert me at 1250", "tell me when it hits my stop", "watch my trade", "remind me to exit at 3 pm", "set alerts from my plan". Never places an order.
---

# nse-alerts: tell me when it gets there

## Steps

`${CLAUDE_SKILL_DIR}` is the folder this file is in. On Windows use `py` or `python` if `python3` is not found.

1. Set the alerts. From the plan nse-exit saved (stop, target and out-by time):

   ```bash
   python3 "${CLAUDE_SKILL_DIR}/alerts.py" from-plan
   ```

   Or one at a time: `add RELIANCE above 1250`, `add RELIANCE below 1200`, `add time 14:55 "ten minutes left"`.
2. Nothing is checked until you run `check` (once) or `watch` (every minute). Ask which the user wants, and run `watch` in the background if you can.
3. When an alert rings, tell the user at once: which one, the price and the time.

Other commands: `list`, `clear`. For a demo use `check --practice --at 11:20` with the made-up stock ABC.

## Phone alerts (optional)

The script also sends to Telegram when `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` are set as environment variables. Never ask the user to paste a token into the chat.

## Rules

- **An alert is not a stop-loss.** It can be late or fail. Tell the user to place the real stop-loss order with their broker.
- Prices come from NSE and are 1 to 3 minutes late.
- `watch` stops when the computer sleeps or the session closes. A browser session can stop when it is idle, so a computer is the better place for it.
- Alerts are for one day only.
- This skill never places, changes or cancels an order.
