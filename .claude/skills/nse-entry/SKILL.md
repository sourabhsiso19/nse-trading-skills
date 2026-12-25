---
name: nse-entry
description: Watches one NSE stock for an opening range breakout and answers WAITING, TRIGGERED or EXPIRED, using completed 5-minute candles only. Use for "has it broken out", "is my entry triggered", "watch RELIANCE for a breakout", "opening range of INFY", "can I still enter".
---

# nse-entry: is it time yet

The opening range is the high and low from 09:15 to 09:30 IST. The entry triggers when a 5-minute candle closes above the high.

## Steps

`${CLAUDE_SKILL_DIR}` is the folder this file is in. On Windows use `py` or `python` if `python3` is not found.

1. Check once:

   ```bash
   python3 "${CLAUDE_SKILL_DIR}/entry.py" RELIANCE
   ```

   To keep checking every minute, add `--watch`. It needs this session to stay open.
2. Give the state first, then the reason:
   - **WAITING**: no close above the range yet.
   - **TRIGGERED**: a candle closed above it, inside the user's entry times.
   - **EXPIRED**: the price fell back, or it is too late to enter today.
3. If it triggered, offer nse-exit, which can read the saved entry with `--from-entry`.

Other options: `--practice --at 10:00` for the made-up stock ABC, `--date 2026-11-12 --at 10:15` to replay a past day.

## Rules

- TRIGGERED means the rule was met. It is not advice to buy.
- Never call an entry early because the price is close.
- Never chase an EXPIRED entry.
- Candles come from Yahoo and can be a few minutes late. Ask the user to compare the price with their broker's screen before acting. If NSE's live connector is available, you can compare with that too.
- Long trades only. This skill never places an order.
