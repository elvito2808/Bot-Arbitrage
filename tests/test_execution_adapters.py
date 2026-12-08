from dataclasses import replace
from decimal import Decimal as D
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from eth_abi import decode
from eth_account._utils.legacy_transactions import Transaction
from hiero_sdk_python.crypto.private_key import PrivateKey

from dex.netswap import Deployment, NetSwap
from dex.netswap.config import M_USDT, NATIVE_SCALE, ROUTER
from dex.netswap.execution import Fee as MetisFee, Journal, NonceEvidence, Receipt as MetisReceipt, intent_hash
from dex.saucerswap import SaucerSwap
from dex.saucerswap.evidence import ContractRecord, DeploymentEvidence, runtime_hash
from dex.saucerswap.execution import Status, TransactionJournal
from dex.saucerswap.native_execution import NativeExecutor
from dex.saucerswap.rpc import RpcError
from dex_execution import MetisRecord, NetSwapExecution, SaucerExecution
from execution_journal import ExecutionJournal
from execution_model import FeeValue, Policy
from settlement_fixture import Ledger
from hbar_simulation import IntegratedHbarWorker
from kucoin.client import FeePolicy, KuCoin, rounded
from kucoin.config import API_HOST, Settings
from kucoin.execution_adapter import AccountFees, KuCoinExecution
from kucoin.execution_transport import ClassicOrderPort
from kucoin.orders import Orders
from kucoin.transport import Credentials, Unavailable
from test_correction import NativeFixture
from test_kucoin import HBAR, OrderPort, Rest
from test_netswap import KEY, PAIR, SIZE, WALLET, Relay as MetisRelay
from test_saucerswap import ACCOUNT, Relay
from trade_execution import Activation, TradeCoordinator, owned_execution


def fixture_value(resource, quote):
    return FeeValue(resource.asset, D(".5"), "fixture-independent-mark", 9, 15, "bounded", True)


