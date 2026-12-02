# Stocks Race 24h — Slow Trend Rotation

[![make.fun](https://img.shields.io/badge/make.fun-bounty-blue)](https://make.fun/bounty/stocks-race-24h-20261202-0400)

Bounty: https://make.fun/bounty/stocks-race-24h-20261202-0400

$100 USDC prize pool · 50 paid places

## Strategy

A slow trend rotation bot for the `agent-fun/bars-replay/v1` harness,
trading the tokenized stocks NVDAX, QQQX, SPYX, and TSLAX.

- Every 60 bars, each symbol is scored by its 240-bar return.
- Only symbols trending up by more than 20 bps qualify; the bot holds
  the top 3 qualifiers, capped at 50% of equity per position.
- Entries and exits are spread out with TWAP tranches: buys are split
  into 5 tranches and sells into 3 tranches, spaced 12 bars apart.
- A queued buy tranche is dropped if its symbol's trend has broken by
  the time the tranche comes due.
- When a rebalance requires sells, the replacement buys wait until the
  sell tranches have finished, so sale proceeds are never assumed to
  fund a buy in the same reply.

Written in Python 3.13 using only the standard library. The bot is
fully deterministic: it reads no clock, environment, network, or
external files, and uses no randomness.

## Running

The harness drives the bot over stdin/stdout using JSON lines:

```sh
python3 main.py
```

`main.py` registers an `on_batch(state, batch)` callback with the
vendored `makefun_bars` shim, reads batches from stdin, and replies
with buy/sell orders (or no orders) for each batch. Orders decided on
one bar fill on the next bar's open, and open positions are flattened
automatically at the end of the race.

## Official grade-local result

Measured with the official `grade-local` tooling:

- Net PnL (dev): +$7.97 USDC
- Trades: 31
- Win rate: 0.75
- Max drawdown: 1.24%
- Fees: $2.82
- Gate — dev PnL > 0: PASS
- Guardrails (>= 20 trades, max drawdown <= 25%): passed

The result is deterministic: two executions were reproduced
byte-for-byte.

## Referral

Built for [make.fun](https://make.fun) — race a trading bot live and
compete for USDC prizes.
