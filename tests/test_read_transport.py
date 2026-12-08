from io import BytesIO
import json
import socket
from threading import Event, Thread
import unittest
from unittest.mock import Mock
from urllib.error import URLError

from dex.saucerswap import SaucerSwap
from dex.saucerswap.config import long_zero
from dex.saucerswap.rpc import ReadOnlyRpc, RpcError
from main_bot import run_workers
from workers import HbarWorker
from network_read import ReadRequests, read_budget


class ReadTransportTest(unittest.TestCase):
    def setUp(self):
        self.rpc = ReadOnlyRpc("https://example.invalid/private-token")
        self.rpc._opener = Mock()

    @staticmethod
    def reply(identity, result):
        return {"jsonrpc": "2.0", "id": identity, "result": result}

    def test_batch_correlates_reordered_results_and_rejects_duplicate_ids(self):
        self.rpc._opener.open.side_effect = [
            BytesIO(json.dumps([self.reply(2, "second"), self.reply(1, "first")]).encode()),
            BytesIO(json.dumps([self.reply(2, "duplicate"), self.reply(2, "second")]).encode()),
        ]
        reads = [("eth_chainId",), ("eth_blockNumber",)]
        self.assertEqual(self.rpc.read_many(reads), ("first", "second"))
        with self.assertRaisesRegex(RpcError, "duplicate response ID"):
            self.rpc.read_many(reads)
        with self.assertRaisesRegex(RpcError, "read-only"):
            self.rpc.read_many([("eth_chainId",), ("eth_sendRawTransaction", "0x")])
        self.assertEqual(self.rpc._opener.open.call_count, 2)

    def test_batch_rejection_falls_back_once_and_only_for_reads(self):
        messages = []

        def exchange(request, **kwargs):
            data = json.loads(request.data)
            messages.append(data)
            result = ({"jsonrpc": "2.0", "id": None, "error": {"code": -32600}}
                      if isinstance(data, list) else self.reply(data["id"], data["method"]))
            return BytesIO(json.dumps(result).encode())

        self.rpc._opener.open.side_effect = exchange
        reads = [("eth_chainId",), ("eth_blockNumber",)]
        for _ in range(2):
            self.assertEqual(self.rpc.read_many(reads), ("eth_chainId", "eth_blockNumber"))
        self.assertEqual(sum(isinstance(item, list) for item in messages), 1)

    def test_transport_error_classifies_dns_and_hides_sensitive_details(self):
        self.rpc._opener.open.side_effect = URLError(socket.gaierror("provider-private-token"))
        with self.assertRaisesRegex(RpcError, "^eth_chainId: DNS resolution failed$"):
            self.rpc("eth_chainId")
        with read_budget(0), self.assertRaisesRegex(RpcError, "budget exhausted"):
            self.rpc("eth_chainId")
        self.rpc._opener.open.assert_called_once()

    def test_stop_detaches_stalled_read_and_discards_late_connection(self):
        requests = ReadRequests()
        stop, entered, release, discarded = Event(), Event(), Event(), Event()
        errors = []

        def pending(_):
            entered.set()
            release.wait(2)
            return "late connection"

        def read():
            with read_budget(10, stop):
                try:
                    requests.call(pending, 5, discard=lambda _: discarded.set())
                except InterruptedError as error:
                    errors.append(error)

        thread = Thread(target=read)
        thread.start()
        try:
            self.assertTrue(entered.wait(1))
            stop.set()
            thread.join(1)
            self.assertFalse(thread.is_alive())
            self.assertEqual(len(errors), 1)
            with self.assertRaisesRegex(TimeoutError, "still in progress"):
                requests.call(lambda _: None, 1)
        finally:
            release.set()
            thread.join(2)
        self.assertTrue(discarded.wait(1))


    def test_worker_runner_stops_while_initial_chain_read_is_stalled(self):
        stop, entered, release = Event(), Event(), Event()
        outcome = []

        def open_stalled(*args, **kwargs):
            entered.set()
            release.wait(2)
            return BytesIO(json.dumps(self.reply(1, "0x127")).encode())

        self.rpc._opener.open.side_effect = open_stalled
        worker = HbarWorker(SaucerSwap(self.rpc), long_zero("0.0.7"))
        runner = Thread(target=lambda: outcome.append(run_workers((worker,), stop, shutdown_timeout=0.5)))
        runner.start()
        try:
            self.assertTrue(entered.wait(1))
            stop.set()
            runner.join(1)
            self.assertEqual(outcome, [True])
            self.rpc._opener.open.assert_called_once()
        finally:
            release.set()
            stop.set()
            runner.join(2)
