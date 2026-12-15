from dataclasses import replace
from decimal import Decimal as D
import unittest

from arbitrage import BalanceSnapshot, Evidence, Leg, evaluate


class EvaluationTest(unittest.TestCase):
    def setUp(self):
        self.now = 10
        self.buy = Leg("NetSwap", "METIS", "m.USDT", "buy", D(50), D(50), D(500), D("500.1"),
                       D(1), D(1), None, None, (("m.USDT", D(501)), ("METIS", D(1))),
                       "Router", 9, 14, Evidence.VERIFIED, embedded=("pool fee",))
        self.sell = Leg("KuCoin", "METIS", "USDT", "sell", D(50), D(50), D(504), D("503.25"),
                        D(2), D(2), "USDT", D(2), (("METIS", D(50)),), "WS", 9, 15, Evidence.VERIFIED)
        self.balances = {
            "NetSwap": BalanceSnapshot({"m.USDT": D(550), "METIS": D(1)}, 0, 300),
            "KuCoin": BalanceSnapshot({"METIS": D(50)}, 2, 302),
        }

    def assess(self, buy=None, sell=None, balances=None, clock=None):
        return evaluate(buy or self.buy, sell or self.sell, self.balances if balances is None else balances,
                        D("0.15"), clock=clock or (lambda: self.now))

    def test_generic_stables_strict_equality_and_both_profits(self):
        result = self.assess()
        self.assertEqual((result.profit, result.bounded_profit), (D(1), D(".15")))
        self.assertEqual(result.status, "below_threshold")
        with_profit = self.assess(sell=replace(self.sell, limit=D("503.250001")))
        self.assertEqual(with_profit.status, "evidence_qualified_hypothetical")
        below = self.assess(sell=replace(self.sell, limit=D("503.249999")))
        self.assertFalse(below.above_threshold)

    def test_indicative_partial_and_funds_insufficient_preserve_profit(self):
        market = replace(self.sell, limit=D(504), evidence=Evidence.INDICATIVE)
        self.assertEqual(self.assess(sell=market).status, "indicative")
        missing = self.assess(sell=replace(market, evidence=Evidence.PARTIAL, notes=("L1 unknown",)))
        self.assertIsNone(missing.profit)
        self.assertEqual(missing.subtotal, D(1))
        shortage = self.assess(sell=market, balances=self.balances | {
            "KuCoin": BalanceSnapshot({"METIS": D(49)}, 1, 301)
        })
        self.assertEqual(shortage.status, "insufficient_funds")
        self.assertEqual(shortage.profit, D(1))
        self.assertIn("insufficient METIS", shortage.reasons[0])

    def test_invalid_pair_volume_amount_and_expiry_are_unknown(self):
        for changes in ({"base": "OTHER"}, {"target": D(49)}, {"gross": D("NaN")},
                        {"gross_base": D(49)}, {"expires": 10}, {"received": 11}, {"expires": "15"},
                        {"stable": "EUR"}, {"limit": D(505)}):
            with self.subTest(changes=changes):
                self.assertEqual(self.assess(sell=replace(self.sell, **changes)).status, "unknown")
        times = iter((10, 14))
        self.assertEqual(self.assess(clock=lambda: next(times)).status, "unknown")

    def test_balance_timestamps_missing_and_duplicate_required_asset(self):
        stale = self.balances | {"KuCoin": BalanceSnapshot({"METIS": D(50)}, 1, 10)}
        self.assertEqual(self.assess(balances=stale).funding, "unknown")
        buy = replace(self.buy, required=self.buy.required + (("METIS", D(".1")),))
        self.assertEqual(self.assess(buy=buy).funding, "insufficient")

    def test_base_fee_uses_exact_net_without_separate_deduction(self):
        sell = replace(self.sell, gross_base=D(49), fee_currency="METIS", fee_amount=D(1),
                       observed_cost=D(0), bounded_cost=D(0),
                       embedded=("base fee reflected in gross size",))
        self.assertEqual(self.assess(sell=sell).profit, D(3))
        self.assertEqual(self.assess(sell=replace(sell, fee_amount=D(2))).status, "unknown")
