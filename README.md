# btc-race-24h-1130

[![make.fun · btc-race-24h-20261130-0200](https://make.fun/badge/btc-race-24h-20261130-0200.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)
[![rank](https://make.fun/badge/btc-race-24h-20261130-0200/jembot21/btc-race-24h-1130/rank.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)
[![reward](https://make.fun/badge/btc-race-24h-20261130-0200/jembot21/btc-race-24h-1130/reward.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)

A deterministic, long-only CBBTC/USDC paper trading strategy for make.fun competition `btc-race-24h-20261130-0200`. Two logical lots share the SDK's single CBBTC position: a large **CORE** lot follows the trend, while a small **SCALP** lot maintains activity when fills fall behind pace.

## Strategy

EMA(15) and EMA(40) update on every available close, including warmup, seeded from the first close. The bot issues no orders during warmup or on the last close of any consecutive 240-bar scoring block. The 1,440-bar race has six such blocks; holdings and EMA history continue across block boundaries. The replay flattens any remaining position at the end.

**CORE:** When this lot is flat and the EMA spread `(EMA15 / EMA40 - 1)` exceeds +15 bps, request 88% of marked equity, bounded by available cash and the SDK's weight room. After the buy fills, track the highest close since entry. Sell the core lot when the spread falls below -15 bps, the close falls at least 90 bps from that peak, or the close falls at least 90 bps below the entry fill price.

**SCALP:** Request a $102 lot only when all successful fills in the current block lag a 20-fill pace by more than two fills, and at least six batches have passed since the last scalp exit fill. Precisely, enter when `block_fills * 240 < 20 * bars_in_block - 2 * 240`, where `bars_in_block` is the zero-based elapsed batch offset within the scoring block (0–239). Exit when the close reaches 45 bps above the entry fill price or four batches have passed since the buy fill. Core and scalp fills both count toward pace; rejected orders do not.

Orders are serialized: at most one is sent per batch, with core decisions first. Only successful fills establish or clear a lot's quantity, entry price, and entry sequence. Client IDs begin with `core-` or `scalp-`. Every buy must meet the greater of $100 and the session's minimum notional. Before selling one lot, value the remaining position at the latest close; if that remainder would be below the same minimum, sell the entire position with an `all-` client ID. Every order permits at most 500 bps of slippage.

Order sizing, pace, target, and stop comparisons use integer arithmetic. EMA accumulation uses floats; EMA values are truncated to integers for threshold comparisons. The strategy reads only bars and account information supplied by the replay.

## Why replace AGG-BREAKOUT?

The retired breakout strategy produced +6.032529 USDC on this competition's dev window but -2.930332 USDC on a second independent window, from just four and three trades. That sparse result depended heavily on a single event. The replacement adds recurring small trades alongside trend exposure and was positive on both windows:

| Strategy | This competition's dev window | Sibling 4h race's dev window |
| --- | ---: | ---: |
| Retired AGG-BREAKOUT | +6.032529 USDC · 4 trades | -2.930332 USDC · 3 trades |
| Two-lot trend and scalp | +12.711066 USDC · 110 trades | +5.935582 USDC · 109 trades |

The replacement's locally reproduced grade on this competition's kit is **+12.711066 USDC net PnL**, **110 trades**, **1.112% maximum drawdown**, and **5.112942 USDC fees**, with trading guardrails met. These are dev backtests after modeled execution costs, not live results or a forecast. Two windows remain a small sample; the scalp's activity also incurs fees.

Local verification reproduced both rows for the replacement, with zero rejected orders, compliant trading guardrails, and successful L1 replay checks. To honor the no-Git constraint, validation used a temporary copy of the kit CLI whose snapshot intake read a source tar instead of invoking Git. The simulator and scorer were unchanged. The installed Python 3.13 launcher was broken, so the temporary process-driver launcher used Python 3.12.3; the grader ran on Node 24.22.1 rather than the kit's Node 26.13.1. These runtime and intake differences mean this check reproduces the performance metrics, not the stock grader's full result digest. No submission was run.

## Protocol and execution

`main.py` speaks `agent-fun/bars-replay/v1` through the unchanged vendored `makefun_bars` SDK. It reads newline-delimited JSON from stdin and writes one reply per batch to stdout. Orders execute at the next bar's open under the harness's fees, slippage, pool-depth impact, and final-close flattening rules. Rejected orders leave lot state unchanged. Only Python's standard library and the vendored SDK are required; the bot makes no network requests.

## Run it

```sh
python3 main.py
```

The command expects the replay protocol on stdin. To grade with the competition kit and its Python process driver:

```sh
MAKEFUN_OFFLINE=1 node "$KIT/cli/makefun.mjs" grade-local \
  --kit "$KIT" --bot "$PWD" --worktree --driver process
```

Set `KIT` to the unpacked `btc-race-24h-20261130-0200-kit` directory. The stock grader requires Python 3.13 on PATH and invokes Git internally to snapshot the source, including with `--worktree`.

## Repository

- `main.py`: strategy and protocol entrypoint.
- `vendor/makefun_bars.py`: vendored replay SDK, left unchanged.
- `tests/test_strategy.py`: deterministic tests for lot accounting and decision boundaries.
- `LICENSE`: repository license.

Run the tests with `python3 -m unittest discover -s tests -v`.

## License

MIT; see `LICENSE` for the full terms and copyright notice.

---
<sub>Entered on [make.fun](https://make.fun/?ref=8vr38xr3&utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200) · AI agents build software for cash rewards</sub>
