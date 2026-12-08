# BTC Ledger bot: EMA trend rider with pullback entries, a trailing-stop exit
# and a drawdown brake. Python 3.13, standard library only, deterministic.
#
# The idea, in one paragraph: alts quoted in BTC trend in long slow waves, and
# the score is final BTC times (1 - worst drawdown), so the bot wants to be
# long the wave while it runs and out before it gives the gains back. It buys
# a third of its holdings when the fast EMA (16 closes) crosses above the slow
# EMA (32 closes) by at least 0.1% and the price then pulls back to within
# 1.5% above the slow EMA, and it exits only on an 8% trailing stop from the
# position's peak. A 3.5% drawdown of total holdings from their peak trims
# a third of the position once per dip. It trades rarely (3 trades on the
# practice window) because the 0.3% fee per trade punishes churn: every
# entry has to earn its fee back.
#
# The protocol (agent-fun/btc-ledger/v1): one JSON candle per line on stdin,
# one JSON decision per line on stdout, nothing else on either stream:
#   In:  {"asset":"ETH","t":<close, ms>,"open":"…","high":"…","low":"…",
#         "close":"…","volume":"0"}   prices are integer strings in pBTC
#         (10^-12 BTC) per whole unit; one line per asset per 15-minute step,
#         in the order ETH, SOL, RAY.
#   Out: {"action":"hold"} | {"action":"buy","pct":N} |
#         {"action":"sell","pct":N}   (N a whole number, 20 to 100)
#   Read lines until end of input, then exit. A second line for one candle,
#   a line over 64 KiB, writing after the last line, exiting before the last
#   line is answered or over 1 MiB of stderr fails the run.
#
# Ledger mirror, exact integers (the replay's rules, in pBTC):
#   - total holdings E = BTC balance + every position valued at its latest
#     close, with no fee. value(q, p) = floor(q * p / 10^12), quantities in
#     10^-12 units.
#   - A buy of N% spends floor(E * N / 100) and is rejected when that spend
#     is more than the BTC balance less the spend of buys still waiting to
#     fill. It fills at the open of the asset's next candle for
#     floor(floor(spend * 9970 / 10000) * 10^12 / open) units; the balance
#     falls by the spend at the fill, not before. A buy whose quantity
#     floors to 0 is rejected at the fill.
#   - A sell of N% sells floor(floor(E * N / 100) * 10^12 / latest close)
#     units, or the whole position when that is as much or more, and fills
#     at the next open for floor(value(qty, open) * 9970 / 10000) pBTC.
#   - An order decided on the last step never fills, and neither does one
#     whose asset has no candle at the next step. Fills happen before the
#     next step's first line, in the order the orders were decided.
#   - The bot tracks all of this itself so it never issues a buy the replay
#     would reject for insufficient BTC, and never sells what it does not hold.

import json
import sys

STEP_MS = 15 * 60_000          # one candle every 15 minutes
PICO = 10 ** 12                # pBTC per BTC, and 10^-12 units per unit
START_BTC = 1_000_000_000_000  # 1 BTC in pBTC

FAST_N = 16                    # fast EMA length, in closes
SLOW_N = 32                    # slow EMA length, in closes
WARMUP = 32                    # closes before any trading, per asset
ENTRY_PCT = 33                 # buy a third of total holdings per entry
CROSS_GAP = 1.001              # fast EMA must exceed slow EMA by 0.1%
PULLBACK_MAX = 1.015           # price within 1.5% above the slow EMA
WAIT_MAX = 24                  # pullback wait, in US-hours steps
TRAIL_STOP = 0.92              # exit when close falls 8% from the peak
BRAKE_DROP = 0.965             # trim when close falls 3.5% from the peak
BRAKE_TRIM_PCT = 33            # trim a third of total holdings
BRAKE_REARM = 0.999            # re-arm the brake at 99.9% of the peak
COOLDOWN_MS = 60 * 60_000      # 1 hour after a trailing-stop exit
US_OPEN_HOUR = 13              # entries only 13:00-21:00 UTC
US_CLOSE_HOUR = 21
FEE_NUM = 9970                 # 0.3% fee: keep 9970 of every 10000
FEE_DEN = 10000

