---
name: nse-bigmoney
description: Shows the large bulk and block deals reported by NSE, by buyer and seller name, and leaves out names that bought and sold the same amount. Use for "what are big investors buying", "bulk deals today", "block deals", "did any fund sell DMART", "track this investor". A big buyer is not a reason to copy.
---

# nse-bigmoney: who made the large trades

A bulk deal is more than 0.5% of a company's shares traded by one client in a day. A block deal is one large trade in a special window.

## Steps

`${CLAUDE_SKILL_DIR}` is the folder this file is in. On Windows use `py` or `python` if `python3` is not found.

1. Run it:

   ```bash
   python3 "${CLAUDE_SKILL_DIR}/deals.py"
   ```

   `--who "name"` follows one buyer or seller, `--stock DMART` shows one stock, `--practice` uses invented deals.
2. Give the date first, then the largest net buyers and sellers with the rupee value.
3. If the script says a deal may be one group moving its own shares, say so before anything else about that deal.

## Rules

- NSE's file holds only the latest day. Each run adds that day to `my-trades/deals.json`, so history grows only on days the user runs it. Never describe a trend from one day.
- The trade is already done and the reason is not disclosed. Never suggest copying it.
- A net buy in this list is not the investor's full holding.
- NSE's insider trading feed was out of date when this skill was built, so insider trades are not included. Say so if asked.
