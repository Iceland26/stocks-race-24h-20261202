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