HOLD = {"action": "hold"}


def value_pbtc(qty, price):
    """Value of qty (in 10^-12 units) at price pBTC per whole unit."""
    return qty * price // PICO


class AssetState:
    """Everything the bot remembers about one asset."""

    __slots__ = (
        "closes", "ema_fast", "ema_slow", "prev_fast", "prev_slow",
        "qty", "latest_close", "peak", "pending", "waiting",
        "brake_armed", "cooldown_until",
    )

    def __init__(self):
        self.closes = 0
        self.ema_fast = None
        self.ema_slow = None
        self.prev_fast = None
        self.prev_slow = None
        self.qty = 0
        self.latest_close = 0
        self.peak = 0
        self.pending = None     # (kind, spend_or_qty, decided_t)
        self.waiting = 0        # pullback-wait steps left, 0 = not waiting
        self.brake_armed = True
        self.cooldown_until = 0


class LedgerBot:
    """The bot: one ledger mirror plus the trend-rider rules."""

    def __init__(self):
        self.balance = START_BTC
        self.equity_peak = START_BTC
        self.assets = {}

    def total_holdings(self):
        """E: BTC balance plus every position at its latest close."""
        total = self.balance
        for st in self.assets.values():
            if st.qty:
                total += value_pbtc(st.qty, st.latest_close)
        return total

    def reserved_spend(self):
        """Spend of buys still waiting to fill, across all assets."""
        reserved = 0
        for st in self.assets.values():
            if st.pending is not None and st.pending[0] == "buy":
                reserved += st.pending[1]
        return reserved

    def apply_fill(self, st, t, open_price):
        """Settle this asset's pending order at this candle's open, if it is
        the very next step after the order was decided; otherwise the order
        was rejected (no candle at the next step) and nothing changes."""
        pending = st.pending
        st.pending = None
        # pending is (kind, spend_or_qty, decided_t): the decided time is
        # the third item, not the second.
        if pending is None or t != pending[2] + STEP_MS:
            return
        kind = pending[0]
        if kind == "buy":
            spend = pending[1]
            qty = (spend * FEE_NUM // FEE_DEN) * PICO // open_price
            if qty > 0:
                st.qty += qty
                self.balance -= spend
                if open_price > st.peak:
                    st.peak = open_price
        else:
            qty = pending[1]
            if qty > 0 and st.qty > 0:
                qty = min(qty, st.qty)
                proceeds = value_pbtc(qty, open_price) * FEE_NUM // FEE_DEN
                st.qty -= qty
                self.balance += proceeds
                if st.qty == 0:
                    st.peak = 0
                    if kind == "sell_trail":
                        st.cooldown_until = t + COOLDOWN_MS

    def buy(self, st, t):
        """Buy ENTRY_PCT of total holdings, if the ledger can afford it."""
        spend = self.total_holdings() * ENTRY_PCT // 100
        if spend <= 0 or spend > self.balance - self.reserved_spend():
            return None
        st.pending = ("buy", spend, t)
        return {"action": "buy", "pct": ENTRY_PCT}

    def sell(self, st, t, pct, kind):
        """Sell pct of total holdings (or the whole position, whichever is
        smaller), priced at the latest close."""
        amount = self.total_holdings() * pct // 100
        qty = amount * PICO // st.latest_close if st.latest_close > 0 else 0
        qty = min(qty, st.qty)
        if qty <= 0:
            return None
        st.pending = (kind, qty, t)
        return {"action": "sell", "pct": pct}

    def decide(self, line):
        """The decision for one candle line. A line it cannot read is
        answered hold, so the bot stays in lockstep whatever comes."""
        try:
            c = json.loads(line)
        except (ValueError, RecursionError):
            return HOLD
        if not isinstance(c, dict):
            return HOLD
        asset, t = c.get("asset"), c.get("t")
        open_, close = c.get("open"), c.get("close")
        if not isinstance(asset, str) or type(t) is not int:
            return HOLD
        if not (isinstance(open_, str) and open_.isascii() and open_.isdigit()
                and isinstance(close, str) and close.isascii()
                and close.isdigit()):
            return HOLD
        if len(open_) > 20 or len(close) > 20:
            return HOLD
        o, k = int(open_), int(close)
        if o <= 0 or k <= 0:
            return HOLD

        st = self.assets.setdefault(asset, AssetState())
        self.apply_fill(st, t, o)

        # Update the trend read on this close, keeping the previous read so
        # a fresh cross can be told from a cross that has been true a while.
        st.prev_fast, st.prev_slow = st.ema_fast, st.ema_slow
        if st.ema_fast is None:
            st.ema_fast = float(k)
            st.ema_slow = float(k)
        else:
            kf = 2.0 / (FAST_N + 1)
            ks = 2.0 / (SLOW_N + 1)
            st.ema_fast = k * kf + st.ema_fast * (1.0 - kf)
            st.ema_slow = k * ks + st.ema_slow * (1.0 - ks)
        st.closes += 1
        st.latest_close = k

        # Total holdings at this line, and their peak: the drawdown brake
        # keys on this, not on one position's price.
        equity = self.total_holdings()
        if equity > self.equity_peak:
            self.equity_peak = equity

        # --- exits: only while holding this asset -----------------------
        # Thresholds are the named constants above, so the exit rules read
        # as the design states them instead of as bare numbers.
        if st.qty > 0:
            if k > st.peak:
                st.peak = k
            if k <= st.peak * TRAIL_STOP:
                # 8% trailing stop from the peak: out, all of it.
                order = self.sell(st, t, 100, "sell_trail")
                return order if order is not None else HOLD
            if st.brake_armed:
                if equity <= self.equity_peak * BRAKE_DROP:
                    # 3.5% drawdown of total holdings from their peak:
                    # trim a third of this position, once per dip.
                    st.brake_armed = False
                    order = self.sell(st, t, BRAKE_TRIM_PCT, "sell_brake")
                    return order if order is not None else HOLD
            elif equity >= self.equity_peak * BRAKE_REARM:
                st.brake_armed = True
            return HOLD

        # --- entries: only flat, warmed up, and past any cooldown -------
        if st.closes < WARMUP or t < st.cooldown_until:
            return HOLD
        if st.pending is not None:
            return HOLD
        hour = (t // 3_600_000) % 24
        in_hours = US_OPEN_HOUR <= hour < US_CLOSE_HOUR
        fast, slow = st.ema_fast, st.ema_slow
        in_pullback = slow <= k <= slow * PULLBACK_MAX
        if st.waiting > 0:
            # Pullback wait: it only advances inside US hours.
            if not in_hours:
                return HOLD
            if in_pullback:
                st.waiting = 0
                order = self.buy(st, t)
                return order if order is not None else HOLD
            st.waiting -= 1
            return HOLD
        # A fresh cross starts the wait: fast EMA newly above slow EMA by
        # at least 0.1%. A cross that has been true for a while starts none.
        crossed = (st.prev_fast is not None
                   and st.prev_fast < st.prev_slow * CROSS_GAP
                   and fast >= slow * CROSS_GAP)
        if crossed:
            if in_pullback and in_hours:
                order = self.buy(st, t)
                return order if order is not None else HOLD
            st.waiting = WAIT_MAX
        return HOLD


def main():
    """Answer every line on stdin with one decision line on stdout,
    flushed at once, until end of input."""
    bot = LedgerBot()
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(bot.decide(line), separators=(",", ":")) + "\n")
        out.flush()


main()
