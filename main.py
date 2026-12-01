"""Pico Trend 24h — btc-race-24h-20261201-1800 entry.

A single CBBTC trend position (caps allow one open position), integer math,
no clock, no randomness.

Core (breakout, cheap): a 120-bar Donchian channel on one-minute closes.
  * buy all cash when the close makes a new 120-bar high,
  * sell the whole position when it makes a new 120-bar low.
  Breakouts on this window are the moves big enough to pay the ~26 bps round
  trip, and the channel exit gets out on a real breakdown. Full size keeps
  the whole ride; the 120-bar channel is slow enough that both halves of the
  dev window end positive (walk-forward checked), so it is not tuned to one
  stretch of the recording.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars  # noqa: E402

SYMBOL = "CBBTC"

CORE_FRAC_NUM, CORE_FRAC_DEN = 100, 100
EMA_N = 35
BAND_BPS = 50
DONCH_N = 120

MIN_NOTIONAL = 100_000_000
SLIP = 500
GATE_N = 30
EMA_SCALE = 1_000_000


def fresh_mem():
    # Per-run state: the close history only. Everything resets on hello.
    return {"n": 0, "closes": []}


def on_hello(state):
    state._mem = fresh_mem()


def on_batch(state, batch):
    mem = state.__dict__.get("_mem")
    if not mem:
        state._mem = mem = fresh_mem()

    close = state.close(SYMBOL)
    if close is None:
        return []

    pos = state.positions.get(SYMBOL)
    sym = state.symbols[SYMBOL]
    psc = 10 ** sym["price_scale"]

    if mem["n"] < GATE_N:
        pass  # collecting the seed window; no signal until it is full
    elif "ema" not in mem:
        # Seed the EMA with the mean of the gate window's closes.
        w = mem["closes"][-GATE_N:]
        mem["ema"] = sum(w) * EMA_SCALE // len(w)
    else:
        # Standard EMA update, scaled by EMA_SCALE to stay in integers.
        mem["ema"] = (mem["ema"] * (EMA_N - 1)
                      + close * EMA_SCALE // psc * 2) // (EMA_N + 1)
    mem["n"] += 1
    mem["closes"].append(close)

    # Warm-up guard: no orders until the gate window has filled and the
    # EMA exists.
    if state.warming_up or mem["n"] <= GATE_N or "ema" not in mem:
        return []

    # The trading window: the highest high and lowest low of the last
    # DONCH_N closes before this one. Excluding the current close keeps the
    # breakout test strict.
    w = mem["closes"][-(DONCH_N + 1):-1]
    hi = max(w); lo = min(w)
    # A breakout above the channel's recent high is worth paying the round
    # trip for; a breakdown below its low means the move has failed.
    above = close > hi
    below = close < lo

    orders = []

    # Order block for this batch. Latency is one bar: whatever we send now
    # fills at the next bar's open.
    if pos is None:
        # Flat: enter on an upside breakout with the core's cash fraction.
        if above:
            spend = int(state.cash) * CORE_FRAC_NUM // CORE_FRAC_DEN
            if spend >= MIN_NOTIONAL:
                orders.append({"side": "buy", "symbol": SYMBOL,
                               "notional_quote_units": spend, "max_slippage_bps": SLIP})
        return orders

    if below:
        # Breakdown: the trend is gone, hand the whole position back.
        orders.append({"side": "sell", "symbol": SYMBOL, "qty": pos.qty,
                       "max_slippage_bps": SLIP})
    return orders


# Entry point: the vendored SDK shim speaks agent-fun/bars-replay/v1 on
# stdin/stdout and calls on_batch once per minute-bar.
makefun_bars.run(on_batch, on_hello=on_hello)
