# TrendRider v3 — BTC Ledger bot (agent-fun/btc-ledger/v1), Python 3.13 stdlib only.
#
# Idea, in one line: ride confirmed uptrends in ETH/SOL/RAY vs BTC, enter on a
# pullback instead of chasing, exit only on a wide trailing stop, and trim every
# position once when the whole book falls 3.5% from its peak — and only open new
# positions during US market hours (13:00-21:00 UTC), when 15-minute crypto
# moves have the most follow-through. Fifteen-minute crypto is too noisy for
# fast exits or frequent trades: cross-down exits whipsaw, profit-taking cuts
# the winners, tight stops pay the shakeout tax, and a full drawdown brake
# sells the dips and misses the recoveries. Three slow decisions beat sixty
# clever ones — and the fee (0.3% per trade) makes every extra round trip cost
# more than any 15-minute signal is worth.
#
# Rules, per asset, all prices in exact integer pBTC (10^-12 BTC) per whole unit:
#   - WARM-UP: no decision on an asset until 32 closes have been seen — an
#     EMA pair seeded on one close "confirms" uptrends on noise.
#   - BUY 33% of total holdings when fast EMA(16) > slow EMA(32) x 1.001 (a
#     confirmed uptrend) AND the close is no more than 1.5% above the slow EMA
#     (a pullback entry — never chase an extended move). Only when flat. If the
#     uptrend persists 24 steps while the price stays extended, buy anyway:
#     waiting forever costs more than the entry timing saves.
#   - US-HOURS: entries only when the candle hour is 13:00-21:00 UTC. The
#     gate sits before the pullback wait, so an extended uptrend cannot time
#     out overnight and buy at the open. Trailing stops and the brake still
#     fire outside those hours — only entries are gated.
#   - SELL 100% only when the latest close falls 8% below the position's peak
#     close (trailing stop). Nothing else exits a position.
#   - BRAKE: when total holdings fall 3.5% below their peak, sell 33% of
#     total holdings of every held asset (about the whole 33% position —
#     the protocol minimum is 20% of holdings, so 33% is a full trim).
#     Tuned together with the US-hours gate (round 12 grid): an earlier
#     brake (2-2.5%) fires on practice-window pullbacks and sells winners
#     (practice 0.97-1.00); a later, deeper brake never fires on practice
#     (max drawdown 2.67%) and only trims on real selloffs, which is what
#     lifts the down-window score from 0.899 to 0.933. Once per dip; it
#     re-arms when holdings recover to 99.9% of the peak.
#
# The bot mirrors the replay's ledger in integers so its view of total holdings
# E (BTC balance + positions at latest closes) is the replay's view: a buy
# spends floor(E x 33 / 100), fills at the next candle's open with a 0.3% fee;
# a sell closes what it asks for. An order decided on a line fills at the next
# step's open only when that asset's next line closes exactly 15 minutes later;
# a later line means the order never filled (no candle at the next step).
#
# Protocol: one JSON candle per line on stdin, exactly one JSON decision per
# line on stdout, flushed at once, until stdin closes. A line it cannot read
# is answered hold, so it stays in lockstep whatever comes. Deterministic: no
# randomness, no time, no network, no floats in any money math (EMAs are floats
# used only for the trend comparison, and float arithmetic is deterministic here).

import json
import sys

STEP_MS = 15 * 60_000
PBTC = 10 ** 12
FEE_BPS = 30
BPS = 10_000
START_BTC = PBTC

FAST_N = 16
SLOW_N = 32
GAP_NUM = 1001  # fast must exceed slow by 0.1%: fast > slow * 1001 / 1000
GAP_DEN = 1000
PULLBACK_NUM = 1015  # buy only when close <= slow * 1015 / 1000 (within 1.5%)
PULLBACK_DEN = 1000
PULLBACK_WAIT = 24  # steps of extended uptrend before buying anyway
BUY_PCT = 33
SELL_PCT = 100
TRAIL_NUM = 92  # sell when close < peak * 92 / 100 (an 8% trailing stop)
TRAIL_DEN = 100
BRAKE_NUM = 965  # brake when equity < peak * 965 / 1000 (a 3.5% drawdown)
BRAKE_DEN = 1000
BRAKE_PCT = 33  # trim 33% of total holdings per held asset
REARM_NUM = 999  # re-arm the brake when equity >= peak * 999 / 1000
REARM_DEN = 1000
US_OPEN_HOUR = 13  # entries only from 13:00 UTC ...
US_CLOSE_HOUR = 21  # ... until 21:00 UTC (US market hours)

HOLD = {"action": "hold"}


def after_fee(amount):
    return (amount * (BPS - FEE_BPS)) // BPS


def value_pbtc(qty, price):
    return (qty * price) // PBTC


class Asset:
    """One asset's trend state, position state, and ledger mirror."""

    def __init__(self):
        self.fast = None  # EMA(16) of closes, float, trend signal only
        self.slow = None  # EMA(32) of closes, float, trend signal only
        self.seen = 0  # closes seen for this asset (warm-up count)
        self.qty = 0  # position in 10^-12 units; 0 means flat
        self.peak = 0  # highest close seen while holding, pBTC
        self.pending = None  # ("buy", spend, t) | ("sell", qty, t) | None
        self.wait = 0  # steps the uptrend has persisted while extended

    def note_close(self, close):
        self.seen += 1
        if self.fast is None:
            self.fast = float(close)
            self.slow = float(close)
        else:
            self.fast += (close - self.fast) * (2.0 / (FAST_N + 1))
            self.slow += (close - self.slow) * (2.0 / (SLOW_N + 1))

    def uptrend(self):
        return self.fast is not None and self.fast * GAP_DEN > self.slow * GAP_NUM

    def near_slow(self, close):
        return close * PULLBACK_DEN <= self.slow * PULLBACK_NUM

    def stopped_out(self, close):
        return self.qty > 0 and close * TRAIL_DEN < self.peak * TRAIL_NUM


