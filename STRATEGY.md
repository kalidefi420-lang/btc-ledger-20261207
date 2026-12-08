# BTC Ledger bot — strategy

## The competition

Trade ETH, SOL and RAY against BTC on 15-minute candles. The bot starts with
1 BTC of paper money, answers each candle with buy / sell / hold plus a
position size (at least 20% of total holdings), pays 0.3% per trade, and is
scored on the unseen final window as final BTC times (1 − worst drawdown).
Only three places pay, so the bot is built for robustness on unseen data,
not for a practice-window record.

## The design: ride the wave, guard the downside

Alts quoted in BTC trend in long slow waves. The score multiplies final
wealth by (1 − drawdown), so a bot that captures most of an up-wave while
cutting its worst fall is worth more than a bot that squeezes the last
percent out of the practice window and then gives it back.

- **Entry — EMA trend with a pullback.** Per asset, fast EMA(16) must cross
  above slow EMA(32) by at least 0.1%. The cross starts a pullback wait of
  up to 24 steps: the bot buys 33% of total holdings only when the price
  pulls back to within 1.5% above the slow EMA. Buying the pullback instead
  of the breakout avoids chasing the top of a spike.
- **Entries only 13:00–21:00 UTC.** The pullback wait does not advance
  outside those hours, so no entry is taken on thin overnight moves.
- **Warm-up.** No trading before 32 closes per asset, so both EMAs are
  formed from real data.
- **Exit — 8% trailing stop only.** Once in, the bot exits only when the
  close falls 8% from the position's peak. No cross-down exit (whipsaws),
  no profit-taking (cuts winners).
- **Drawdown brake — 3.5% / 33%.** When total holdings fall 3.5% from
  their peak the bot trims a third of the position, once per dip; the brake
  re-arms when total holdings recover to 99.9% of the peak. The brake keys
  on the whole book's drawdown, not one asset's price, so a single asset's
  dip cannot shake the bot out of a position the book as a whole still
  holds profitably.
- **Cooldown.** One hour without re-entry after a trailing-stop exit, so
  the bot cannot buy straight back into an asset that just fell 8%.

## The ledger mirror

The bot tracks the replay's ledger in exact integers (pBTC): BTC balance,
each position in 10^-12 units, pending orders and their fills at the next
open, with the 0.3% fee applied exactly as the replay applies it. A buy is
only issued when the spend fits the balance less the spend of buys still
waiting to fill, so no order is ever rejected for insufficient BTC, and a
sell never exceeds the position held. All decisions are deterministic —
no randomness, no network, standard library only — so the two grading runs
give byte-identical action logs.

## Why so few trades

Three trades on the practice window is deliberate. At 0.3% per trade,
churn is the enemy: a strategy that trades 30 times needs to be right
30 times just to pay its fees. This bot waits for a confirmed trend,
enters on a pullback, and then lets the wave run, which is what keeps
both the fee bill and the drawdown small.
