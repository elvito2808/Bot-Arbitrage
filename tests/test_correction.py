from dataclasses import replace
from decimal import Decimal
from hashlib import sha384
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import unittest
from unittest.mock import Mock

from hiero_sdk_python.crypto.private_key import PrivateKey
from hiero_sdk_python.hapi.services import transaction_contents_pb2, transaction_pb2

from dex.saucerswap import SaucerSwap
from dex.saucerswap.evidence import ContractRecord, DeploymentEvidence, runtime_hash
from dex.saucerswap.execution import Fee, Receipt, Status, TransactionJournal
from dex.saucerswap.native_execution import AccountObservation, ConsensusRecord, NativeExecutor, NativeFeeEvidence
from dex.saucerswap.opportunity import MarketQuote, compare
from dex.saucerswap.rpc import RpcError
from test_saucerswap import ACCOUNT, Relay
from workers import HbarWorker, reload_values


class NativeFixture:
    def __init__(self, dex, relay, key):
        self.dex, self.relay, self.key = dex, relay, key
        self.associated = True
        self.schedules = {dex.deployment.usdc: ((), (), ()), dex.deployment.whbar: ((), (), ())}
        self.sent = []
        self.result = Status.SUCCESS
        self.fee = Fee(50_000, 10**8)
        self.complete_fees = True
        self.wrong_hash = False
        self.wrong_fee_body = False
        self.cancel = False
        self.timeout = 0
        self.hbar_units = None
        self.usdc_units = None

    def observe(self, account_id, block):
        return AccountObservation(account_id, ACCOUNT, self.key.public_key(), "0x" + "aa" * 32,
                                  self.associated, self.schedules)

    def gas_limit(self, swap, quote):
        return 100_000

    def estimate(self, body_bytes, public_key):
        assert public_key == self.key.public_key()
        fingerprint = "invalid" if self.wrong_fee_body else sha384(body_bytes).hexdigest()
        return NativeFeeEvidence(fingerprint, self.fee, self.complete_fees)

    def submit(self, transaction):
        signed = transaction_contents_pb2.SignedTransaction.FromString(transaction.signedTransactionBytes)
        body = transaction_pb2.TransactionBody.FromString(signed.bodyBytes)
        operation = body.WhichOneof("data")
        signature = signed.sigMap.sigPair[0]
        field = "ed25519" if self.key.is_ed25519() else "ECDSA_secp256k1"
        assert signature.WhichOneof("signature") == field
        self.key.public_key().verify(getattr(signature, field), signed.bodyBytes)
        assert signature.pubKeyPrefix == self.key.public_key().to_bytes_raw()
        assert body.transactionFee == 10**8 and body.nodeAccountID.accountNum == 3
        assert body.transactionID.accountID.accountNum == 1001
        self.sent.append((operation, sha384(transaction.signedTransactionBytes).hexdigest(), body))
        if self.result == Status.SUCCESS:
            if operation == "tokenAssociate":
                self.associated = True
            if operation == "cryptoApproveAllowance":
                allowance = body.cryptoApproveAllowance.tokenAllowances[0]
                self.relay.set_contract(self.dex.usdc, "allowance", allowance.amount)
        if self.cancel:
            raise TimeoutError("synthetic transport deadline after submission")

    def record(self, transaction_id, timeout):
        self.timeout = timeout
        name, fingerprint, _ = self.sent[-1]
        if self.result is None:
            raise TimeoutError
        operation = {"tokenAssociate": "associate_usdc", "cryptoApproveAllowance": "approve_usdc",
                     "contractCall": "swap"}[name]
        receipt = Receipt(transaction_id, self.result, 2000, self.hbar_units, self.usdc_units)
        return ConsensusRecord(receipt, "incorrect" if self.wrong_hash else fingerprint, operation, 1001)


