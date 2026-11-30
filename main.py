"""Two fill-accounted CBBTC lots: EMA trend exposure and a paced $102 scalp."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "vendor"))
from makefun_bars import BPS, run

SYMBOL = "CBBTC"
FAST = 15
SLOW = 40
TREND_BPS = 15
TRAIL_BPS = 90
CORE_SIZE_BPS = 8800
SCALP_USDC = 102
SCALP_TARGET_BPS = 45
SCALP_HOLD = 4
SCALP_COOLDOWN = 6
SCALP_PACE_FILLS = 20
SCALP_PACE_BUFFER = 2
MAX_SLIPPAGE_BPS = 500
BLOCK_BARS = 240


class Strategy:
    def __init__(self):
        self.fast = None
        self.slow = None
        self.lots = {}
        self.peak_close = 0
        self.block = None
        self.block_fills = 0
        self.last_scalp_exit = -10**9

    def sell(self, state, name):
        """Close a lot, or the whole position if the other lot would be dust."""
        qty = self.lots[name]["qty"]
        holding = state.positions.get(SYMBOL)
        if holding is None or holding.qty <= 0:
            return []
        qty = min(qty, holding.qty)
        remainder = holding.qty - qty
        minimum = max(100 * 10**state.hello["capital"]["quote_scale"],
                      int(state.hello["fees"]["min_notional_quote_units"]))
        prefix = name
        if remainder and state.value(SYMBOL, remainder) < minimum:
            qty = holding.qty
            prefix = "all"
        return [{"side": "sell", "symbol": SYMBOL, "qty": qty,
                 "client_id": f"{prefix}-{state.seq}",
                 "max_slippage_bps": MAX_SLIPPAGE_BPS}]

    def buy(self, state, name, notional):
        notional = min(notional, state.cash, state.weight_room(SYMBOL))
        minimum = max(100 * 10**state.hello["capital"]["quote_scale"],
                      int(state.hello["fees"]["min_notional_quote_units"]))
        if notional < minimum:
            return []
        return [{"side": "buy", "symbol": SYMBOL,
                 "notional_quote_units": notional,
                 "client_id": f"{name}-{state.seq}",
                 "max_slippage_bps": MAX_SLIPPAGE_BPS}]

    def on_batch(self, state, batch):
        scoring_seq = state.seq - state.warmup_bars
        block = scoring_seq // BLOCK_BARS
        if block != self.block:
            self.block = block
            self.block_fills = 0

        for fill in batch["fills"]:
            if fill["symbol"] != SYMBOL or fill["status"] != "filled":
                continue
            self.block_fills += 1
            name = fill["client_id"].split("-", 1)[0]
            if fill["side"] == "buy" and name in ("core", "scalp"):
                self.lots[name] = {"qty": int(fill["qty"]),
                                   "price": int(fill["price"]),
                                   "seq": state.seq}
                if name == "core":
                    self.peak_close = 0
            elif fill["side"] == "sell":
                if name == "all":
                    if "scalp" in self.lots:
                        self.last_scalp_exit = state.seq
                    self.lots.clear()
                    self.peak_close = 0
                elif name in ("core", "scalp"):
                    self.lots.pop(name, None)
                    if name == "scalp":
                        self.last_scalp_exit = state.seq
                    else:
                        self.peak_close = 0

        bar = next((bar for bar in batch["bars"] if bar["symbol"] == SYMBOL), None)
        if bar is None:
            return []
        close = int(bar["c"])
        if self.fast is None:
            self.fast = self.slow = float(close)
        else:
            self.fast += (close - self.fast) * 2 / (FAST + 1)
            self.slow += (close - self.slow) * 2 / (SLOW + 1)
        if "core" in self.lots:
            self.peak_close = max(self.peak_close, close)
        if state.warming_up or (scoring_seq + 1) % BLOCK_BARS == 0:
            return []

        # Integer EMA snapshots keep all trigger comparisons in integer space.
        fast, slow = int(self.fast), int(self.slow)
        core = self.lots.get("core")
        if core:
            if (fast * BPS < slow * (BPS - TREND_BPS)
                    or close * BPS <= self.peak_close * (BPS - TRAIL_BPS)
                    or close * BPS <= core["price"] * (BPS - TRAIL_BPS)):
                return self.sell(state, "core")
        elif fast * BPS > slow * (BPS + TREND_BPS):
            orders = self.buy(state, "core", state.equity * CORE_SIZE_BPS // BPS)
            if orders:
                return orders

        scalp = self.lots.get("scalp")
        if scalp:
            if (close * BPS >= scalp["price"] * (BPS + SCALP_TARGET_BPS)
                    or state.seq - scalp["seq"] >= SCALP_HOLD):
                return self.sell(state, "scalp")
        else:
            # Elapsed batch offsets: the first scoring close has offset zero.
            bars_in_block = scoring_seq % BLOCK_BARS
            if (self.block_fills * BLOCK_BARS
                    < SCALP_PACE_FILLS * bars_in_block - SCALP_PACE_BUFFER * BLOCK_BARS
                    and state.seq - self.last_scalp_exit >= SCALP_COOLDOWN):
                return self.buy(state, "scalp", SCALP_USDC * 10**state.hello["capital"]["quote_scale"])
        return []


if __name__ == "__main__":
    run(Strategy().on_batch)
