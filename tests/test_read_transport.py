from io import BytesIO
import json
import socket
from threading import Event, Thread
import unittest
from unittest.mock import Mock, patch
import requests
from web3 import Web3

from dex.netswap import NetSwap

from dex.saucerswap import SaucerSwap
from dex.saucerswap.config import long_zero
from dex.saucerswap.rpc import ReadOnlyRpc, RpcError
from main_bot import run_workers
from workers import HbarWorker
from network_read import ReadRequests, dial, read_budget


class ReadTransportTest(unittest.TestCase):
    def setUp(self):
        self.rpc = ReadOnlyRpc("https://example.invalid/private-token")
        adapter = self.rpc._session.get_adapter("https://example.invalid")
        adapter.send = self.send = Mock()

    @staticmethod
    def response(payload, status=200):
        response = requests.Response()
        response.status_code = status
        response.raw = BytesIO(json.dumps(payload).encode())
        return response

    @staticmethod
    def reply(identity, result):
        return {"jsonrpc": "2.0", "id": identity, "result": result}

    def test_batch_correlates_reordered_results_and_rejects_duplicate_ids(self):
        def exchange(request, **kwargs):
            first, second = json.loads(request.body)
            if self.send.call_count == 1:
                return self.response([self.reply(second["id"], "second"), self.reply(first["id"], "first")])
            return self.response([self.reply(second["id"], "duplicate"), self.reply(second["id"], "second")])

        self.send.side_effect = exchange
        reads = [("eth_chainId",), ("eth_blockNumber",)]
        self.assertEqual(self.rpc.read_many(reads), ("first", "second"))
        with self.assertRaisesRegex(RpcError, "duplicate response ID"):
            self.rpc.read_many(reads)
        with self.assertRaisesRegex(RpcError, "read-only"):
            self.rpc.read_many([("eth_chainId",), ("eth_sendRawTransaction", "0x")])
        self.assertEqual(self.send.call_count, 2)

    def test_batch_rejection_falls_back_once_and_only_for_reads(self):
        messages = []

        def exchange(request, **kwargs):
            data = json.loads(request.body)
            messages.append(data)
            result = ({"jsonrpc": "2.0", "id": None, "error": {"code": -32600}}
                      if isinstance(data, list) else self.reply(data["id"], data["method"]))
            return self.response(result)

        self.send.side_effect = exchange
        reads = [("eth_chainId",), ("eth_blockNumber",)]
        for _ in range(2):
            self.assertEqual(self.rpc.read_many(reads), ("eth_chainId", "eth_blockNumber"))
        self.assertEqual(sum(isinstance(item, list) for item in messages), 1)

    def test_transport_error_classifies_dns_and_hides_sensitive_details(self):
        self.send.side_effect = requests.ConnectionError(socket.gaierror("provider-private-token"))
        with self.assertRaisesRegex(RpcError, "^eth_chainId: DNS resolution failed$"):
            self.rpc("eth_chainId")
        with read_budget(0), self.assertRaisesRegex(RpcError, "budget exhausted"):
            self.rpc("eth_blockNumber")
        self.send.assert_called_once()

    def test_both_chain_clients_use_web3_transport(self):
        self.assertIsInstance(self.rpc._provider, Web3.HTTPProvider)
        for client, chain in ((SaucerSwap(self.rpc), 295), (NetSwap(self.rpc, None), 1088)):
            def exchange(request, **kwargs):
                body = json.loads(request.body)
                self.assertEqual(body["method"], "eth_chainId")
                self.assertIsNone(kwargs["timeout"])
                return self.response(self.reply(body["id"], hex(chain)))

            self.send.side_effect = exchange
            with read_budget(0):
                client.connect()
        self.assertEqual(self.send.call_count, 2)

    def test_http_redirect_stops_without_second_request(self):
        response = self.response({}, status=302)
        response.headers["Location"] = "https://other.invalid/private"
        self.send.return_value = response
        with self.assertRaisesRegex(RpcError, "^eth_chainId: HTTP 302$"):
            self.rpc("eth_chainId")
        self.send.assert_called_once()

    def test_trace_records_http_phases_without_endpoint_or_content(self):
        logger = Mock()
        rpc = ReadOnlyRpc("https://example.invalid/private-token", trace_logger=logger)

        def exchange(request, **kwargs):
            identity = json.loads(request.body)["id"]
            return self.response(self.reply(identity, "private-response"))

        rpc._session.get_adapter("https://example.invalid").send = Mock(side_effect=exchange)
        self.assertEqual(rpc("eth_chainId"), "private-response")
        messages = str(logger.info.call_args_list)
        for stage in ("http_request_and_headers", "http_body", "json_decode", "total_seconds"):
            self.assertIn(stage, messages)
        for secret in ("example.invalid", "private-token", "private-response"):
            self.assertNotIn(secret, messages)

    def test_instrumented_dial_distinguishes_dns_from_tcp(self):
        trace = Mock()
        addr = ("192.0.2.1", 443)
        with patch("network_read.socket.getaddrinfo", return_value=[
            (socket.AF_INET, socket.SOCK_STREAM, 0, "", addr),
        ]) as resolve, patch("network_read.socket.socket") as make:
            self.assertIs(dial("example.invalid", 443, None, ipv4=False, trace=trace), make.return_value)
            resolve.assert_called_once_with("example.invalid", 443, socket.AF_UNSPEC, socket.SOCK_STREAM)
            make.return_value.connect.assert_called_once_with(addr)
        self.assertEqual([call.args[0] for call in trace.stage.call_args_list], ["dns", "tcp"])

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

        def open_stalled(request, **kwargs):
            entered.set()
            release.wait(2)
            return self.response(self.reply(json.loads(request.body)["id"], "0x127"))

        self.send.side_effect = open_stalled
        worker = HbarWorker(SaucerSwap(self.rpc), long_zero("0.0.7"))
        runner = Thread(target=lambda: outcome.append(run_workers((worker,), stop, shutdown_timeout=0.5)))
        runner.start()
        try:
            self.assertTrue(entered.wait(1))
            stop.set()
            runner.join(1)
            self.assertEqual(outcome, [True])
            self.send.assert_called_once()
        finally:
            release.set()
            stop.set()
            runner.join(2)
