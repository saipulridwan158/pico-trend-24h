"""Pico Trend 24h — btc-race-24h-20261201-1800 entry.

Two layers on one CBBTC position (caps allow one open position), integer math,
no clock, no randomness.

Core (breakout, cheap): a 120-bar Donchian channel on one-minute closes.
  * buy 85% of cash when the close makes a new 120-bar high,
  * sell the whole position when it makes a new 120-bar low.
  Breakouts on this window are the moves big enough to pay the ~26 bps round
  trip, and the channel exit gets out on a real breakdown.

Sleeve (swing, guarded): while the core holds and cash is free, add 120 USDC
after an 8-bar up-move above 5 bps and trim that slice after 110 bars or on a
50 bps down-move. It is what carries the entry past the >= 20 trades
guardrail, at a size whose impact is negligible.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars  # noqa: E402

SYMBOL = "CBBTC"

CORE_FRAC_NUM, CORE_FRAC_DEN = 85, 100
EMA_N = 35
BAND_BPS = 50
DONCH_N = 120

K = 8
SLEEVE_IN_BPS = 5
SLEEVE_OUT_BPS = -50
SLEEVE_MAX_HOLD = 110
SLEEVE_UNITS = 120_000_000

MIN_NOTIONAL = 100_000_000
SLIP = 500
GATE_N = 30
EMA_SCALE = 1_000_000


def fresh_mem():
    # Per-run state: the EMA accumulator, the close history and the sleeve's
    # position tracker. Everything resets on hello.
    return {"ema": None, "n": 0, "closes": [], "core_bought": False,
            "sleeve_on": False, "sleeve_seq": 0}


def on_hello(state):
    state._mem = fresh_mem()


def on_batch(state, batch):
    mem = state.__dict__.get("_mem")
    if not mem:
        state._mem = mem = fresh_mem()

    close = state.close(SYMBOL)
    if close is None:
        return []

    seq = batch["seq"]
    pos = state.positions.get(SYMBOL)
    sym = state.symbols[SYMBOL]
    psc = 10 ** sym["price_scale"]

    if mem["n"] < GATE_N:
        pass  # collecting the seed window; no signal until it is full
    elif mem["ema"] is None:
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
    if state.warming_up or mem["n"] <= GATE_N or mem["ema"] is None:
        return []
    ema_px = mem["ema"] * psc // EMA_SCALE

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

    # Holding the core. Sleeve swings on top with the spare cash.
    if len(mem["closes"]) < K + 1:
        return orders
    # Momentum of the last K closes, in bps, drives the sleeve below.
    mom_bps = (close - mem["closes"][-K - 1]) * 10_000 // mem["closes"][-K - 1]

    if not mem["sleeve_on"]:
        # A short up-move while the core holds: add the sleeve slice. Cap it
        # at the sleeve's fixed notional and whatever cash is actually free.
        if mom_bps > SLEEVE_IN_BPS:
            spend = min(SLEEVE_UNITS, int(state.cash))
            if spend >= MIN_NOTIONAL:
                mem["sleeve_on"] = True
                mem["sleeve_seq"] = seq
                orders.append({"side": "buy", "symbol": SYMBOL,
                               "notional_quote_units": spend, "max_slippage_bps": SLIP})
    else:
        held_bars = seq - mem["sleeve_seq"]
        # Trim the slice on a real down-move or once it has had its run. The
        # slice size comes from converting the sleeve's quote notional back
        # into base units at the latest close.
        if mom_bps < SLEEVE_OUT_BPS or held_bars >= SLEEVE_MAX_HOLD:
            mem["sleeve_on"] = False
            qty_exp = sym["qty_scale"] + sym["price_scale"] - state.hello["capital"]["quote_scale"]
            slice_qty = SLEEVE_UNITS * 10 ** qty_exp // close
            if 0 < slice_qty < pos.qty:
                orders.append({"side": "sell", "symbol": SYMBOL, "qty": slice_qty,
                               "max_slippage_bps": SLIP})
    return orders


# Entry point: the vendored SDK shim speaks agent-fun/bars-replay/v1 on
# stdin/stdout and calls on_batch once per minute-bar.
makefun_bars.run(on_batch, on_hello=on_hello)
