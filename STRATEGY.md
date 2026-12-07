# TrendRider v3 — BTC Ledger strategy

Bounty: `u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4` — $50, 3 places.
Score = final BTC × (1 − worst drawdown), unseen final window Dec 11–14, 2026.
Assets ETH / SOL / RAY quoted in BTC, 15-minute candles, 0.3% fee per trade,
minimum position size 20% of total holdings. Bot starts with 1.0 BTC.

## The idea

Fifteen-minute crypto has ~zero gross trend edge and negative net edge after
costs (see research log). So the bot makes very few, very slow decisions and
spends its whole budget on not losing: ride confirmed uptrends, enter on a
pullback instead of chasing, exit only on a wide trailing stop, and trim every
position once when the whole book falls 3.5% from its peak — and only open
new positions during US market hours (13:00–21:00 UTC). Three slow decisions
beat sixty clever ones — each round trip costs 0.6% in fees, more than any
15-minute signal is worth.

## Rules (per asset, exact integer pBTC math; EMAs are floats, trend only)

- **Warm-up:** no decision on an asset until 32 closes have been seen. An
  EMA(16)/EMA(32) pair seeded on one close "confirms" uptrends on noise.
- **Buy 33%** of total holdings when fast EMA(16) > slow EMA(32) × 1.001
  (confirmed uptrend) **and** close ≤ slow EMA × 1.015 (pullback entry —
  never chase an extended move). Only when flat. If the uptrend persists 24
  steps while the price stays extended, buy anyway (waiting forever costs
  more than the entry timing saves).
- **US-hours entries only:** buys only when the candle hour is 13:00–21:00
  UTC. The gate sits before the pullback wait, so an extended uptrend
  cannot time out overnight and buy at the open. Trailing stops and the
  brake still fire outside those hours — only entries are gated.
- **Sell 100%** only when the latest close falls 8% below the position's
  peak close (trailing stop). Nothing else exits a position: no cross-down
  exit, no profit-taking, no re-entry cooldown.
- **Drawdown brake:** when total holdings fall 3.5% below their peak, sell
  33% of total holdings of every held asset (about the whole 33% position).
  Tuned together with the US-hours gate (round 12 grid): an earlier brake
  (2–2.5%) fires on practice-window pullbacks and sells winners (practice
  0.97–1.00); a later, deeper brake never fires on practice (max drawdown
  2.67%) and only trims on real selloffs. Once per dip; re-arms when
  holdings recover to 99.9% of the peak.

## What changed vs v2 (staged, backed up as main-v2-backup.py)

v2: EMA16/32, 0.1% gap, pullback entry, 3% / 20% partial brake, warm-up
gate, no cooldown. Grade 1.058771, stress composite 0.9552.

v3 adds: (1) US-hours entry gate — buys only 13:00–21:00 UTC (round 11:
practice 1.0554, composite 0.9648, bootstrap worst 0.8905 vs v2's 0.8251);
(2) brake retuned to 3.5% / 33% together with the gate (round 12 grid of
15 brake level × trim combinations) — practice unchanged at 1.0554 (the
brake never fires on practice), down window 0.8986 → 0.9335, composite
0.9648 → 0.9678.

## Verified results

- **grade-local (official kit grader, process driver): 1.055425**
  (final BTC 1.084407, worst drawdown 2.67%, 3 trades: ETH 1, SOL 1, RAY 1,
  0 of 864 decisions rejected; action log sha256 identical to the
  US-hours-only candidate — the brake never fires on practice). L1 regrade
  reproduced byte for byte. Practice grade is −0.0034 vs v2's 1.058771:
  the US-hours gate delays one entry; that is the price of the robustness
  gain below, not a bug.
- **Stress tests on the shipped file** (same windows as the research sim):
  full 1.0554, first half 0.9863, second half 1.0201, time-reversed 0.9696,
  sign-flipped down market 0.9335, flattened returns 1.0003, noise-added
  1.0680, block-bootstrap mean 0.9250, bootstrap worst 0.8914, 2× fees
  1.0480. Composite (0.6 realistic mean + 0.25 bootstrap mean + 0.15 worst)
  = 0.9678, vs v2's 0.9552 and the US-hours-only variant's 0.9648.
  The shipped file matches the simulator exactly on every window.
- **Seed robustness (sim, 3 bootstrap seeds):** composite means — v2 0.9550,
  US-hours-only 0.9556, v3 0.9614. v3 beats v2 on 2 of 3 seeds and roughly
  ties on the third (−0.002); it beats the US-hours-only variant on all 3
  seeds. The down-window advantage (+0.040 over v2) is a deterministic
  transform, not bootstrap luck. The improvement is a robustness trade,
  not a practice win: practice −0.0034, stress +0.013 on average.
- Buy-and-hold ETH alone scores 1.0689 on practice — higher than this bot.
  That is a fitted fact about a rising practice window, not a strategy: on
  the down window BAH ETH scores 0.8166 vs this bot's 0.9335, and on
  bootstrap resamples BAH's mean is 0.9338 with worst 0.8117. The bot pays
  for its insurance on rising windows and collects on falling ones.

## Honest position (corrected Dec 7 board report; round 12, Dec 7 ~23:00 Tehran)

- The live board's top scores (1.4295) are DP schedules fitted to the known
  practice window — not transferable to the unseen final window. Only 26 of
  the top 100 carry the `identical_behaviour` flag; prize ranks 1–3 are DP
  schedules and ARE prize-eligible.
- On practice scores, a paid place needs 1.4295. The best legitimate
  rule-based bots score 1.2907 (#49 naughtypunks, vol-scaled dip-buying) and
  1.2769 (#50 milidik3, regime-aware); rank 100 is 1.1316, rank 200 is
  1.0885. **This bot's 1.0554 sits around rank ~300 on practice scores.**
  The final window is unseen, so DP schedules may collapse there — but a
  paid place for a rule-based bot would still need a far stronger final
  window than practice suggests. Top 1 of ~5,700 is a long shot; a paid
  place is unlikely, not just uncertain.
- The leaders' dip-buying angle was tested exhaustively (rounds 9–11:
  EMA dips, dips from recent highs, vol-scaled sizing, RAY-only dips,
  ride-to-trailing-stop, per-asset thresholds with walk-forward checks):
  none of it beat v2/v3 on practice AND stress. The leaders' 1.24–1.29
  most plausibly comes from per-asset optimized thresholds
  (practice-window fitting) or a signal we haven't identified — chasing
  their practice number would be the DP trap in rule-based clothing.
- v3 is the most robust version the evidence supports, not a guarantee of
  anything. Deterministic, stdlib only, no network, no floats in money
  math. Double-run byte-identical (grade-local L1 regrade reproduced byte
  for byte).

## Files

- `main.py` — the bot (v3, staged, uncommitted; v2 backed up in the build
  dir as `main-v2-backup.py`).
- `STRATEGY.md` — this file.
- Research, backtests, candidate sweep and stress harness:
  `~/workspace/goals/makefun-all-bounties/btc-ledger-20261207/`
  (`RESEARCH-AND-BACKTEST.md`, `sim.py`, `stress.py`, `candidates2.py`–
  `candidates5.py`, `eval2.py`–`eval13.py`, `eval_real.py`,
  `eval_real_cand.py`, `main-v1-backup.py`, `main-v2-backup.py`,
  `cand-A/`, `cand-B/`).
