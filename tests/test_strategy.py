"""Decision boundaries with the real vendored SDK; no market or network fixture."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from main import Strategy
from makefun_bars import BarsState, Holding

PRICE = 10_000_000_000  # $100,000 at price_scale=5.
QUOTE = 1_000_000
HELLO = {
    "capital": {"quote_scale": 6, "quote_units": str(1000 * QUOTE)},
    "symbols": [{"symbol": "CBBTC", "qty_scale": 8, "price_scale": 5}],
    "caps": {"max_weight_bps": 10_000},
    # The strategy must enforce $100 even when the session permits less.
    "fees": {"min_notional_quote_units": str(QUOTE)},
}


def state(seq=0, warmup=0):
    result = BarsState(dict(HELLO, warmup_bars=warmup))
    result.seq = seq
    result.latest["CBBTC"] = {"c": str(PRICE)}
    return result


def batch(close=PRICE, fills=()):
    return {"bars": [{"symbol": "CBBTC", "c": str(close)}],
            "fills": list(fills)}


def fill(name, side="buy", qty=102_000, status="filled"):
    return {"symbol": "CBBTC", "client_id": name + "-order",
            "status": status, "side": side, "qty": str(qty),
            "price": str(PRICE)}


class StrategyTests(unittest.TestCase):
    def test_warmup_updates_emas_without_orders(self):
        bot = Strategy()
        s = state(0, warmup=40)
        self.assertEqual(bot.on_batch(s, batch()), [])
        s.seq = 1
        self.assertEqual(bot.on_batch(s, batch(PRICE * 2)), [])
        self.assertGreater(bot.fast, bot.slow)
        self.assertFalse(bot.lots)

    def test_final_close_of_each_scoring_block_is_silent(self):
        for block in range(6):
            bot = Strategy()
            bot.fast, bot.slow = PRICE * 1.01, float(PRICE)
            s = state(40 + (block + 1) * 240 - 1, warmup=40)
            self.assertEqual(bot.on_batch(s, batch()), [])

    def test_pace_strict_boundary_and_core_fills_count(self):
        bot = Strategy()
        s = state(24)
        self.assertEqual(bot.on_batch(s, batch()), [])
        s.seq = 25
        orders = bot.on_batch(s, batch())
        self.assertEqual(orders[0]["notional_quote_units"], 102 * QUOTE)
        self.assertFalse(bot.lots)  # Orders do not establish lots.
        other = Strategy()
        s = state(25)
        self.assertEqual(other.on_batch(s, batch(fills=[fill("core")])), [])
        self.assertEqual(other.block_fills, 1)

    def test_fill_accounting_rejections_and_all_exit(self):
        bot = Strategy()
        s = state()
        bot.on_batch(s, batch(fills=[fill("scalp", status="rejected")]))
        self.assertFalse(bot.lots)
        self.assertEqual(bot.block_fills, 0)
        bot.on_batch(s, batch(fills=[fill("core", qty=880_000), fill("scalp")]))
        self.assertEqual(bot.lots["core"], {"qty": 880_000, "price": PRICE, "seq": 0})
        self.assertEqual(bot.lots["scalp"]["qty"], 102_000)
        s.seq = 1
        bot.on_batch(s, batch(fills=[fill("all", side="sell", status="rejected")]))
        self.assertEqual(len(bot.lots), 2)
        bot.on_batch(s, batch(fills=[fill("all", side="sell")]))
        self.assertFalse(bot.lots)
        self.assertEqual(bot.last_scalp_exit, 1)
        self.assertEqual(bot.block_fills, 3)

    def test_block_reset_uses_scoring_origin(self):
        bot = Strategy()
        s = state(40 + 239, warmup=40)
        bot.on_batch(s, batch(fills=[fill("scalp")]))
        self.assertEqual(bot.block_fills, 1)
        s.seq += 1
        bot.on_batch(s, batch(fills=[fill("scalp", side="sell")]))
        self.assertEqual(bot.block, 1)
        self.assertEqual(bot.block_fills, 1)

    def test_core_priority_and_equity_sizing(self):
        bot = Strategy()
        bot.fast, bot.slow = PRICE * 1.01, float(PRICE)
        orders = bot.on_batch(state(25), batch())
        self.assertEqual(len(orders), 1)
        self.assertTrue(orders[0]["client_id"].startswith("core-"))
        self.assertEqual(orders[0]["notional_quote_units"], 880 * QUOTE)

    def test_size_bounds_and_minimum(self):
        bot = Strategy()
        s = state()
        s.cash = 99 * QUOTE
        self.assertEqual(bot.buy(s, "core", 880 * QUOTE), [])
        s.cash = 200 * QUOTE
        self.assertEqual(bot.buy(s, "core", 880 * QUOTE)[0]["notional_quote_units"], 200 * QUOTE)
        s.positions["CBBTC"] = Holding(950_001, 0)
        self.assertEqual(bot.buy(s, "scalp", 102 * QUOTE), [])

    def test_partial_sale_guard_strict_minimum(self):
        bot = Strategy()
        bot.lots["core"] = {"qty": 880_000, "price": PRICE, "seq": 0}
        s = state()
        for remainder, prefix in ((99_999, "all-"), (100_000, "core-")):
            s.positions["CBBTC"] = Holding(880_000 + remainder, 0)
            order = bot.sell(s, "core")[0]
            self.assertTrue(order["client_id"].startswith(prefix))
            self.assertEqual(order["qty"], 880_000 + remainder if prefix == "all-" else 880_000)

    def test_scalp_hold_target_and_cooldown_from_fills(self):
        bot = Strategy()
        s = state(25)
        s.positions["CBBTC"] = Holding(102_000, 0)
        bot.on_batch(s, batch(fills=[fill("scalp")]))
        s.seq = 28
        self.assertEqual(bot.on_batch(s, batch()), [])
        s.seq = 29
        self.assertEqual(bot.on_batch(s, batch())[0]["side"], "sell")
        self.assertIn("scalp", bot.lots)
        s.seq = 30
        s.positions.clear()
        bot.on_batch(s, batch(fills=[fill("scalp", side="sell")]))
        for seq in (34, 35, 36):
            s.seq = seq
            # Artificially lag pace to isolate the cooldown.
            bot.block_fills = 0
            orders = bot.on_batch(s, batch())
            self.assertEqual(bool(orders), seq == 36)
        bot = Strategy()
        s = state(25)
        s.positions["CBBTC"] = Holding(102_000, 0)
        bot.on_batch(s, batch(fills=[fill("scalp")]))
        s.seq = 26
        target = PRICE * 10_045 // 10_000
        self.assertEqual(bot.on_batch(s, batch(target - 1)), [])
        self.assertEqual(bot.on_batch(s, batch(target))[0]["side"], "sell")

    def test_core_peak_entry_stop_and_spread_exit(self):
        for scenario in ("entry", "peak", "spread"):
            bot = Strategy()
            s = state(10)
            s.positions["CBBTC"] = Holding(880_000, 0)
            bot.on_batch(s, batch(fills=[fill("core", qty=880_000)]))
            s.seq = 11
            if scenario == "peak":
                bot.peak_close = PRICE * 102 // 100
                close = bot.peak_close * 9910 // 10_000
            elif scenario == "entry":
                close = PRICE * 9910 // 10_000
            else:
                bot.fast, bot.slow = PRICE * .99, float(PRICE)
                close = PRICE
            self.assertEqual(bot.on_batch(s, batch(close))[0]["side"], "sell")


if __name__ == "__main__":
    unittest.main()