class CorrectionTest(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.relay = Relay()
        self.now = 10
        self.allowed = True
        self.count = 0

        def rpc(method, *args):
            if method == "eth_getCode":
                return "0x6001"
            if method == "eth_call" and args[1] == "latest":
                args = (args[0], "0x9")
            return self.relay(method, *args)

        self.dex = SaucerSwap(rpc, clock=lambda: self.now, wall_clock=lambda: 1000)
        digest = runtime_hash("0x6001")
        self.deploy = DeploymentEvidence(
            295, ContractRecord(self.dex.deployment.router, self.dex.router, digest),
            ContractRecord(self.dex.deployment.factory, self.dex.factory, digest),
            ContractRecord(self.dex.deployment.pool, self.dex.pool, digest),
        )
        self.journal = TransactionJournal(Path(self.directory.name) / "journal.db")

    def executor(self, key_type="ed25519", **changes):
        secret = bytes(range(1, 33))
        key = (PrivateKey.from_bytes_ed25519 if key_type == "ed25519" else
               PrivateKey.from_bytes_ecdsa)(secret)
        self.provider = NativeFixture(self.dex, self.relay, key)
        self.secret = Mock(return_value=secret.hex())

        def new_id():
            self.count += 1
            return f"0.0.1001@999.{self.count}"

        options = dict(account_id="0.0.1001", account_address=ACCOUNT, node="0.0.3",
                       deployment=self.deploy, key_export=self.secret,
                       authorize=lambda: self.allowed, new_id=new_id)
        return NativeExecutor(self.dex, self.journal, self.provider, **(options | changes))

    def market(self, size):
        return MarketQuote(size, Decimal("4600"), Decimal("5100"),
                           Decimal("1"), Decimal("1"), self.now + 5)

    def test_pending_blocks_other_executor_before_key_access(self):
        first = self.executor()
        self.provider.result = None
        first.execute("BUY", self.market)
        second = self.executor()
        second.port = first.port
        self.assertEqual(second.execute("SELL", self.market).status, Status.UNKNOWN)
        self.secret.assert_not_called()
        self.assertEqual(len(first.port.sent), 1)

    def test_revoked_authorization_after_key_loading_stops_before_send(self):
        native = self.executor()

        def revoke():
            self.allowed = False
            return bytes(range(1, 33)).hex()

        native._key_export = revoke
        with self.assertRaisesRegex(RpcError, "not authorized"):
            native.execute("BUY", self.market)
        self.assertIsNone(native.pending())
        self.assertFalse(self.provider.sent)

    def test_signed_buy_with_usdc_prerequisites(self):
        native = self.executor()
        self.provider.associated = False
        self.relay.set_contract(self.dex.usdc, "allowance", 0)
        receipt = native.execute("BUY", self.market)
        self.assertEqual(receipt.status, Status.SUCCESS)
        self.assertEqual([x[0] for x in self.provider.sent],
                         ["tokenAssociate", "cryptoApproveAllowance", "contractCall"])
        body = self.provider.sent[-1][2]
        self.assertEqual(body.contractCall.amount, 0)
        self.assertEqual(body.transactionValidDuration.seconds, 30)
        self.assertEqual(self.provider.timeout, 30)
        self.assertIsNone(native.pending())

    def test_ecdsa_sell_and_definitive_failure_allows_explicit_retry(self):
        native = self.executor("ecdsa")
        self.provider.result = Status.FAILED
        self.assertEqual(native.execute("SELL", self.market).status, Status.FAILED)
        self.provider.result = Status.SUCCESS
        self.assertEqual(native.execute("SELL", self.market).status, Status.SUCCESS)
        self.assertEqual(len(self.provider.sent), 2)
        self.assertEqual(self.provider.sent[0][2].contractCall.amount, 10_000 * 10**8)

    def test_unknown_survives_timeout_and_restart(self):
        native = self.executor()
        self.provider.cancel = True
        self.provider.result = None
        first = native.execute("BUY", self.market)
        self.assertEqual(first.status, Status.UNKNOWN)
        port = self.provider
        restarted = self.executor()
        restarted.port = port
        port.result = Status.SUCCESS
        port.wrong_hash = True
        self.assertEqual(restarted.execute("SELL", self.market).status, Status.UNKNOWN)
        port.wrong_hash = False
        self.assertEqual(restarted.execute("SELL", self.market).transaction_id, first.transaction_id)
        self.assertEqual(len(port.sent), 1)
        self.assertIsNone(restarted.pending())

    def test_conflicting_execution_amount_keeps_pending(self):
        native = self.executor()
        self.provider.hbar_units = 1
        self.assertEqual(native.execute("BUY", self.market).status, Status.UNKNOWN)
        self.provider.hbar_units = 10_000 * 10**8
        self.provider.usdc_units = 5000 * 10**6
        self.assertEqual(native.reconcile().status, Status.UNKNOWN)
        self.provider.usdc_units = 4990 * 10**6
        self.assertEqual(native.reconcile().status, Status.SUCCESS)
        self.assertEqual(len(self.provider.sent), 1)

    def test_interrupt_after_durable_begin_preserves_guard(self):
        native = self.executor()
        submit = self.provider.submit

        def interrupted(transaction):
            submit(transaction)
            raise KeyboardInterrupt

        self.provider.submit = interrupted
        with self.assertRaises(KeyboardInterrupt):
            native.execute("BUY", self.market)
        self.assertIsNotNone(native.pending())
        self.assertEqual(native.execute("SELL", self.market).status, Status.SUCCESS)
        self.assertEqual(len(self.provider.sent), 1)

    def test_legacy_journal_migration_preserves_unresolved_guard(self):
        path = Path(self.directory.name) / "legacy.db"
        with sqlite3.connect(path) as old:
            old.execute("CREATE TABLE transactions (id TEXT PRIMARY KEY, worker TEXT NOT NULL, status TEXT NOT NULL)")
            old.execute("INSERT INTO transactions VALUES ('old', 'HBAR', 'UNKNOWN')")
        journal = TransactionJournal(path)
        native = self.executor()
        native.journal = journal
        self.assertEqual(native.execute("BUY", self.market).status, Status.UNKNOWN)
        self.assertEqual(journal.pending("HBAR"), "old")
        self.secret.assert_not_called()

    def test_normal_and_deployment_gates_precede_key_loading(self):
        native = self.executor(deployment=None)
        self.allowed = False
        with self.assertRaisesRegex(RpcError, "not authorized"):
            native.execute("BUY", self.market)
        self.allowed = True
        with self.assertRaisesRegex(RpcError, "independent deployed"):
            native.execute("BUY", self.market)
        self.secret.assert_not_called()

    def test_deployment_mismatch_blocks_before_signing(self):
        native = self.executor(deployment=replace(self.deploy, pool=replace(self.deploy.pool, code_hash="0xbad")))
        with self.assertRaisesRegex(RpcError, "runtime differs"):
            native.execute("BUY", self.market)
        self.secret.assert_not_called()
        self.assertFalse(self.provider.sent)

    def test_manifest_validation(self):
        document = {"chain_id": 295, **{name: vars(getattr(self.deploy, name))
                                       for name in ("router", "factory", "pool")}}
        self.assertEqual(DeploymentEvidence.from_document(document), self.deploy)
        with self.assertRaisesRegex(ValueError, "invalid verified"):
            DeploymentEvidence.from_document(document | {"pool": {"code_hash": "0x00"}})
        for malformed in ("0x", "0xag", "0x00 01", None):
            with self.subTest(malformed=malformed), self.assertRaises(RpcError):
                runtime_hash(malformed)

    def test_custom_fees_and_incomplete_body_fee_fail_closed(self):
        native = self.executor()
        self.provider.schedules[self.dex.deployment.usdc] = ((1,), (), ())
        with self.assertRaisesRegex(RpcError, "fee schedules"):
            native.execute("BUY", self.market)
        self.provider.schedules[self.dex.deployment.usdc] = ((), (), ())
        for field in ("complete_fees", "wrong_fee_body"):
            value = getattr(self.provider, field)
            setattr(self.provider, field, not value)
            with self.assertRaisesRegex(RpcError, "complete native fee"):
                native.execute("BUY", self.market)
            setattr(self.provider, field, value)
        self.secret.assert_not_called()

    def test_wrong_key_never_admits_secret_in_error(self):
        def bad_export():
            raise ValueError("synthetic-secret-example")

        native = self.executor(key_export=bad_export)
        with self.assertRaisesRegex(RpcError, "^native key loading, matching or signing failed$"):
            native.execute("BUY", self.market)
        self.assertFalse(self.provider.sent)

    def test_stale_market_rejected_and_cost_included(self):
        native = self.executor()
        with self.assertRaisesRegex(RpcError, "fresh full-volume"):
            native.execute("BUY", lambda size: replace(self.market(size), expires=self.now))
        quote = self.dex.quote()
        swap = self.dex.prepare("BUY", quote, ACCOUNT)
        compare_result = compare(quote, swap, self.market(quote.hbar_units), 10**8, self.now)
        self.assertEqual(compare_result.network_cost, Decimal("0.5"))
        self.assertEqual(compare_result.profit, Decimal("108.001"))
        self.secret.assert_not_called()

    def test_simulation_worker_calculates_both_sides_without_loading_key(self):
        native = self.executor()
        worker = HbarWorker(self.dex, ACCOUNT, native=native, market_quote=self.market, clock=lambda: self.now)
        self.assertEqual({value.side for value in worker.tick().opportunities}, {"BUY", "SELL"})
        self.secret.assert_not_called()
        self.assertFalse(self.provider.sent)

    def test_worker_reload_validation_and_pacing(self):
        worker = HbarWorker(self.dex, ACCOUNT, clock=lambda: self.now)
        with self.assertRaisesRegex(RpcError, "Normal unavailable"):
            worker.control("RELOAD", {"mode": "Normal"})
        with self.assertRaises(ValueError):
            worker.control("RELOAD", {"rpc": "new endpoint"})
        with self.assertRaises(ValueError):
            worker.control("RELOAD", {"interval": 0, "enabled": False})
        self.assertTrue(self.dex.settings.enabled)
        self.assertEqual(worker.control("RELOAD", reload_values({"interval": 12, "amount": "10000"})), "APPLIED")
        stop = Mock()
        stop.is_set.side_effect = [False, False, True]
        worker.run(stop)
        self.assertEqual([call.args for call in stop.wait.call_args_list], [(12,), (12,)])
        self.assertEqual(self.relay.methods.count("eth_getBalance"), 1)
        self.now += self.dex.settings.balance_interval
        worker.tick()
        self.assertEqual(self.relay.methods.count("eth_getBalance"), 2)

    def test_reloads_wait_for_reconciliation(self):
        native = self.executor()
        self.provider.result = None
        native.execute("BUY", self.market)
        worker = HbarWorker(self.dex, ACCOUNT, native=native, clock=lambda: self.now)
        self.assertEqual(worker.control("RELOAD", {"enabled": False}), "DEFERRED")
        self.assertEqual(worker.tick().receipt.status, Status.UNKNOWN)
        self.assertTrue(self.dex.settings.enabled)
        self.provider.result = Status.SUCCESS
        self.assertEqual(worker.tick().receipt.status, Status.SUCCESS)
        self.assertIsNone(worker.tick().quote)
        self.assertFalse(self.dex.settings.enabled)


if __name__ == "__main__":
    unittest.main()
