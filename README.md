# NSE trading skills for Claude

Ten skills that make Claude follow your own trading rules on NSE intraday trades. You type a normal sentence, and a script does the arithmetic.

| Skill | Question it answers | Needs live data |
| --- | --- | --- |
| **nse-scanner** | Which charts match a rule? | NSE, Yahoo |
| **nse-news** | What did the company tell the exchange? | NSE |
| **nse-entry** | Has it broken out: waiting, triggered or expired? | Yahoo |
| **nse-exit** | Where do I get out? Sets the stop-loss and target before you buy. | No |
| **nse-timemachine** | How did this plan do on past days, replayed 10,000 times? | Yahoo |
| **nse-budget** | How many shares? Keeps the loss, charges included, inside your limit. | No |
| **nse-risk** | Am I breaking my own rules? Answers PASS or BLOCK, with reasons. | No |
| **nse-alerts** | Has it reached my stop, target or out-by time? | NSE |
| **nse-analyst** | What changed in the quarterly results? | NSE, Yahoo |
| **nse-bigmoney** | Who made the large bulk and block deals? | NSE |

Every skill has a practice mode with made-up stocks. It needs no internet.

They know the NSE calendar, IST, tick sizes, price bands and intraday charges. They never place an order and never tell you what to buy.

**Education only, not investment advice.** SEBI found that [7 out of 10 individual intraday traders in the cash segment lose money](https://www.sebi.gov.in/media-and-notifications/press-releases/jul-2024/sebi-study-finds-that-7-out-of-10-individual-intraday-traders-in-equity-cash-segment-make-losses_84948.html). These skills add discipline, not an edge.

## Install

Pick one way.

### A. In your browser (paid Claude plan and a free GitHub account)

1. Click **Fork** at the top of this page, then **Create fork**. You now have your own copy.
2. Open [claude.ai/code](https://claude.ai/code), sign in, and connect GitHub when it asks.
3. Choose your copy of `nse-trading-skills` in the repository selector.
4. Paste the first prompt from "Try it" below.

### B. On your computer (paid Claude plan)

You need Python 3.8 or newer. Open Claude Code, in the desktop app's Code tab or a terminal, and paste:

```
Install the skills from https://github.com/sourabhsiso19/nse-trading-skills
Read the code first and tell me if anything looks unsafe. Then copy all ten
folders inside .claude/skills into the .claude/skills folder in my home directory.
```

Start a new session and type `/nse`. The ten skills should appear.

In the terminal version you can use this instead:

```
/plugin marketplace add sourabhsiso19/nse-trading-skills
/plugin install nse-trading-skills@nse-trading-skills
```

### C. In the normal Claude app (Free plan too)

1. Download [nse-exit.zip](downloads/nse-exit.zip), [nse-budget.zip](downloads/nse-budget.zip) and [nse-risk.zip](downloads/nse-risk.zip). Do not unzip them. The other seven are in [downloads](downloads).
2. Follow Claude's guide to [upload a skill](https://support.claude.com/en/articles/12512180-use-skills-in-claude), once for each file. Code execution must be on in Settings.
3. Do the whole "Try it" exercise in one chat. Saved limits may not carry over to a new chat.

The Claude app may block the market data sites. If it does, use the other skills in practice mode, or use A or B.

## Try it

ABC is a made-up stock, so these work on any day, even when the market is closed.

| Paste this | You should see |
| --- | --- |
| Practice mode. My account is 1 lakh. I can lose 500 on a trade and 1,500 in a day. Save these limits. | Limits saved |
| Practice mode. I plan to buy ABC at 802. The opening range was 790 to 800. Set my stop and target. | Stop ₹795, target ₹816 |
| How many shares can I buy? | 63 shares, about ₹494 lost if the stop fills |
| Check this order against my rules. | PASS |
| Practice mode. Check 72 shares of ABC at 802, stop 795, target 816. | BLOCK: the loss would be about ₹565 |
| Practice mode. Check 20 shares of ABC at 802 with no stop-loss. | BLOCK: no stop-loss |

**Why 63 and not 71?** ₹500 ÷ ₹7 is 71 shares. But brokerage and taxes on 71 shares are about ₹60, so the real loss would be about ₹557. The skill counts the charges.

### The other seven skills

| Paste this | You should see |
| --- | --- |
| Practice mode. Scan for opening range breakouts. | 5 of 8 made-up stocks match, ABC among them |
| Practice mode. Any news on ABC? | An order win and a board meeting |
| Practice mode. It is 10:00. Has ABC broken out? | TRIGGERED at ₹802 |
| Practice mode. Run Time Machine on ABC: buy 802, stop 795, target 816. | Target first 10.9%, stop first 47.5%, a losing plan |
| Practice mode. Set alerts from my plan, then check them at 11:20. | The stop-loss alert rings |
| Practice mode. Explain ABC's results. | Sales up 12.0%, profit up 0.5%, margin down from 20.0% to 18.0% |
| Practice mode. Show the big deals. | Two net buyers, two net sellers, one left out |

Practice mode pretends it is 10:15 on the next trading day. Without it, nse-risk blocks every order while the NSE is closed.

## Turn on market data

On your computer there is nothing to set up. In the browser, Claude blocks most websites until you allow them:

1. On [claude.ai/code](https://claude.ai/code), open the environment selector and edit your environment.
2. Under **Network access** choose **Limited**, and leave **Allow package managers** ticked. An older version of the app calls this **Custom**.
3. Add these under **Allowed domains**, one per line, and save:

   ```
   mcp.nseindia.in
   nsearchives.nseindia.com
   query1.finance.yahoo.com
   ```

4. Start a new session.

| Source | Used for |
| --- | --- |
| [NSE's own MCP servers](https://mcp.nseindia.in) | Daily prices, live prices (1 to 3 minutes late), splits and bonuses |
| NSE's public files | Announcements, result filings, bulk and block deals, index lists |
| Yahoo Finance (unofficial) | 5-minute candles for about the last 60 trading days, and past quarters. NSE's servers have neither. |

NSE says its MCP data is not meant for real-time trading, investment advice or commercial products.

### Optional: ask NSE questions directly

The skills reach NSE by themselves. If you also want to ask Claude things like "what did INFY close at", add NSE's connectors:

- **Claude app or browser:** open [Connectors](https://claude.ai/customize/connectors), choose **Add custom connector**, and paste `https://mcp.nseindia.in/bhavcopy/cm/mcp` for past prices. Repeat with `https://mcp.nseindia.in/cmmkt/mcp` for live prices. No sign-in is needed.
- **Claude Code in a terminal:**

  ```
  claude mcp add --transport http nse-history https://mcp.nseindia.in/bhavcopy/cm/mcp
  claude mcp add --transport http nse-live https://mcp.nseindia.in/cmmkt/mcp
  ```

## Your limits

Claude saves your limits and trade log in a `my-trades` folder. Git ignores that folder, so your numbers are not uploaded with your code. Until you set limits, the skills use the example ones and say so.

| Setting | Example |
| --- | --- |
| Account, loss per trade, loss per day | ₹1,00,000, ₹500, ₹1,500 |
| Trades per day | 3 |
| Minimum reward:risk, before charges | 1.5 |
| New trades between | 09:35 and 14:30 IST |
| Out by | 15:05 IST. Set it earlier than your broker's auto square-off. |

## What it does not do

- No short selling, F&O, margin or market orders.
- A stop can fill at a worse price than planned, so a real loss can be bigger than shown.
- Time Machine describes the past 60 trading days. It is not a prediction.
- Alerts can be late and are not a stop-loss order. They are checked only while Claude is watching, so keep the session open.
- NSE's announcements file covers recent hours, and its deals file covers one day.
- Charges are estimates from Zerodha's published rates. Check your broker's contract note.
- For a real stock, nse-risk needs NSE's daily list to spot trade-to-trade and GSM stocks. If it cannot download the list, it says "NOT CHECKED". It does not check the ASM list.
- NSE sets a stock's tick size from last month's closing price. The skill uses your entry price, which differs only if the stock has just crossed a boundary such as ₹1,000.
- The holiday list covers 2026 and 2027.

## Sources

Checked on 25 December 2026: NSE circulars for [2026 holidays](https://nsearchives.nseindia.com/content/circulars/FAOP71777.pdf), [2027 holidays](https://nsearchives.nseindia.com/content/circulars/CMTR78111.pdf), [market hours from 7 December 2026](https://nsearchives.nseindia.com/content/circulars/CMTR77754.pdf) and [tick sizes](https://nsearchives.nseindia.com/content/circulars/CMTR67133.pdf), and Zerodha's page on [exchange charges](https://support.zerodha.com/category/account-opening/resident-individual/ri-charges/articles/exchange-transaction-charges).

## Change it

Ask Claude to edit the skills in your copy. NSE facts live in `shared/nse_rules.py` and data sources in `shared/nse_market.py`. After changing anything, run:

```
python3 shared/sync.py
python3 shared/make_zips.py
python3 -m unittest discover -s tests
```

## Coming next

A Broker skill. For now you place every order yourself.

## Credit

The approach and the jobs these skills do come from [day-trader-skill](https://github.com/jakeschincariol/day-trader-skill) by Jake Schincariol (MIT). The code and instructions here were written for NSE. [MIT License](LICENSE).