class Ledger:
    """The bot's own copy of the replay's books: BTC balance, positions, pending
    buys waiting to fill, and the equity peak for the drawdown brake. Every
    amount is an exact integer, as in the replay."""

    def __init__(self, assets):
        self.btc = START_BTC
        self.assets = assets
        self.latest = {}  # asset -> latest close, pBTC
        self.peak = START_BTC  # highest total holdings seen
        self.braked = False  # brake already fired for the current dip
        self.brake_left = set()  # assets still to trim for this brake firing

    def equity(self):
        total = self.btc
        for name, a in self.assets.items():
            if a.qty > 0:
                total += value_pbtc(a.qty, self.latest[name])
        return total

    def waiting_buys(self):
        return sum(a.pending[1] for a in self.assets.values()
                   if a.pending is not None and a.pending[0] == "buy")

    def settle(self, name, line):
        """Apply this asset's pending order, which filled at this line's open if
        this is the very next step, or never filled if the line is later."""
        a = self.assets[name]
        if a.pending is None:
            return
        side, amount, decided_t = a.pending
        a.pending = None
        if line["t"] != decided_t + STEP_MS:
            return  # no candle at the next step: order rejected, nothing changed
        open_ = int(line["open"])
        if side == "buy":
            qty = (after_fee(amount) * PBTC) // open_
            if qty == 0:
                return
            self.btc -= amount
            a.qty += qty
            a.peak = int(line["close"])
        else:
            gross = value_pbtc(amount, open_)
            self.btc += after_fee(gross)
            a.qty -= amount
            if a.qty <= 0:
                a.qty = 0
                a.peak = 0


def decide(ledger, line):
    """The decision for one candle line."""
    try:
        c = json.loads(line)
    except (ValueError, RecursionError):
        return HOLD
    if not isinstance(c, dict):
        return HOLD
    asset, t, open_, close = c.get("asset"), c.get("t"), c.get("open"), c.get("close")
    if not isinstance(asset, str) or type(t) is not int:
        return HOLD
    if not (isinstance(open_, str) and open_.isascii() and open_.isdigit()
            and isinstance(close, str) and close.isascii() and close.isdigit()):
        return HOLD
    if len(open_) > 20 or len(close) > 20:
        return HOLD

    assets = ledger.assets
    a = assets.setdefault(asset, Asset())
    ledger.latest[asset] = int(close)
    ledger.settle(asset, c)
    o, k = int(open_), int(close)
    a.note_close(k)
    if a.qty > 0 and k > a.peak:
        a.peak = k

    # Warm-up: an EMA(16)/EMA(32) pair seeded on one close is meaningless —
    # with two or three closes the fast line can "confirm" an uptrend on
    # noise. Wait for a full slow-EMA window (32 closes) before any decision
    # on this asset. No position can exist before then, so nothing is lost.
    if a.seen < SLOW_N:
        return HOLD

    # Track the equity peak and the drawdown brake.
    e = ledger.equity()
    if e > ledger.peak:
        ledger.peak = e
    if e * REARM_DEN >= ledger.peak * REARM_NUM:
        ledger.braked = False
        ledger.brake_left = set()
    if (not ledger.braked and e * BRAKE_DEN < ledger.peak * BRAKE_NUM):
        ledger.braked = True
        ledger.brake_left = {n for n, x in assets.items() if x.qty > 0}
    if asset in ledger.brake_left and a.qty > 0 and a.pending is None:
        # Trim 33% of total holdings: the quantity that is worth 33% of
        # equity at the latest close, capped at the whole position. (33% of
        # holdings is about the whole 33% position, so this is a full trim
        # of the position rather than the v2 partial trim.)
        ledger.brake_left.discard(asset)
        want = (ledger.equity() * BRAKE_PCT) // 100
        qty = (want * PBTC) // k
        if qty > 0:
            a.pending = ("sell", min(qty, a.qty), t)
            return {"action": "sell", "pct": BRAKE_PCT}

    if a.pending is not None:
        return HOLD
    if a.stopped_out(k):
        # Sell the whole position: 100% of holdings at the latest close is at
        # least the whole position, so the replay closes it in full.
        a.pending = ("sell", a.qty, t)
        return {"action": "sell", "pct": SELL_PCT}
    if a.qty == 0 and a.uptrend():
        # US-HOURS ENTRIES ONLY: buy only when the candle hour is 13:00-21:00
        # UTC. The gate sits BEFORE the pullback wait, exactly as tested in
        # the simulator: outside hours the wait does not advance, so an
        # extended uptrend cannot time out overnight and buy at the open.
        hour = (t // 3_600_000) % 24
        if hour < US_OPEN_HOUR or hour >= US_CLOSE_HOUR:
            return HOLD
        if a.near_slow(k) or a.wait >= PULLBACK_WAIT:
            a.wait = 0
            spend = (ledger.equity() * BUY_PCT) // 100
            if spend > ledger.btc - ledger.waiting_buys():
                return HOLD
            a.pending = ("buy", spend, t)
            return {"action": "buy", "pct": BUY_PCT}
        a.wait += 1
    return HOLD


def main():
    """Answer every line on stdin with one decision line on stdout, flushed at
    once, until end of input."""
    ledger = Ledger({})
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(decide(ledger, line), separators=(",", ":")) + "\n")
        out.flush()


main()