class SaucerAdapterTest(unittest.TestCase):
    def setUp(self):
        self.relay = Relay()
        self.dex = SaucerSwap(self.rpc, clock=lambda: 10, wall_clock=lambda: 1000)
        digest = runtime_hash("0x6001")
        self.deployment = DeploymentEvidence(295, *(
            ContractRecord(getattr(self.dex.deployment, name), getattr(self.dex, name), digest)
            for name in ("router", "factory", "pool")
        ))
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.journal = TransactionJournal(Path(tmp.name) / "journal")
        self.counter = 0

    def rpc(self, method, *args):
        if method == "eth_getCode":
            return "0x6001"
        return self.relay(method, *args)

    def make(self, ed25519=True, eligibility=lambda *_: True):
        raw = bytes(range(1, 33))
        key = (PrivateKey.from_bytes_ed25519 if ed25519 else PrivateKey.from_bytes_ecdsa)(raw)
        port = NativeFixture(self.dex, self.relay, key)

        def identity():
            self.counter += 1
            return f"0.0.1001@999.{self.counter}"

        native = NativeExecutor(self.dex, self.journal, port, account_id="0.0.1001", account_address=ACCOUNT,
                                node="0.0.3", deployment=self.deployment, key_export=Mock(return_value=raw.hex()),
                                authorize=lambda: False, new_id=identity)
        return SaucerExecution(native, eligibility, fixture_value), port

    def test_both_directions_match_key_and_capture_consensus_amounts(self):
        for side in ("buy", "sell"):
            with self.subTest(side=side):
                adapter, port = self.make(ed25519=side == "buy")
                port.hbar_units = 10000 * 10**8
                limit = self.dex.prepare(side.upper(), self.dex.quote(), ACCOUNT).usdc_limit
                port.usdc_units = limit
                plan = adapter.plan(side, D(10000))
                adapter.native._key_export.assert_not_called()
                action = plan.prepare()
                action.send()
                result = adapter.reconcile(action.identity, action.proof, 30)
                self.assertEqual(result.net, D(10000))
                self.assertEqual(result.cash, D(-limit if side == "buy" else limit) / 10**6)
                self.assertEqual(result.fees, (("HBAR", D(".00002")),))
                self.assertGreater(result.extra_cost, 0)
                port.wrong_hash = True
                self.assertIsNone(adapter.reconcile(action.identity, action.proof, 30))

    def test_association_approval_fee_and_hts_eligibility_gate(self):
        adapter, port = self.make()
        port.associated = False
        self.relay.set_contract(self.dex.usdc, "allowance", 0)
        operations = []
        for _ in range(2):
            plan = adapter.plan("buy", D(10000))
            operations.append(plan.operation)
            action = plan.prepare()
            action.send()
            result = adapter.reconcile(action.identity, action.proof, 30)
            self.assertEqual(result.net, 0)
            self.assertGreater(result.extra_cost, 0)
        self.assertEqual(operations, ["associate_usdc", "approve_usdc"])
        adapter.eligibility = lambda *_: False
        with self.assertRaisesRegex(RpcError, "KYC"):
            adapter.plan("buy", D(10000))

    def test_coordinator_executes_real_adapter_pipeline_with_synthetic_venues(self):
        adapter, native_port = self.make()
        native_port.hbar_units = 10000 * 10**8
        native_port.usdc_units = 4990 * 10**6
        rest = Rest(lambda: 10)
        market_client = KuCoin(rest=rest, clock=lambda: 10, wall=lambda: 10)
        market_port = Mock()
        market_port.submit = Mock()

        def details(*_):
            payload = market_port.submit.call_args.args[0]
            size, price = D(payload["size"]), D(payload["price"])
            funds = size * price
            fee = rounded(funds * D(".001"), D(".001"))
            return payload | {"id": "fixture-trade", "active": False, "dealSize": str(size),
                              "dealFunds": str(funds), "fee": str(fee), "feeCurrency": "USDT", "tax": "0"}

        market_port.lookup.side_effect = details
        market_port.fills.side_effect = lambda symbol, order_id, timeout: (
            [details(symbol, "", timeout) | {
                "id": 17, "orderId": order_id, "funds": details(symbol, "", timeout)["dealFunds"],
            }], True
        )
        fees = lambda symbol, side: AccountFees("1234", symbol, side, FeePolicy("quote"), D(".001"),
                                                9, 15, True, True, True, True)
        market = KuCoinExecution(market_client, market_port, "1234", HBAR, fees)
        with TemporaryDirectory() as directory:
            paths = {name: Path(directory) / name for name in ExecutionJournal.LEGACY}
            TransactionJournal(paths["saucerswap"])
            Journal(paths["netswap"])
            Orders(paths["kucoin"], market_client, market_port)
            journal = ExecutionJournal(paths)

            def auth():
                return Activation(True, True, True, True, True, True)

            with owned_execution(journal, auth, lambda: True, clock=lambda: 10) as session:
                def opening(keys):
                    values = adapter.available() | market.available()
                    return {key: values[key] for key in keys}

                ledger = Ledger(lambda: 10, opening)
                for venue in (adapter, market):
                    original = venue.reconcile

                    def observed(identity, proof, timeout, original=original, name=venue.name):
                        actual = original(identity, proof, timeout)
                        if actual is not None:
                            ledger.apply(name, identity, actual)
                        return actual

                    venue.reconcile = observed
                trader = TradeCoordinator(session, "HBAR", adapter, market, settlement=ledger)
                policy = Policy(D(10000), D(".15"), D(".15"), 3)
                self.assertEqual(trader.cycle(policy), "PENDING")
                market_port.submit.assert_not_called()
                self.assertEqual(trader.cycle(policy), "PENDING")
                self.assertEqual(trader.cycle(policy), "COMPLETE")
                market_port.submit.assert_called_once()
                self.assertEqual(len(native_port.sent), 1)

    def test_runtime_worker_freezes_reload_and_rejects_ordinary_normal(self):
        market = Mock()
        worker = IntegratedHbarWorker(self.dex, ACCOUNT, market)
        with self.assertRaises(ValueError):
            worker.control("RELOAD", {"mode": "Normal"})
        coordinator = Mock(worker="HBAR", pending=False)
        coordinator.session.authorized.return_value = True
        worker.bind_execution(coordinator)
        worker.control("RELOAD", {"mode": "Normal"})
        coordinator.pending = True
        self.assertEqual(worker.control("RELOAD", {"max_loss": D(".01"), "enabled": False}), "DEFERRED")
        worker.tick()
        used = coordinator.cycle.call_args.args[0]
        self.assertIsInstance(used, Policy)
        self.assertEqual(used.max_loss, D(".15"))
        coordinator.pending = False
        worker.tick()
        self.assertEqual(worker.dex.settings.max_loss, D(".01"))
        self.assertFalse(worker.dex.settings.enabled)


