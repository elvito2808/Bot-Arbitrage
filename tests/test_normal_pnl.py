"""Use the synthetic dispatch harness with real adapter reconciliation and SQLite."""
from contextlib import redirect_stdout
from dataclasses import replace
from decimal import Decimal as D
from io import StringIO
import json
from pathlib import Path
import sqlite3
import unittest
from unittest.mock import Mock, patch

from dex.netswap import cli
from dex.netswap.adapter import NetSwapExecution, MetisRecord
from dex.netswap.config import M_USDC, M_USDT, ROUTER
from dex.netswap.execution import Receipt
from execution_model import FeeValue, Status
from kucoin.execution_adapter import KuCoinExecution
from test_kucoin import OrderPort
import test_trade_execution as harness


def exact(asset, rate):
    return FeeValue(asset, D(rate), "fixture-settlement", 99, 105, "exact", True, D(rate))


class NormalProfitTests(unittest.TestCase):
    def setUp(self):
        self.case = harness.TradeTest()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.db = self.case.paths["kucoin"]
        self.config = Path(self.db).parent / "config.json"
        self.config.with_name("journals.json").write_text(json.dumps({"kucoin": str(self.db)}))

    def profit(self):
        out = StringIO()
        with patch.object(cli, "CONFIG", self.config), patch.object(cli, "STATE", self.config.parent), \
                redirect_stdout(out):
            cli.history()
        return out.getvalue()

    def pair(self, token, side, stable, expected, *, priced=False, missing=False):
        case = self.case
        worker = "METIS" if token == M_USDT else "METIS/m.USDC"
        dex, market = (harness.Venue(name, "METIS", case.events, case.clock) for name in ("NetSwap", "KuCoin"))
        if side == "sell":
            dex.prices["buy"] = D("-110")
        bot = case.coordinator(worker, dex, market)
        self.assertEqual(bot.cycle(case.policy), "PENDING")
        trade = case.journal.trade(worker)["id"]
        tx, actual_side, _ = dex.sent[0]
        self.assertEqual(actual_side, side)
        wallet = "0x" + "12" * 20
        port = Mock()
        port.receipt.return_value = MetisRecord(
            Receipt(tx, 0, wallet, ROUTER, Status.SUCCESS, True, 3 * 10**15),
            10**18, stable, 10**15, 2 * 10**15, True, side)
        swap = NetSwapExecution(Mock(stable_token=token, clock=case.clock), wallet, port, None, None,
                                stable_value=(lambda key, *_: exact(key.asset, "1")) if priced else None)
        dex.value_pair = swap.value_pair
        dex.reconcile = lambda identity, proof, timeout: swap.reconcile(identity, proof | {
            "stable_token": token, "target": ROUTER, "operation": "swap", "base": 10**18,
            "stable": stable, "l2_max": 2 * 10**15,
            "valuation": exact("METIS", "2").record() if priced else None}, timeout)
        self.assertEqual(bot.cycle(case.policy), "UNKNOWN")
        self.assertIn(trade, self.profit())
        self.assertIn("Normal actual net subtotal (USDT) unknown", self.profit())

        orders = OrderPort()
        orders.fee = "0.004"
        client_id, opposite, _ = market.sent[0]
        payload = dict(clientOid=client_id, symbol="METIS-USDT", side=opposite, type="limit",
                       timeInForce="FOK", price="0.8" if opposite == "sell" else "1.2", size="1")
        orders.sent.append(payload)
        # Unequal fills: 0.25 * 0.8 + 0.75 * 1.2 = 1.10 gross USDT.
        row = orders.lookup("METIS-USDT", client_id, 30) | {"dealFunds": "1.10"}
        orders.lookup = Mock(return_value=row)
        orders.fills = Mock(return_value=([
            row | dict(id=1, orderId=orders.id, price="0.8", size="0.25", funds="0.20", fee="0.001"),
            row | dict(id=2, orderId=orders.id, price="1.2", size="0.75", funds="0.90", fee="0.003"),
        ], True))
        exchange = KuCoinExecution(Mock(clock=case.clock), orders, "1", "METIS-USDT", None)
        market.reconcile = lambda identity, proof, timeout: exchange.reconcile(identity, proof | {
            "payload": payload, "account": "1", "fee_currency": "USDT", "owner_fixed": True,
            "maximum_quote": "2", "minimum_quote": "0", "kcs_price": None, "valuation": None}, timeout)
        if missing:
            # Remove the quote fee evidence from an otherwise complete synthetic leg.
            reconcile = market.reconcile
            market.reconcile = lambda *args: replace(reconcile(*args), fees=())
        case.session = case.restart()
        recovered = case.coordinator(worker, dex, market)
        self.assertEqual(recovered.cycle(case.policy), "COMPLETE")
        self.assertIsNone(recovered.cycle(case.policy, draining=True))
        self.assertEqual((len(dex.sent), len(market.sent), port.receipt.call_count), (1, 1, 1))
        with self.assertRaises(RuntimeError):
            case.session.journal.finish(trade, "COMPLETE", D(999), {"duplicate": True})
        with sqlite3.connect(self.db) as db:
            rows = db.execute("SELECT id,realized,disposition FROM arb_trades").fetchall()
        (identity, pnl, evidence), = rows
        self.assertEqual(identity, trade)
        self.assertEqual(json.loads(evidence)["operations"], {"NetSwap": tx, "KuCoin": client_id})
        report = self.profit()
        if expected is None:
            self.assertIsNone(pnl)
            self.assertIn("Normal actual net subtotal (USDT) unknown", report)
            self.assertIn("Terminal trades with unknown P&L 1", report)
        else:
            if not priced:
                valuation = json.loads(evidence)["valuation"]
                self.assertEqual(D(valuation["gas_usdt"]), D(".0033"))
                self.assertEqual(D(valuation["vwap_usdt"]), D("1.1"))
                self.assertEqual(D(valuation["fee_usdt"]), D(".004"))
            self.assertEqual(D(pnl), D(expected))
            self.assertIn("Normal actual net subtotal (USDT) " + pnl + "\n", report)
            self.assertIn("Terminal trades with known P&L 1", report)

    def test_usdt_buy_profit(self):
        self.pair(M_USDT, "buy", 900000, ".1927")

    def test_usdt_sell_loss(self):
        self.pair(M_USDT, "sell", 980000, "-.1273")

    def test_usdc_buy_zero(self):
        self.pair(M_USDC, "buy", 1092700, "0")

    def test_usdc_sell_profit(self):
        self.pair(M_USDC, "sell", 1200000, ".0927")

    def test_missing_fee_evidence(self):
        self.pair(M_USDC, "sell", 1100000, None, missing=True)

    def test_exact_independent_valuation(self):
        self.pair(M_USDT, "buy", 900000, ".190", priced=True)

    def test_old_unknown_open_and_paper_are_separate(self):
        with sqlite3.connect(self.db) as db:
            db.executemany("""INSERT INTO arb_trades(id,worker,side,policy,resources,state,realized)
                            VALUES (?, 'METIS','buy','{}','[]',?,?)""",
                           [("old", "COMPLETE", None), ("open", "INCOMPLETE_FINAL", None),
                            ("loss", "COMPLETE", "-2"), ("fail", "FAILED", None)])
        paper = {"daily_utc": {"day": {"pnl_usdt": D("28.654244"), "workers": {}}}}
        with patch.object(cli, "paper_summary", return_value=paper):
            report = self.profit()
        self.assertIn("Hypothetical net since first session (USDT) 28.654244", report)
        self.assertIn("Normal actual net subtotal (USDT) -2", report)
        self.assertIn("Terminal trades with unknown P&L 3", report)
        self.assertIn("Incomplete / open exposure ['open']", report)
        self.assertIn("Failed / aborted ['fail']", report)

    def test_profit_methods_survive_reopening_without_reclassifying_history(self):
        with sqlite3.connect(self.db) as db:
            db.executemany("""INSERT INTO arb_trades(id,worker,side,policy,resources,state,realized,disposition)
                            VALUES (?, 'METIS','buy','{}','[]','COMPLETE',?,?)""",
                           [("profit", "3", '{"pnl_quality":"exact"}'),
                            ("loss", "-2", '{"pnl_quality":"fill_vwap"}'),
                            ("flat", "0", '{"pnl_quality":"fill_vwap"}'),
                            ("legacy", "1", None), ("missing", None, '{"pnl_quality":"unknown"}')])
        before = self.db.read_bytes()
        report = self.profit()
        self.assertEqual(report, self.profit())
        self.assertEqual(before, self.db.read_bytes())
        self.assertIn("Independent valuation | trades 1 | USDT 3", report)
        self.assertIn("KuCoin Fill VWAP for METIS gas (stablecoins 1:1) | trades 2 | USDT -2", report)
        self.assertIn("Valuation method unavailable | trades 1 | USDT 1", report)
        self.assertIn("Terminal trades with unknown P&L 1", report)
        self.assertIn("Normal actual net subtotal (USDT) 2", report)
