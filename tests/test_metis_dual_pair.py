"""Approved reference scenarios exercised through the fee-aware service and real ABI codec."""
from dataclasses import replace
from decimal import Decimal
from hashlib import sha256
import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import Mock, patch

from eth_abi import decode, encode
from eth_utils import keccak

from dex.netswap import Deployment, NetSwap
from dex.netswap.client import ABI
from dex.netswap.config import ROUTER, FACTORY, METIS, M_USDT, M_USDC, PAIR, USDC_PAIR, NATIVE_SCALE
from dex.netswap.execution import bounded_steps
from dex.saucerswap.rpc import ReadOnlyRpc, RpcError, TransportError
from kucoin.client import KuCoin
from kucoin.transport import Unavailable
from metis_cli import edit
from metis_service import MissionWorker, config, serve
from paper_trading import PaperLedger, paper_summary
from test_final_integration import MarketRelay
from test_metis_service import Account
from test_netswap import WALLET


class DualRelay(MarketRelay):
    reserves = {M_USDT: 80_000 * 10**6, M_USDC: 60_000 * 10**6}
    native_reserve = 100_000 * NATIVE_SCALE

    def __init__(self):
        super().__init__()
        self.usdc_allowance = self.allowance
        self.failing = None
        self.fee = 3

    def call(self, request):
        target = request["to"]
        raw = bytes.fromhex(request["data"][2:])
        for method in ("getAmountsIn", "getAmountsOut", "getReserves", "getPair", "token0", "token1",
                       "feeRate", "allowance"):
            types, outputs = ABI[method]
            signature = keccak(text=f"{method}({','.join(types)})")[:4]
            if raw[:4] != signature:
                continue
            args = decode(types, raw[4:])
            if method in {"getAmountsIn", "getAmountsOut"}:
                size, route = args
                buy = method == "getAmountsIn"
                stable = route[0 if buy else 1]
                native, reserve = self.native_reserve, self.reserves[stable]
                if buy:
                    value = reserve * size * 1000 // ((native - size) * (1000 - self.fee)) + 1
                    result = ((value, size),)
                else:
                    value = size * (1000 - self.fee) * reserve // (native * 1000 + size * (1000 - self.fee))
                    result = ((size, value),)
            elif method == "getPair":
                result = (USDC_PAIR if M_USDC in args else PAIR,)
            elif method == "feeRate":
                result = (self.fee,)
            elif method == "allowance":
                result = (self.usdc_allowance if target == M_USDC else self.allowance,)
            else:
                token = M_USDC if target == USDC_PAIR else M_USDT
                tokens = sorted([METIS, token])
                if self.failing and token == M_USDC:
                    raise self.failing
                if method == "getReserves":
                    amounts = {METIS: self.native_reserve, token: self.reserves[token]}
                    result = (amounts[tokens[0]], amounts[tokens[1]], 1)
                else:
                    result = (tokens[int(method[-1])],)
            return "0x" + encode(outputs, result).hex()
        return super().call(request)


class DualPairTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.settings = self.root / "service.json"
        self.settings.write_text('{"mode":"Dry-Run","usdc":{}}')
        self.relay = DualRelay()
        self.now = 100
        self.clock = lambda: self.now
        self.dex = NetSwap(self.relay, None, config(self.settings)[0], clock=self.clock)
        self.market = KuCoin(rest=Account(self.clock), clock=self.clock, wall=self.clock)
        policy = self.root / "account-fees.json"
        policy.write_text(json.dumps(dict(symbol="METIS-USDT", fee_currency="quote", tax_free=True,
            ceiling_rounding=True, discount_disabled=True, expires_unix=2000000000,
            api_key_sha256=sha256(b"synthetic-key").hexdigest())))
        self.path = self.root / "paper.sqlite3"
        self.inventory = {"NetSwap": {"METIS": "500", "m.USDT": "5000", "m.USDC": "5000"},
                          "KuCoin": {"METIS": "100", "USDT": "5000"}}
        self.worker = MissionWorker(self.dex, WALLET, self.market, PaperLedger(self.path, self.inventory),
                                    Mock(), Mock(), policy)
        self.stop = Event()
        self.worker.refresh()

    def trades(self):
        daily = paper_summary(self.path)["daily_utc"]
        return next(iter(daily.values())) if daily else {"trades": 0, "workers": {}}

    def test_create2_metadata_amounts_intents_and_fee_rate(self):
        init_hash = bytes.fromhex("966d65068a6a30f10fd1fa814258637a34e059081d79daa94f3e2b6cec48e810")
        for symbol, token, pair in (("m.USDT", M_USDT, PAIR), ("m.USDC", M_USDC, USDC_PAIR)):
            tokens = b"".join(bytes.fromhex(t[2:]) for t in sorted([METIS, token]))
            derived = keccak(b"\xff" + bytes.fromhex(FACTORY[2:]) + keccak(tokens) + init_hash)[-20:]
            self.assertEqual("0x" + derived.hex(), pair)
            route = self.worker.routes[symbol]
            for rate in (3, 5):
                self.relay.fee = rate
                quote = route.observe_market()
                self.assertEqual((quote.amount, quote.stable_token, quote.fee_rate), (50*NATIVE_SCALE, token, rate))
                for side, method in (("buy", "swapTokensForExactMetis"), ("sell", "swapExactMetisForTokens")):
                    intent = route.prepare(side.upper(), quote, WALLET)
                    args = decode(ABI[method][0], intent.data[4:])
                    self.assertIn((token, METIS) if side == "buy" else (METIS, token), args)
                    self.assertGreater(self.worker.dex_leg(symbol, quote, side).observed_cost, 0)
        with self.assertRaises(RpcError):
            self.dex.prepare("BUY", quote, WALLET)
        with self.assertRaisesRegex(RpcError, "settlement evidence"):
            bounded_steps(route, "BUY", quote, WALLET, None, None, 0)

    def test_profit_priority_shared_balance_no_reset_and_shared_depth(self):
        self.inventory["KuCoin"]["METIS"] = "50"
        self.worker.ledger = PaperLedger(self.path, self.inventory, new_session=True, reset_on_shortfall=True)
        with patch.object(self.market, "snapshot", wraps=self.market.snapshot) as book, patch.object(
                self.worker, "_market_leg", wraps=self.worker._market_leg) as pricing:
            self.worker.assess(self.stop)
        book.assert_called_once_with("METIS-USDT")
        self.assertEqual(pricing.call_count, 2)
        self.assertEqual(self.trades()["trades"], 1)
        self.assertEqual(set(self.trades()["workers"]), {"METIS/m.USDC"})
        self.assertEqual(Decimal(paper_summary(self.path)["balances"]["KuCoin"]["METIS"]), 0)

    def test_two_fills_route_inventory_and_legacy_migration(self):
        quotes = self.worker.quotes()
        self.worker.assess(self.stop)
        self.assertEqual(self.trades()["trades"], 2)
        self.assertEqual(set(self.trades()["workers"]), {"METIS", "METIS/m.USDC"})
        balances = paper_summary(self.path)["balances"]
        for token in ("m.USDT", "m.USDC"):
            debit = Decimal(quotes[token].dex.buy) / 10**6
            self.assertEqual(Decimal(balances["NetSwap"][token]), 5000 - debit)
        self.assertNotEqual(balances["NetSwap"]["m.USDT"], balances["NetSwap"]["m.USDC"])
        self.assertEqual(Decimal(balances["KuCoin"]["METIS"]), 0)
        self.worker.assess(self.stop)
        self.assertEqual(paper_summary(self.path)["balances"], balances)
        old = self.root / "old.sqlite3"
        PaperLedger(old, {"NetSwap": {"m.USDT": "7", "METIS": "1"}, "KuCoin": {"USDT":"2"}})
        PaperLedger(old, self.inventory)
        self.assertEqual(paper_summary(old)["balances"]["NetSwap"],
                         {"m.USDT":"7", "METIS":"1", "m.USDC":"5000"})

    def test_local_failure_or_allowance_does_not_block_other_pair(self):
        self.relay.usdc_allowance = 0
        self.worker.refresh()
        self.worker.assess(self.stop)
        self.assertEqual(set(self.trades()["workers"]), {"METIS", "METIS/m.USDC"})
        self.relay.failing = RpcError("invalid pool metadata")
        self.worker.snapshots.clear()
        self.assertEqual(set(self.worker.quotes()), {"m.USDT"})

    def test_shared_disconnect_and_missing_policy_halt_every_route(self):
        self.relay.failing = TransportError("shared transport unavailable")
        with self.assertRaises(TransportError):
            self.worker.assess(self.stop)
        self.relay.failing = None
        self.worker.fee_policy.unlink()
        self.worker.assess(self.stop)
        self.assertEqual(self.trades()["trades"], 0)

    def test_safe_reload_four_directions_and_route_logs(self):
        with self.assertRaises(ValueError):
            edit(self.settings, "usdc.amount", "-25")
        edit(self.settings, "usdc.amount", "25")
        self.worker.configure(config(self.settings)[0])
        self.assertIsNone(self.worker.frame)
        self.worker.refresh()
        with patch.object(self.worker, "_market_leg", wraps=self.worker._market_leg) as prices, self.assertLogs(
                "dual-test", "INFO") as logs:
            self.worker.logger = logging.getLogger("dual-test")
            self.worker.assess(self.stop)
        self.assertEqual({call.args[3] for call in prices.call_args_list}, {25, 50})
        for stable in ("m.USDT", "m.USDC"):
            for side in ("buy", "sell"):
                self.assertTrue(any(f"METIS/{stable} {side}" in line and "pre_gas=" in line and
                                    "post_gas=" in line and "pool_fee_and_rounding=" in line for line in logs.output))
        edit(self.settings, "enabled", "false")
        self.worker.configure(config(self.settings)[0])
        self.assertEqual(set(self.worker.routes), {"m.USDC"})

    def test_after_first_fill_expiry_blocks_second_and_restart_keeps_history(self):
        refresh = self.worker.refresh
        def expire():
            self.now += 11
            refresh()
        with patch.object(self.worker, "refresh", side_effect=expire):
            self.worker.assess(self.stop)
        self.assertEqual(self.trades()["trades"], 1)
        PaperLedger(self.path, self.inventory, new_session=True)
        self.assertEqual(paper_summary(self.path)["balances"], self.inventory)
        self.assertEqual(self.trades()["trades"], 1)
        self.settings.with_name("journals.json").write_text("{}")
        with self.assertRaises(ValueError):
            serve(self.settings, self.root, self.stop)

    def test_strict_post_gas_threshold_and_expired_pairs(self):
        snaps = self.worker.quotes()
        candidates = self.worker.candidates(snaps, self.worker.frame, set(), {})
        thresholds = {stable: pnl for pnl, stable, *_ in candidates}
        self.assertEqual(set(thresholds), {"m.USDT", "m.USDC"})
        for stable, dex in self.worker.routes.items():
            dex.settings = replace(dex.settings, profit_threshold=thresholds[stable])
        self.assertFalse(self.worker.candidates(snaps, self.worker.frame, set(), {}))
        self.now += 11
        self.assertFalse(self.worker.candidates(snaps, self.worker.frame, set(), {}))
        self.assertEqual(self.trades()["trades"], 0)

    def test_decoded_contract_revert_is_local_and_timeout_is_shared(self):
        def error(message):
            return {"jsonrpc": "2.0", "id": 1, "error": {"code": -32000, "message": message}}
        with self.assertRaises(RpcError) as local:
            ReadOnlyRpc._result(error("execution reverted"), 1, "eth_call")
        self.assertNotIsInstance(local.exception, TransportError)
        with self.assertRaises(TransportError):
            ReadOnlyRpc._result(error("upstream timeout"), 1, "eth_call")

    def test_missing_secondary_pins_and_bad_metadata_fail_locally(self):
        usdc = self.worker.routes["m.USDC"]
        digest = "0x" + keccak(bytes.fromhex(self.relay.code[2:])).hex()
        usdc.deployment = Deployment(PAIR, digest, digest, digest, digest, digest)
        with self.assertRaisesRegex(RpcError, "evidence missing"):
            usdc.observe_market()
        usdc.deployment = replace(usdc.deployment, usdc_pair_hash=digest, usdc_token_hash=digest)
        quote = usdc.observe_market()
        self.assertEqual(quote.stable_token, M_USDC)
        original = usdc._calls
        def wrong_order(block, calls):
            values = list(original(block, calls))
            if any(method == "token0" for _, method, *_ in calls):
                values[4], values[5] = values[5], values[4]
            return tuple(values)
        with patch.object(usdc, "_calls", side_effect=wrong_order):
            self.assertEqual(set(self.worker.quotes()), {"m.USDT"})

    def test_multi_day_zero_real_balances_and_unavailable_private_reads(self):
        self.relay.native = self.relay.allowance = self.relay.usdc_allowance = 0
        edit(self.settings, "usdc.amount", "25")
        self.worker.configure(config(self.settings)[0])
        with patch.object(self.market, "balances", side_effect=Unavailable("private reads unavailable")), patch.object(
                self.dex, "observe_nonce", side_effect=AssertionError("paper path read live nonce")):
            for day in (0, 1, 2):
                self.now = 100 + 86400 * day
                self.worker.refresh()
                self.worker.assess(self.stop)
        self.assertIsNone(self.worker.observed)
        self.assertEqual(self.trades()["trades"], 3)
        self.assertEqual(paper_summary(self.path)["balances"]["KuCoin"]["METIS"], "0")
        self.assertEqual(set(self.trades()["workers"]), {"METIS", "METIS/m.USDC"})

    def test_receipt_gas_estimate_without_funds_and_rejection_of_stale_sample(self):
        dex = self.worker.routes["m.USDC"]
        quote = dex.observe_market()
        intent = dex.prepare("BUY", quote, WALLET)
        identity = "0x" + "11" * 32
        self.worker.gas.path.write_text(json.dumps({"m.USDC": {"buy": [identity]}}))
        observed = Mock(succeeded=True, target=ROUTER, block_hash=quote.block_hash,
                        network_fee=100000 * 10**9 + 25, separate_l1_fee=25)
        rpc = dex.rpc
        def historical(method, *args):
            if method == "eth_getTransactionByHash":
                return {"hash":identity, "blockHash":quote.block_hash, "blockNumber":quote.block,
                        "gasPrice":hex(10**9), "input":"0x" + intent.data.hex()}
            if method == "eth_getBlockByNumber":
                return dict(rpc(method, *args), timestamp=hex(999))
            return rpc(method, *args)
        with patch.object(dex, "estimate_network_fee", side_effect=RpcError("insufficient funds")), patch.object(
                dex, "finalized_transaction", return_value=observed), patch.object(dex, "rpc", historical), patch.object(
                dex, "wall_clock", return_value=1000):
            fee, source, expires = self.worker.gas.estimate(dex, quote, intent, WALLET)
            self.assertEqual(fee, 125000 * 10**9 + 987)
            self.assertIn(identity, source)
            self.assertLessEqual(expires, quote.expires)
            self.worker.gas.cache.clear()
            with patch.object(dex, "wall_clock", return_value=1000 + 8 * 86400), self.assertRaises(RpcError):
                self.worker.gas.estimate(dex, quote, intent, WALLET)

    def test_both_normal_routes_require_real_allowance_and_bound_fee(self):
        from dex.netswap.execution import Fee, NonceEvidence, intent_hash
        from dex_execution import NetSwapExecution
        from execution_model import FeeValue

        digest = "0x" + keccak(bytes.fromhex(self.relay.code[2:])).hex()
        for stable, dex in self.worker.routes.items():
            dex.deployment = Deployment(PAIR, digest, digest, digest, digest, digest, digest, digest)
            port = Mock()
            port.nonce_evidence.side_effect = lambda wallet, q: NonceEvidence(wallet, 1088, q.block_hash, 4, 4)
            port.estimate.side_effect = lambda i,w,n,q: Fee(21000, 10**9, 100, 200, intent_hash(i,w,n), q.block_hash)
            value = lambda r, *args: FeeValue(r.asset, Decimal(1), "fixture", self.now, self.now+10,
                                               "exact", True, Decimal(1))
            signer = Mock()
            adapter = NetSwapExecution(dex, WALLET, port, signer, lambda *_: True, value, stable_value=value)
            for side in ("buy", "sell"):
                plan = adapter.plan(side, Decimal(50))
                self.assertEqual(plan.net, 50)
                self.assertIn(adapter.stable, plan.affected)
            self.relay.allowance = self.relay.usdc_allowance = 0
            with self.assertRaisesRegex(RpcError, "allowance"):
                adapter.plan("buy", Decimal(50))
            self.relay.allowance = self.relay.usdc_allowance = 5000 * 10**6
            signer.assert_not_called()
            self.assertEqual(adapter.stable.asset, stable.upper())
