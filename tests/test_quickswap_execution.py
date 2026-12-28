"""QS01: synthetic local signer, injected Polygon read/write ports only."""
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Thread
import unittest
from unittest.mock import Mock, patch

from eth_account import Account
from eth_account.typed_transactions import TypedTransaction
from hexbytes import HexBytes
from web3 import Web3

from dex.quickswap.client import QuickSwap
from dex.quickswap.config import CHAIN_ID, PAIR, ROUTER
from dex.quickswap.execution import Execution, Journal, PolygonWriter, Settings, balances
from dex.quickswap.receipt import Settlement, TRANSFER, finalized
from rpc import RpcError
from test_quickswap import Polygon, BUY, SELL

FIXTURE_KEY = sha256(b"QS01 public deterministic synthetic test only").digest()
WALLET = Account.from_key(FIXTURE_KEY).address.lower()


class Clock:
    def __init__(self):
        self.now = 100

    def __call__(self):
        return self.now

    def wait(self, seconds):
        self.now += seconds


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "polygon.db"
        self.journal = Journal(self.path, initialize=True)
        self.rpc = Polygon()
        self.clock = Clock()
        self.dex = QuickSwap(self.rpc, clock=self.clock)
        self.settings = Settings(fee_cap=20_000_000, reserve=10**12, receipt_timeout=2)
        self.key = Mock(return_value=FIXTURE_KEY)
        self.authorize = Mock(return_value=True)
        self.admit = Mock(return_value=True)
        self.writer = Mock()
        self.writer.submit.side_effect = self._send
        self.execution = self.build()
        self.finalized = Mock(return_value=None)
        patcher = patch("dex.quickswap.execution.finalized", self.finalized)
        patcher.start()
        self.addCleanup(patcher.stop)

    def build(self, **kw):
        return Execution(self.dex, WALLET, self.settings, Journal(self.path), writer=self.writer,
                         load_key=self.key, authorize=self.authorize, admit=self.admit,
                         clock=self.clock, timer=self.clock, wait=self.clock.wait, **kw)

    def _send(self, packet, *, before_send):
        self.assertTrue(before_send())
        pending = self.journal.pending(WALLET)
        self.assertIsNotNone(pending)
        self.assertEqual(pending.state, "UNKNOWN")
        self.assertEqual(pending.tx_hash, Web3.to_hex(Web3.keccak(packet)))
        self.assertEqual(Account.recover_transaction(packet).lower(), WALLET)
        decoded = TypedTransaction.from_bytes(HexBytes(packet)).as_dict()
        expected = dict(pending.transaction)
        self.assertEqual(Web3.to_hex(decoded["to"]).lower(), expected.pop("to").lower())
        self.assertEqual(Web3.to_hex(decoded["data"]), expected.pop("data"))
        for key, value in expected.items():
            self.assertEqual(decoded[key], value)
        return pending.tx_hash

    def test_exact_plan_balances_and_read_only(self):
        seen = balances(self.dex, WALLET)
        self.assertEqual((seen.native, seen.base, seen.stable), (10**18, 10**26, 10**26))
        self.assertEqual((seen.base_allowance, seen.stable_allowance), (10**26, 10**26))
        for side in ("BUY", "SELL"):
            plan = self.execution.plan(side)
            self.assertEqual(plan.quote.amount, PAIR.amount)
            self.assertEqual(plan.maximum_fee, 19_800_000)
            self.assertEqual(plan.transaction["chainId"], CHAIN_ID)
            self.assertEqual(plan.transaction["to"].lower(), ROUTER)
            self.assertEqual(plan.transaction["data"][:10], "0x8803dbee" if side == "BUY" else "0x38ed1739")
            with self.assertRaises(TypeError):
                plan.transaction["nonce"] = 2
        self.key.assert_not_called()
        self.writer.submit.assert_not_called()

    def test_fee_cap_reserve_allowance_and_nonce(self):
        for setting in (replace(self.settings, fee_cap=19_799_999), replace(self.settings, reserve=10**18)):
            self.settings = setting
            with self.assertRaises(RpcError):
                self.build().plan("BUY")
        self.settings = Settings(fee_cap=20_000_000, reserve=10**12, receipt_timeout=2)
        for side, need in (("BUY", BUY * 10001 // 10000), ("SELL", PAIR.amount)):
            for field in ("balanceOf", "allowance"):
                with patch.dict(self.rpc.calls, {field: need - 1}), self.assertRaises(RpcError):
                    self.execution.attempt(side, side)
        with patch.dict(self.rpc.reads, pending="0x2"), self.assertRaises(RpcError):
            self.execution.attempt("t", "BUY")
        self.writer.submit.assert_not_called()
        self.key.assert_not_called()

    def test_disarmed_or_unadmitted_never_signs(self):
        self.authorize.return_value = False
        with self.assertRaises(RpcError):
            self.execution.attempt("t", "BUY")
        self.authorize.return_value = True
        self.admit.return_value = False
        with self.assertRaises(RpcError):
            self.execution.attempt("t", "BUY")
        self.key.assert_not_called()
        self.writer.submit.assert_not_called()
        self.assertIsNone(self.journal.pending(WALLET))

    def test_wrong_key_never_claims_or_sends(self):
        self.key.return_value = sha256(b"other synthetic test only").digest()
        with self.assertRaisesRegex(RpcError, "signing failed"):
            self.execution.attempt("t", "BUY")
        self.assertIsNone(self.journal.pending(WALLET))
        self.writer.submit.assert_not_called()

    def test_timeout_unknown_across_restart_no_duplicates(self):
        result = self.execution.attempt("t", "BUY")
        self.assertEqual((result.state, result.number), ("UNKNOWN", 1))
        self.assertEqual(self.clock.now, 102)
        restarted = self.build()
        with self.assertRaises(RpcError):
            restarted.attempt("another", "SELL")
        self.assertEqual(restarted.attempt("t", "BUY").state, "UNKNOWN")
        self.writer.submit.assert_called_once()
        self.key.assert_called_once()
        self.finalized.return_value = Settlement(True, PAIR.amount, BUY, 12_000_000)
        self.authorize.return_value = False
        self.assertEqual(restarted.reconcile().state, "SUCCESS")
        self.assertIsNone(self.journal.pending(WALLET))
        self.assertIsNotNone(restarted.last_balances)
        self.authorize.return_value = True
        with self.assertRaises(RpcError):
            restarted.attempt("t", "BUY")
        self.writer.submit.assert_called_once()

    def test_send_timeout_cannot_repeat(self):
        self.writer.submit.side_effect = TimeoutError("fixture")
        result = self.execution.attempt("t", "BUY")
        self.assertEqual(result.state, "UNKNOWN")
        self.assertEqual(self.execution.attempt("t", "BUY").state, "UNKNOWN")
        self.writer.submit.assert_called_once()

    def test_hash_mismatch_is_unknown(self):
        self.writer.submit.side_effect = None
        self.writer.submit.return_value = "0x" + "00"*32
        self.assertEqual(self.execution.attempt("t", "SELL").state, "UNKNOWN")
        self.assertEqual(self.execution.attempt("t", "SELL").state, "UNKNOWN")
        self.writer.submit.assert_called_once()

    def test_retry_delay_fresh_quote_prior_fee_and_maximum_two(self):
        self.finalized.return_value = Settlement(False, 0, 0, 10_000_000)
        first = self.execution.attempt("retry", "SELL")
        self.assertEqual((first.number, first.state, first.fee), (1, "FAILED", 10_000_000))
        with self.assertRaises(RpcError):
            self.execution.attempt("retry", "SELL")
        self.clock.wait(5)
        self.rpc.head["timestamp"] = hex(int(self.clock()))
        self.rpc.reads["eth_getTransactionCount"] = self.rpc.reads["pending"] = "0x2"
        second = self.execution.attempt("retry", "SELL")
        self.assertEqual((second.number, second.state, second.transaction["nonce"]), (2, "FAILED", 2))
        self.assertEqual(self.admit.call_args.args[1].prior_fee, first.fee)
        self.clock.wait(5)
        with self.assertRaises(RpcError):
            self.execution.attempt("retry", "SELL")
        self.assertEqual(self.writer.submit.call_count, 2)

    def test_retry_uses_advanced_nonce_and_same_side(self):
        self.finalized.return_value = Settlement(False, 0, 0, 10_000_000)
        self.execution.attempt("retry", "BUY")
        self.clock.wait(5)
        self.rpc.head["timestamp"] = hex(int(self.clock()))
        with self.assertRaises(RpcError):
            self.execution.attempt("retry", "SELL")
        with self.assertRaises(RpcError):
            self.execution.attempt("retry", "BUY")
        self.writer.submit.assert_called_once()

    def test_gate_revoked_after_claim_blocks_send(self):
        self.authorize.side_effect = [True, True, True, False]
        self.assertEqual(self.execution.attempt("t", "BUY").state, "UNKNOWN")
        self.writer.submit.assert_not_called()

    def test_nonce_changes_before_signing(self):
        def changed(*args):
            self.rpc.reads["pending"] = "0x2"
            return True
        self.admit.side_effect = changed
        with self.assertRaises(RpcError):
            self.execution.attempt("t", "BUY")
        self.key.assert_not_called()
        self.writer.submit.assert_not_called()

    def test_writer_chain_authorization_and_exact_hash(self):
        provider = Mock()
        auth = Mock(return_value=True)
        port = PolygonWriter(provider, auth, WALLET)
        raw = bytes(Account.sign_transaction(dict(self.execution.plan("BUY").transaction),
                                             FIXTURE_KEY).raw_transaction)
        provider.make_request.side_effect = [{"result": "0x89"}, {"result": Web3.to_hex(Web3.keccak(raw))}]
        self.assertEqual(port.submit(raw, before_send=lambda: True), Web3.to_hex(Web3.keccak(raw)))
        self.assertEqual([x.args[0] for x in provider.make_request.call_args_list],
                         ["eth_chainId", "eth_sendRawTransaction"])
        provider.reset_mock()
        provider.make_request.side_effect = None
        provider.make_request.return_value = {"result": "0x1"}
        with self.assertRaises(RpcError):
            port.submit(raw, before_send=lambda: True)
        provider.make_request.assert_called_once_with("eth_chainId", [])

    def test_private_journal_permissions(self):
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.path.chmod(0o644)
        with self.assertRaises(RpcError):
            self.journal.pending(WALLET)

    def test_journal_never_silently_recreated(self):
        self.path.unlink()
        with self.assertRaisesRegex(RpcError, "missing"):
            Journal(self.path)
        self.assertFalse(self.path.exists())
        self.path.touch(mode=0o600)
        with self.assertRaisesRegex(RpcError, "version"):
            Journal(self.path)
        with self.assertRaises(FileExistsError):
            Journal(self.path, initialize=True)

    def test_two_writers_only_one_durable_claim(self):
        plan = self.execution.plan("BUY")
        barrier = Barrier(2)
        results = []
        def claim(i):
            journal = Journal(self.path)
            barrier.wait(timeout=2)
            try:
                journal.claim(WALLET, str(i), plan, "0x" + ("%02x" % i) * 32,
                              self.clock(), self.settings)
            except RpcError:
                results.append(False)
            else:
                results.append(True)
        threads = [Thread(target=claim, args=(i,)) for i in (1, 2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(5)
            self.assertFalse(t.is_alive())
        self.assertCountEqual(results, [True, False])
        self.assertEqual(self.journal.pending(WALLET).state, "UNKNOWN")

    def test_invalid_settlement_does_not_clear_pending(self):
        self.finalized.return_value = Settlement(True, PAIR.amount, BUY, 999999999)
        result = self.execution.attempt("t", "BUY")
        self.assertEqual(result.state, "UNKNOWN")
        self.assertIsNotNone(self.journal.pending(WALLET))

    def test_signed_write_port_to_real_finality_decoder(self):
        # Exercise the actual finality reader using one synthetic canonical
        # type-2 receipt tied to the exact locally signed packet.
        real_rpc = self.dex.rpc
        observed = {}
        def send(raw, *, before_send):
            tx_hash = self._send(raw, before_send=before_send)
            tx = dict(self.journal.pending(WALLET).transaction)
            block = "0x21"
            common = {"from": WALLET, "to": ROUTER, "blockNumber": block,
                      "blockHash": "0x" + "cd"*32, "transactionIndex": "0x0"}
            transaction = common | {"hash": tx_hash, "input": tx["data"], "accessList": []}
            transaction.update({k: hex(v) for k, v in tx.items() if isinstance(v, int)})
            logs = []
            for token, sender, recipient, amount in (
                    (PAIR.quote, WALLET, PAIR.pool, BUY), (PAIR.base, PAIR.pool, WALLET, PAIR.amount)):
                logs.append(common | {"address": token, "transactionHash": tx_hash, "removed": False,
                            "logIndex": hex(len(logs)), "data": f"0x{amount:064x}",
                            "topics": [TRANSFER, "0x"+sender[2:].zfill(64), "0x"+recipient[2:].zfill(64)]})
            observed.update(transaction=transaction, receipt=common | {"transactionHash": tx_hash, "status": "0x1",
                            "logs": logs, "gasUsed": hex(80000), "effectiveGasPrice": hex(120)},
                            block={"number": block, "hash": common["blockHash"], "transactions": [tx_hash],
                                   "baseFeePerGas": hex(100)})
            return tx_hash
        def rpc(method, *args):
            if observed:
                if method == "eth_getTransactionReceipt":
                    return observed["receipt"]
                if method == "eth_getTransactionByHash":
                    return observed["transaction"]
                if method == "eth_getBlockByNumber" and args[0] in ("finalized", "0x21"):
                    return observed["block"]
            return real_rpc(method, *args)
        self.dex.rpc = rpc
        self.writer.submit.side_effect = send
        self.finalized.side_effect = finalized
        result = self.execution.attempt("exact-receipt", "BUY")
        self.assertEqual((result.state, result.base, result.stable, result.fee),
                         ("SUCCESS", PAIR.amount, BUY, 9600000))
        self.assertIsNone(self.journal.pending(WALLET))

    def test_writer_refuses_wrong_signer_and_expired_callback(self):
        provider = Mock()
        auth = Mock(return_value=True)
        port = PolygonWriter(provider, auth, WALLET)
        plan = dict(self.execution.plan("BUY").transaction)
        wrong = bytes(Account.sign_transaction(plan, sha256(b"wrong test key").digest()).raw_transaction)
        with self.assertRaises(RpcError):
            port.submit(wrong, before_send=lambda: True)
        provider.make_request.assert_not_called()
        raw = bytes(Account.sign_transaction(plan, FIXTURE_KEY).raw_transaction)
        provider.make_request.return_value = {"result": "0x89"}
        with self.assertRaises(RpcError):
            port.submit(raw, before_send=lambda: False)
        provider.make_request.assert_called_once_with("eth_chainId", [])

    def test_older_claim_reconciliation_does_not_return_newer_trade(self):
        old = self.execution.attempt("older", "BUY")
        terminal = Settlement(True, PAIR.amount, BUY, 12_000_000)
        self.journal.settle(old, terminal, self.clock())
        # A concurrent reconciler can idempotently persist the same evidence.
        self.journal.settle(old, terminal, self.clock())
        self.rpc.reads["eth_getTransactionCount"] = self.rpc.reads["pending"] = "0x2"
        recent = self.execution.attempt("newer", "BUY")
        self.assertEqual(recent.state, "UNKNOWN")
        self.assertEqual(self.execution._reconcile(old.tx_hash).state, "SUCCESS")
        self.assertEqual(self.journal.pending(WALLET).trade_id, "newer")

    def test_source_block_age_bounds_quote_validity(self):
        self.rpc.head["timestamp"] = hex(94)
        q = self.dex.quote()
        self.assertEqual(q.expires, 104)
        self.clock.now = 104
        with self.assertRaises(RpcError):
            self.dex._check(q)

    def test_one_attempt_limit_and_configured_gas_multiplier(self):
        self.settings = replace(self.settings, max_attempts=1, gas_multiplier=3,
                                fee_cap=30_000_000)
        execution = self.build()
        plan = execution.plan("BUY")
        self.assertEqual((plan.transaction["maxFeePerGas"], plan.maximum_fee), (320, 28_800_000))
        self.finalized.return_value = Settlement(False, 0, 0, 10000000)
        execution.attempt("one", "BUY")
        self.clock.wait(5)
        self.rpc.head["timestamp"] = hex(int(self.clock()))
        self.rpc.reads["eth_getTransactionCount"] = self.rpc.reads["pending"] = "0x2"
        with self.assertRaises(RpcError):
            execution.attempt("one", "BUY")
        self.writer.submit.assert_called_once()
