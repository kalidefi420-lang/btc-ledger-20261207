# BTC Ledger bot — EMA trend rider

[![BTC Ledger](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![Rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/kalidefi420-lang/btc-ledger-20261207/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![Reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/kalidefi420-lang/btc-ledger-20261207/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A trading bot for the [BTC Ledger bounty on make.fun](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4):
it trades ETH, SOL and RAY against BTC on 15-minute candles, starting from
1 BTC of paper money, and is scored on final BTC times (1 − worst drawdown).

## How it trades

- **Entry:** fast EMA(16) crosses above slow EMA(32) by at least 0.1%, then
  the price pulls back to within 1.5% above the slow EMA — buy 33% of total
  holdings. Entries only 13:00–21:00 UTC, after a 32-close warm-up.
- **Exit:** an 8% trailing stop from the position's peak, and nothing else.
- **Brake:** a 3.5% drawdown from the peak trims a third of the position
  once per dip, re-arming at 99.9% of the peak.
- **Cooldown:** one hour without re-entry after a trailing-stop exit.

The bot mirrors the replay's ledger in exact integers, so it never issues a
buy the replay would reject or sells what it does not hold. See
[STRATEGY.md](STRATEGY.md) for the full design.

## Run it

```sh
python3 main.py < candles.jsonl > decisions.jsonl
```

Python 3.13, standard library only, no network. One JSON candle per line on
stdin, one JSON decision per line on stdout, until end of input.
