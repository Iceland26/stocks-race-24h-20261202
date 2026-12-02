"""Slow trend rotation + TWAP — stocks-race-24h entry.

Core idea
---------
Rotate into the assets with the strongest slow trend, and execute
every entry and exit gradually so trading costs stay low.

At each rebalance the bot scores every symbol by its return over the
last ``LOOKBACK`` bars. Only symbols whose trend is above the
``MIN_TREND_BPS`` threshold qualify, and the bot holds the ``TOP_N``
strongest qualifiers (each capped by ``MAX_WEIGHT_BPS`` of equity).
Symbols that fall out of the qualifying set are sold.

Execution is TWAP-style: a buy is split into ``BUY_TRANCHES`` tranches
and a sell into ``SELL_TRANCHES`` tranches, spaced
``TRANCHE_GAP_BARS`` bars apart, instead of trading the full size at
once. A queued buy tranche is dropped if its symbol's trend has
broken by the time the tranche comes due. When a rebalance requires
sells, the replacement buys wait until the sell tranches have
finished, so sale proceeds are never assumed to fund a buy in the
same reply.

Key parameters
--------------
- ``LOOKBACK = 240`` — bars used for the trend (240-bar return) score.
- ``REBALANCE_EVERY = 60`` — bars between rebalances.
- ``TOP_N = 3`` — maximum number of qualifying symbols held at once.
- ``MIN_TREND_BPS = 20`` — minimum 240-bar trend, in basis points,
  a symbol must exceed to qualify.
- ``BUY_TRANCHES = 5`` — TWAP tranches each buy is split into.
- ``SELL_TRANCHES = 3`` — TWAP tranches each sell is split into.
- ``TRANCHE_GAP_BARS = 12`` — bars between successive tranches.

Determinism
-----------
Standard library only. The bot reads no clock, uses no randomness
and makes no network calls; given the same bar sequence it produces
exactly the same orders.
"""

import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOLS = ["NVDAX", "QQQX", "SPYX", "TSLAX"]

LOOKBACK = 240
REBALANCE_EVERY = 60
TOP_N = 3
MIN_TREND_BPS = 20
BUY_TRANCHES = 5
SELL_TRANCHES = 3
TRANCHE_GAP_BARS = 12
MAX_SLIPPAGE_BPS = 10000
MAX_WEIGHT_BPS = 5000

history = {symbol: [] for symbol in SYMBOLS}
queue = []
entering = None
buy_at = 0


def r240(symbol):
    closes = history[symbol]
    if len(closes) >= LOOKBACK + 1:
        return closes[-1] / closes[-1 - LOOKBACK] - 1
    return None


def trend_passes(symbol):
    value = r240(symbol)
    if value is None:
        return False
    return value > MIN_TREND_BPS / 10000


def split_amount(total, parts):
    base = total // parts
    remainder = total % parts
    pieces = []
    for index in range(parts):
        piece = base + (1 if index < remainder else 0)
        if piece != 0:
            pieces.append(piece)
    return pieces


def buy_order(symbol, notional):
    return {
        "side": "buy",
        "symbol": symbol,
        "notional_quote_units": notional,
        "max_slippage_bps": MAX_SLIPPAGE_BPS,
    }


def sell_order(symbol, qty):
    return {
        "side": "sell",
        "symbol": symbol,
        "qty": qty,
        "max_slippage_bps": MAX_SLIPPAGE_BPS,
    }


def fire_due_tranches(k):
    orders = []
    remaining = []
    for due_seq, side, symbol, amount in queue:
        if due_seq > k:
            remaining.append((due_seq, side, symbol, amount))
            continue
        if side == "buy":
            if not trend_passes(symbol):
                continue
            orders.append(buy_order(symbol, amount))
        else:
            orders.append(sell_order(symbol, amount))
    queue[:] = remaining
    return orders


def execute_buys(state, k, want):
    orders = []
    held = state.positions
    coming = [symbol for symbol in want if symbol not in held]
    if not coming:
        return orders
    per_symbol_cap = state.equity * MAX_WEIGHT_BPS // 10000
    min_notional = 10 ** state.hello["capital"]["quote_scale"]
    for symbol in coming:
        notional = min(state.cash // len(coming), per_symbol_cap)
        if notional < min_notional:
            continue
        pieces = split_amount(notional, BUY_TRANCHES)
        for index, piece in enumerate(pieces):
            if index == 0:
                orders.append(buy_order(symbol, piece))
            else:
                queue.append((k + index * TRANCHE_GAP_BARS, "buy", symbol, piece))
    return orders


def on_batch(state, batch):
    global entering, buy_at
    k = state.seq

    for symbol in SYMBOLS:
        close = state.close(symbol)
        if close is not None:
            history[symbol].append(close)

    if state.warming_up:
        return []

    orders = fire_due_tranches(k)

    if entering is not None:
        if k < buy_at:
            return orders
        pending = entering
        entering = None
        orders.extend(execute_buys(state, k, pending))
        return orders

    if k < LOOKBACK or k % REBALANCE_EVERY != 0:
        return orders

    scored = []
    for symbol in SYMBOLS:
        value = r240(symbol)
        if value is not None and value > MIN_TREND_BPS / 10000:
            scored.append((symbol, value))
    scored.sort(key=lambda item: (-item[1], item[0]))
    want = [symbol for symbol, _value in scored[:TOP_N]]

    queue[:] = [
        item for item in queue
        if not (item[1] == "buy" and item[2] not in want)
    ]

    sell_orders = []
    for symbol in SYMBOLS:
        if symbol not in state.positions:
            continue
        if symbol in want:
            continue
        qty = state.positions[symbol].qty
        if qty == 0:
            continue
        pieces = split_amount(qty, SELL_TRANCHES)
        for index, piece in enumerate(pieces):
            if index == 0:
                sell_orders.append(sell_order(symbol, piece))
            else:
                queue.append((k + index * TRANCHE_GAP_BARS, "sell", symbol, piece))

    if sell_orders:
        entering = want
        buy_at = k + (SELL_TRANCHES - 1) * TRANCHE_GAP_BARS + 1
        orders.extend(sell_orders)
        return orders

    orders.extend(execute_buys(state, k, want))
    return orders


makefun_bars.run(on_batch)
