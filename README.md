# TrendRider v3 — BTC Ledger bot

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![make.fun rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/kalidefi420-lang/btc-ledger-20261207/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![make.fun reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/kalidefi420-lang/btc-ledger-20261207/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A trading bot for make.fun's "BTC Ledger: Trade 3 Assets, Keep the Most BTC"
bounty ($50, 3 places; closes Dec 11 2026, 15:30 Tehran). It trades ETH, SOL
and RAY against BTC on 15-minute candles, starting from 1.0 BTC of paper
money. Score = final BTC x (1 - worst drawdown), graded on the unseen
Dec 11-14 window.

## The idea

Fifteen-minute crypto has ~zero gross trend edge and negative net edge after
the 0.3% fee per trade, so the bot makes very few, very slow decisions and
spends its whole budget on not losing: ride confirmed uptrends, enter on a
pullback instead of chasing, exit only on a wide trailing stop, and trim every
position once when the whole book falls 3.5% from its peak — and only open
new positions during US market hours (13:00-21:00 UTC). Three slow decisions
beat sixty clever ones.

## Rules

- Buy 33% of holdings when fast EMA(16) > slow EMA(32) x 1.001 and the close
  is no more than 1.5% above the slow EMA (pullback entry), after a 32-close
  warm-up. If the uptrend persists 24 steps while extended, buy anyway.
- Entries only 13:00-21:00 UTC. Exits and the brake still fire outside
  those hours.
- Sell 100% only when the close falls 8% below the position's peak close
  (trailing stop). No cross-down exit, no profit-taking.
- Drawdown brake: when total holdings fall 3.5% below their peak, sell 33%
  of total holdings of every held asset, once per dip; re-arms at 99.9% of
  peak.
- Exact integer pBTC ledger math, deterministic, stdlib only, no network.

## Verified results

- `makefun grade-local` (official kit grader, process driver): **1.055425**
  (final BTC 1.084407, worst drawdown 2.67%, 3 trades: ETH 1, SOL 1, RAY 1,
  0 of 864 decisions rejected). L1 regrade reproduced byte for byte.
- Stress-tested across split, reversed, down, flat, noisy and bootstrap
  windows; see STRATEGY.md for the full research and backtest log.
