"""Offline tests for market rules and default assumptions: python -m unittest test_market_defaults."""
import unittest
from types import SimpleNamespace

from core_models import SetupScore, SetupSnapshot
from market_defaults import (apply_krx_ticks, apply_krx_ticks_to_snapshot, default_costs_pct,
                             default_gap_pct, krx_tick_size, round_to_krx_tick)
from risk_engine import build_risk_snapshot
from trade_core import Costs, position_size


class KrxTickTests(unittest.TestCase):
    def test_tick_bands(self):
        cases = [(1_999, 1), (2_000, 5), (4_995, 5), (5_000, 10), (19_990, 10), (20_000, 50),
                 (49_950, 50), (50_000, 100), (199_900, 100), (200_000, 500), (499_500, 500), (500_000, 1_000)]
        for price, tick in cases:
            self.assertEqual(krx_tick_size(price), tick, price)

    def test_rounding_direction(self):
        self.assertEqual(round_to_krx_tick(48_237.4512, "down"), 48_200)
        self.assertEqual(round_to_krx_tick(48_237.4512, "up"), 48_250)
        self.assertEqual(round_to_krx_tick(70_000.0000001, "up"), 70_000)  # float noise is not a new tick
        self.assertEqual(round_to_krx_tick(1_234.6, "down"), 1_234)
        self.assertIsNone(round_to_krx_tick(None))

    def test_setup_prices_are_orderable_and_conservative(self):
        raw = SetupScore("Pullback", 70, "READY", {}, {}, trigger=None, invalidation=48_237.45,
                         entry_price=50_012.3, stop_loss=48_237.45, target1=54_321.9, target2=57_777.7,
                         risk_reward1=2.3, risk_reward2=4.3, risk_pct=3.55)
        out = apply_krx_ticks(raw)
        for value in (out.entry_price, out.stop_loss, out.target1, out.target2):
            self.assertEqual(value % krx_tick_size(value), 0)
        self.assertGreaterEqual(out.entry_price, raw.entry_price)
        self.assertLessEqual(out.stop_loss, raw.stop_loss)
        self.assertLessEqual(out.target1, raw.target1)
        expected_rr = round((out.target1 - out.entry_price) / (out.entry_price - out.stop_loss), 2)
        self.assertEqual(out.risk_reward1, expected_rr)
        self.assertIsNone(out.trigger)
        snap = apply_krx_ticks_to_snapshot(SetupSnapshot(raw, raw, "Pullback Preferred", ""))
        self.assertEqual(snap.momentum.stop_loss, out.stop_loss)


class DefaultCostTests(unittest.TestCase):
    def test_kr_defaults_include_sell_tax(self):
        kr = default_costs_pct("005930.KS")
        self.assertAlmostEqual(kr["sell_tax"], 0.20)
        self.assertEqual(default_costs_pct("035720.KQ"), kr)
        self.assertEqual(default_costs_pct("NVDA")["sell_tax"], 0.0)
        for market in ("KR", "US"):
            costs = default_costs_pct(market)
            self.assertTrue(all(v >= 0 for v in costs.values()))
            self.assertGreater(costs["buy_fee"] + costs["slippage"], 0)

    def test_default_costs_increase_sizing_loss(self):
        kr = default_costs_pct("KR")
        costs = Costs(kr["buy_fee"] / 100, kr["sell_fee"] / 100, kr["sell_tax"] / 100, kr["slippage"] / 100)
        free = position_size(10_000_000, 10_000_000, 50_000, 48_000, 56_000)
        real = position_size(10_000_000, 10_000_000, 50_000, 48_000, 56_000, costs=costs, gap_pct=default_gap_pct(3.0))
        self.assertGreater(real["주당 손실"], free["주당 손실"])
        self.assertLessEqual(real["수량"], free["수량"])

    def test_gap_default_follows_atr(self):
        self.assertEqual(default_gap_pct(3.0), 1.5)
        self.assertEqual(default_gap_pct(0.2), 0.5)
        self.assertEqual(default_gap_pct(40.0), 10.0)
        self.assertEqual(default_gap_pct(None), 1.0)
        self.assertEqual(default_gap_pct(float("nan")), 1.0)


class UnknownEarningsTests(unittest.TestCase):
    def _inputs(self):
        tech = SimpleNamespace(dist_ema20_atr=0.5, rsi=55, atr_pct=2.5, dollar_volume=50_000_000)
        market = SimpleNamespace(market="US", score=60, label="Neutral")
        return tech, market

    def test_unknown_date_is_not_safer_than_known_far_date_on_live_screen(self):
        tech, market = self._inputs()
        far = build_risk_snapshot(tech, market, 60)
        live_unknown = build_risk_snapshot(tech, market, None, unknown_earnings_risk=45.0)
        self.assertGreater(live_unknown.score, far.score)
        self.assertEqual(live_unknown.earnings, "Unknown · Check Date")

    def test_historical_replay_default_unchanged(self):
        tech, market = self._inputs()
        self.assertEqual(build_risk_snapshot(tech, market, None).earnings, "Unknown / Normal")


if __name__ == "__main__":
    unittest.main()