class NetSwapAdapterTest(unittest.TestCase):
    def setUp(self):
        self.relay = MetisRelay()
        digest = runtime_hash(self.relay.code)
        self.dex = NetSwap(self.relay, Deployment(PAIR, digest, digest, digest, digest, digest),
                           clock=lambda: 10, wall_clock=lambda: 1000)
        self.port = Mock()
        self.port.nonce_evidence.side_effect = lambda wallet, quote: NonceEvidence(
            wallet, 1088, quote.block_hash, 4, 4)
        self.port.estimate.side_effect = lambda intent, wallet, nonce, quote: MetisFee(
            100_000, 10**9, 10**14, 2 * 10**14, intent_hash(intent, wallet, nonce), quote.block_hash)
        self.key = Mock(return_value=KEY)
        self.adapter = NetSwapExecution(self.dex, WALLET, self.port, self.key, lambda *_: True, fixture_value)

    def test_exact_metis_swap_and_actual_l1_l2_deltas(self):
        for side in ("buy", "sell"):
            with self.subTest(side=side):
                plan = self.adapter.plan(side, D(50))
                action = plan.prepare()
                action.send()
                packet = Transaction.from_bytes(self.port.submit.call_args.args[0])
                self.assertEqual((packet.nonce, packet.to.hex()), (4, ROUTER[2:]))
                record = MetisRecord(MetisReceipt(action.identity, 4, WALLET, ROUTER, Status.SUCCESS, True, 2 * 10**14),
                                     SIZE, self.relay.buy if side == "buy" else self.relay.sell, 10**14, 10**14, True)
                self.port.receipt.return_value = record
                result = self.adapter.reconcile(action.identity, action.proof, 30)
                self.assertEqual(result.net, D(50))
                self.assertEqual(result.fees, (("METIS", D(".0002")),))
                self.assertEqual(result.cash, D(-self.relay.buy if side == "buy" else self.relay.sell) / 10**6)
                for bad in (replace(record, actual_l1_fee=3 * 10**14), replace(record, complete_deltas=False),
                            replace(record, receipt=replace(record.receipt, canonical=False)),
                            replace(record, native_principal=SIZE + 1)):
                    self.port.receipt.return_value = bad
                    self.assertIsNone(self.adapter.reconcile(action.identity, action.proof, 30))

    def test_unknown_fee_conversion_and_nonce_ambiguity_precede_signing(self):
        self.adapter.valuation = None
        with self.assertRaisesRegex(RpcError, "valuation unavailable"):
            self.adapter.plan("sell", D(50))
        self.adapter.valuation = fixture_value
        self.port.nonce_evidence.side_effect = lambda wallet, quote: NonceEvidence(
            wallet, 1088, quote.block_hash, 4, 5)
        with self.assertRaisesRegex(RpcError, "ambiguous"):
            self.adapter.plan("sell", D(50))
        self.key.assert_not_called()

    def test_approval_separate_and_incomplete_fee_precedes_signing(self):
        self.relay.allowance = 0
        plan = self.adapter.plan("buy", D(50))
        self.assertEqual(plan.operation, "approve")
        action = plan.prepare()
        action.send()
        packet = Transaction.from_bytes(self.port.submit.call_args.args[0])
        self.assertEqual(packet.to.hex(), M_USDT[2:])
        router, amount = decode(("address", "uint256"), packet.data[4:])
        self.assertEqual(router, ROUTER)
        self.assertEqual(amount, self.relay.buy * 10001 // 10000)
        original = self.port.estimate.side_effect
        self.port.estimate.side_effect = lambda *args: replace(original(*args), l1_maximum=None)
        self.key.reset_mock()
        with self.assertRaisesRegex(RpcError, "L1 fees"):
            self.adapter.plan("buy", D(50))
        self.key.assert_not_called()


class KuCoinAdapterTest(unittest.TestCase):
    def setUp(self):
        self.now = 1000
        self.rest = Rest(lambda: self.now)
        self.client = KuCoin(rest=self.rest, clock=lambda: self.now, wall=lambda: self.now)
        self.port = OrderPort()
        self.fee = FeePolicy("quote")
        self.adapter = KuCoinExecution(self.client, self.port, "1234", HBAR, self.evidence)

    def evidence(self, symbol, side):
        return AccountFees("1234", symbol, side, self.fee, D(".001"), self.now - 1, self.now + 5,
                           True, True, True, True)

    def test_known_terminal_partial_from_authoritative_fills(self):
        plan = self.adapter.plan("buy", D(10000))
        self.assertFalse(self.port.sent)
        action = plan.prepare()
        action.send()
        self.assertEqual(self.port.sent[0]["timeInForce"], "FOK")
        self.port.behavior, self.port.fee = "partial", "5"
        actual = self.adapter.reconcile(action.identity, action.proof, 30)
        self.assertEqual((actual.status, actual.net, actual.cash), ("partial", D(5000), D(-5005)))
        self.port.fee_currency = "KCS"
        self.assertIsNone(self.adapter.reconcile(action.identity, action.proof, 30))

    def test_base_fee_is_embedded_in_actual_net_once(self):
        self.fee = FeePolicy("base", D(".001"))
        plan = self.adapter.plan("buy", D(999))
        action = plan.prepare()
        action.send()
        self.port.fee_currency, self.port.fee = "HBAR", "1"
        result = self.adapter.reconcile(action.identity, action.proof, 30)
        self.assertEqual((result.net, result.cash, result.extra_cost), (D(999), D(-1000), D(0)))
        self.assertEqual(result.fees, (("HBAR", D(1)),))

    def test_kcs_requires_independent_valuation_and_records_separate_fee_debit(self):
        self.fee = FeePolicy("KCS", D(".001"), D(10), self.now + 5)
        with self.assertRaisesRegex(Unavailable, "KCS fee valuation unavailable"):
            self.adapter.plan("buy", D(1000))
        self.adapter.fees = lambda *args: replace(self.evidence(*args), kcs_valuation=FeeValue(
            "KCS", D(10), "fixture-kcs", self.now - 1, self.now + 5, "exact", True, D(10)))
        action = self.adapter.plan("buy", D(1000)).prepare()
        action.send()
        self.port.fee_currency, self.port.fee = "KCS", ".1"
        result = self.adapter.reconcile(action.identity, action.proof, 30)
        self.assertEqual(result.fees, (("KCS", D(".1")),))
        self.assertEqual(result.cash, D(-1000))
        self.assertEqual(result.realized, D(-1001))
        self.assertIn((self.adapter.kcs, D("-.1")), result.deltas)

    def test_unknown_tax_discount_policy_and_pagination_never_settle(self):
        self.adapter.fees = lambda *args: replace(self.evidence(*args), tax_free=False)
        with self.assertRaises(Unavailable):
            self.adapter.plan("buy", D(10000))
        self.adapter.fees = self.evidence
        action = self.adapter.plan("buy", D(10000)).prepare()
        action.send()
        with patch.object(self.port, "fills", return_value=([], False)):
            self.assertIsNone(self.adapter.reconcile(action.identity, action.proof, 30))


class OrderTransportTest(unittest.TestCase):
    def test_host_bound_post_exact_auth_and_revocation(self):
        connection = Mock()
        conn = connection.return_value
        response = conn.getresponse.return_value
        response.status = 200
        response.read.side_effect = [
            b'{"code":"200000","data":1000000}', b'{"code":"200000","data":{"orderId":"a"}}',
            b'{"code":"200000","data":1000000}',
        ]
        credentials = Credentials("fixture-key", "fixture-secret", "fixture-pass")
        authorize = Mock(return_value=True)
        port = ClassicOrderPort(Settings(), credentials, authorize, clock=lambda: 1000,
                                wall=lambda: 1000, connection=connection, wait=lambda *_: None)
        order = {"clientOid": "abcdef", "symbol": HBAR, "side": "buy", "type": "limit",
                 "timeInForce": "FOK", "price": "1", "size": "10000"}
        self.assertEqual(port.submit(order), {"orderId": "a"})
        self.assertEqual(connection.call_args.args, (API_HOST,))
        method, path = conn.request.call_args.args
        body = conn.request.call_args.kwargs["body"]
        self.assertEqual(json.loads(body), order)
        self.assertEqual((method, path), ("POST", "/api/v1/hf/orders"))
        self.assertEqual(conn.request.call_args.kwargs["headers"]["KC-API-SIGN"],
                         credentials.headers(path, 1000000, method=method, body=body)["KC-API-SIGN"])
        authorize.return_value = False
        with self.assertRaises(Unavailable):
            port.submit(order)
        self.assertEqual([c.args[0] for c in conn.request.call_args_list], ["GET", "POST", "GET"])

    def test_complete_fill_paging_and_duplicate_cursor_failure(self):
        port = ClassicOrderPort(Settings(), Credentials("a", "b", "c"), lambda: False, clock=lambda: 0)
        a = {"id": 7, "orderId": "order", "symbol": HBAR}
        b = dict(a, id=6)
        with patch.object(port, "_request", side_effect=[
            {"items": [a], "lastId": 7}, {"items": [b], "lastId": 6}, {"items": [], "lastId": 0},
        ]) as call:
            self.assertEqual(port.fills(HBAR, "order", 30), ([a, b], True))
        self.assertTrue(call.call_args_list[1].args[1].endswith("lastId=7"))
        with patch.object(port, "_request", side_effect=[
            {"items": [a], "lastId": 7}, {"items": [b], "lastId": 7},
        ]):
            self.assertEqual(port.fills(HBAR, "order", 30), ([], False))
