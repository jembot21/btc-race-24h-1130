"""AGG-BREAKOUT: long-only cbBTC momentum with a close-based trailing exit.

Record CBBTC closes and highs from the first batch, including warmup. While
flat, buy only when the close strictly exceeds the previous 60 bars' highest
high. Spend the smaller of 99.5% of available cash and the SDK's weight room,
subject to hello's minimum notional. Allow at most six filled entries.

After a buy fills, track the highest close from that fill bar onward. Sell
the entire holding when a close is at least 1% below that peak. Subsequent
breakouts may re-enter. No orders are sent during warmup or on the final
bar of the 1,440-minute race; the replay flattens any remaining holding at
the final close. Order sizes and trigger comparisons use integers only.

The original 3% trail and CALM alternative both lost money on this kit's
dev window. A coarse nearby-parameter check selected the 1% trail, keeping
the 60-bar lookback and six-entry cap fixed; it passed the real dev gate
and stayed profitable in the choppy and crash stress scenarios.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "vendor"))
from makefun_bars import BPS, run

SYMBOL = "CBBTC"
LOOKBACK = 60
TRAIL_BPS = 100
MAX_ENTRIES = 6
SIZE_BPS = 9950
MAX_SLIPPAGE_BPS = 500
RACE_BARS = 1440


class Strategy:
    def __init__(self):
        self.closes = []
        self.highs = []
        self.peak_close = 0
        self.entries = 0

    def on_batch(self, state, batch):
        for fill in batch["fills"]:
            if fill["symbol"] == SYMBOL and fill["status"] == "filled":
                if fill["side"] == "buy":
                    self.entries += 1
                    self.peak_close = 0
                elif fill["side"] == "sell":
                    self.peak_close = 0

        bar = next((b for b in batch["bars"] if b["symbol"] == SYMBOL), None)
        if bar is None:
            return []
        close = int(bar["c"])
        previous_highs = self.highs[-LOOKBACK:]
        self.closes.append(close)
        self.highs.append(int(bar["h"]))
        last_close_ms = state.hello["first_close_ms"] + (state.warmup_bars + RACE_BARS - 1) * 60_000
        if state.warming_up or state.t >= last_close_ms:
            return []

        holding = state.positions.get(SYMBOL)
        if holding is not None and holding.qty > 0:
            self.peak_close = max(self.peak_close, close)
            if close * BPS <= self.peak_close * (BPS - TRAIL_BPS):
                return [{"side": "sell", "symbol": SYMBOL, "qty": holding.qty,
                         "max_slippage_bps": MAX_SLIPPAGE_BPS}]
            return []

        if self.entries >= MAX_ENTRIES or len(previous_highs) < LOOKBACK:
            return []
        if close <= max(previous_highs):
            return []
        notional = min(state.cash * SIZE_BPS // BPS, state.weight_room(SYMBOL))
        minimum = int(state.hello["fees"]["min_notional_quote_units"])
        if notional < minimum:
            return []
        return [{"side": "buy", "symbol": SYMBOL, "notional_quote_units": notional,
                 "max_slippage_bps": MAX_SLIPPAGE_BPS}]


if __name__ == "__main__":
    run(Strategy().on_batch)
