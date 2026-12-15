from decimal import Decimal
import json
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import websocket

from kucoin.client import FeePolicy, KuCoin
from kucoin.config import Settings, TOPIC
from kucoin.orders import Orders, prepare
from kucoin.transport import ClassicRest, Credentials, Unavailable, connect_ws, dial
from kucoin.worker import QuoteWorker


TEST = "TEST-USDT"
METIS = "METIS-USDT"
QUOTE = FeePolicy("quote")


class Rest:
    def __init__(self, now):
        self.now, self.calls = now, []
        self.rows = [
            {"currency": name, "type": "trade", "available": "100000", "holds": "1", "balance": "100001"}
            for name in ("TEST", "METIS", "USDT", "KCS")
        ]

    def request(self, route, symbol=None):
        self.calls.append((route, symbol))
        if route == "symbol":
            return {"symbol": symbol, "baseCurrency": symbol.split("-")[0], "quoteCurrency": "USDT",
                    "baseIncrement": "0.001", "quoteIncrement": "0.001", "priceIncrement": "0.001",
                    "baseMinSize": "0.001", "baseMaxSize": "100000", "minFunds": "0.1",
                    "enableTrading": True, "feeCurrency": "USDT"}
        if route == "depth":
            return self.depth()
        if route == "balances":
            return self.rows
        raise AssertionError(route)

    def depth(self):
        return {"time": int(self.now() * 1000), "sequence": "154",
                "asks": [["1.000", "4000"], ["1.010", "8000"]],
                "bids": [["0.990", "6000"], ["0.980", "6000"]]}


class OrderPort:
    def __init__(self):
        self.sent, self.lookup_calls = [], []
        self.behavior = "full"
        self.fee = "10"
        self.fee_currency = "USDT"
        self.id = "synthetic-order"

    def submit(self, order):
        self.sent.append(order)
        if self.behavior == "timeout":
            raise TimeoutError("synthetic transport")

    def lookup(self, symbol, client_oid, timeout):
        self.lookup_calls.append((symbol, client_oid, timeout))
        if self.behavior == "timeout":
            return None
        order = self.sent[-1]
        size = {"zero": "0", "partial": "5000"}.get(self.behavior, order["size"])
        funds = {"zero": "0", "partial": "5000"}.get(self.behavior, order["size"])
        fee = "0" if self.behavior == "zero" else self.fee
        return order | {"id": self.id, "active": False, "dealSize": size, "dealFunds": funds,
                        "fee": fee, "feeCurrency": self.fee_currency, "tax": "0"}

    def fills(self, symbol, order_id, timeout):
        row = self.lookup(symbol, "not used", timeout)
        if self.behavior == "zero":
            return [], True
        return [row | {"id": 13, "orderId": order_id, "price": "1.000",
                       "funds": row["dealFunds"], "size": row["dealSize"]}], True


@patch.dict("kucoin.config.SYMBOLS", {TEST: Decimal(10000)})
class KuCoinTest(unittest.TestCase):
    def setUp(self):
        self.now = 1800000000.0
        self.rest = Rest(lambda: self.now)
        self.client = KuCoin(rest=self.rest, clock=lambda: self.now, wall=lambda: self.now)
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "orders.db"
        self.port = OrderPort()

    def frame(self, name=TEST, **changes):
        data = self.rest.depth()
        data["timestamp"] = data.pop("time")
        data.pop("sequence")
        return {"type": "message", "subject": "level2", "topic": TOPIC + name, "data": data | changes}

    def order(self, **kwargs):
        return Orders(self.path, self.client, self.port, **kwargs)

    def attempt(self, executor, oid="synthetic001", qty="10000"):
        return executor.attempt(TEST, "buy", Decimal(qty), QUOTE, oid, profit_check=lambda *_: True)

    def test_full_depth_exact_sizes_and_opposing_interface(self):
        buy, sell = self.client.quotes(TEST, Decimal(10000), QUOTE, QUOTE)
        self.assertEqual((buy.gross, sell.gross), (Decimal(10060), Decimal(9860)))
        self.assertEqual((buy.fee, sell.fee), (Decimal("10.06"), Decimal("9.86")))
        self.assertEqual(buy.effective_price, Decimal("1.006"))
        self.assertEqual(buy.available, Decimal(12000))
        self.assertEqual(sell.net_total, Decimal("9850.14"))
        observed = self.client.opposing(METIS, 10**18, QUOTE, QUOTE)(50 * 10**18)
        self.assertEqual(observed.buy_total, Decimal(50))
        self.assertEqual(observed.buy_fee, Decimal(".05"))
        self.assertEqual(observed.base_units, 50 * 10**18)

    def test_insufficient_depth_and_invalid_increment(self):
        for size in ("12001", "10.0001"):
            with self.subTest(size=size), self.assertRaises(Unavailable):
                self.client.quotes(TEST, Decimal(size), QUOTE, QUOTE)

    def test_base_deduction_exact_or_rejected(self):
        policy = FeePolicy("base", Decimal("0.001"))
        buy, _ = self.client.quotes(TEST, Decimal(999), policy, QUOTE)
        self.assertEqual((buy.gross_size, buy.net_size, buy.fee, buy.net_total),
                         (Decimal(1000), Decimal(999), Decimal(1), Decimal(1000)))
        _, sell = self.client.quotes(TEST, Decimal(1001), QUOTE, policy)
        self.assertEqual((sell.gross_size, sell.fee, sell.net_total),
                         (Decimal(1000), Decimal(1), Decimal(990)))
        with self.assertRaisesRegex(Unavailable, "exact net"):
            self.client.quotes(TEST, Decimal("1.002"), QUOTE, policy)

    def test_kcs_valuation_and_unknown_currency(self):
        policy = FeePolicy("KCS", Decimal(".001"), Decimal(10), self.now + 1)
        buy, _ = self.client.quotes(TEST, Decimal(1000), policy, QUOTE)
        self.assertEqual((buy.fee, buy.fee_usdt), (Decimal(".1"), Decimal(1)))
        self.now += 1
        with self.assertRaisesRegex(Unavailable, "KCS valuation"):
            self.client.quotes(TEST, Decimal(1000), policy, QUOTE)
        with self.assertRaisesRegex(Unavailable, "unverified"):
            self.client.quotes(TEST, Decimal(1000), FeePolicy("unknown"), QUOTE)

    def test_atomic_staleness_and_independent_ws_symbols(self):
        self.client.ingest(self.frame(), 0)
        self.client.ingest(self.frame(METIS, asks=[["1.250", "100"]]), 0)
        self.assertEqual(self.client.snapshot(METIS).asks[0][0], Decimal("1.250"))
        for changes in ({"asks": [["0.1", "1"]]}, {"asks": [["1", "0"]]},
                        {"asks": [["1.1", "1"], ["1", "1"]]}, {"changes": {}},
                        {"symbol": METIS}, {"timestamp": int(self.now * 1000) - 10000}):
            with self.subTest(changes=changes), self.assertRaises(Unavailable):
                self.client.ingest(self.frame(**changes), 0)
        with self.assertRaisesRegex(Unavailable, "out-of-order"):
            self.client.ingest(self.frame(), 0)
        self.now += 5
        self.assertEqual(self.client.snapshot(TEST).source, "REST")

    def test_reconnect_keeps_watermark_and_rest_does_not_replace_new_ws(self):
        book = self.client.ingest(self.frame(), 0)
        epoch = self.client.disconnect()
        with self.assertRaisesRegex(Unavailable, "out-of-order"):
            self.client.snapshot(TEST)
        self.now += 1
        self.assertEqual(self.client.snapshot(TEST).source, "REST")
        self.now += 1
        with self.assertRaisesRegex(Unavailable, "generation"):
            self.client.ingest(self.frame(), 0)
        fresh = self.client.ingest(self.frame(), epoch)
        older = self.rest.depth() | {"time": book.exchange_ms}
        self.assertIs(self.client._accept(TEST, older, "REST", epoch), fresh)

    def test_stream_handshake_heartbeat_and_symbol_subscription(self):
        stop, sock = Mock(), Mock()
        stop.is_set.side_effect = [False] * 5 + [True]
        sent = []
        sock.send.side_effect = lambda raw: sent.append(json.loads(raw))
        frames = iter((
            lambda: {"id": "test", "type": "welcome"},
            lambda: {"id": sent[-1]["id"], "type": "ack"},
            lambda: {"id": sent[-1]["id"], "type": "pong"},
            lambda: self.frame(),
            lambda: self.frame(METIS),
        ))
        sock.recv.side_effect = lambda: json.dumps(next(frames)())
        self.client._stream(sock, "test", 18, 10, stop, None)
        self.assertEqual([frame["type"] for frame in sent], ["subscribe", "ping"])
        self.assertEqual(sent[0]["topic"], TOPIC + METIS + "," + TEST)
        self.assertEqual(self.client.snapshot(TEST).source, "WS")
        self.assertEqual(self.client.snapshot(METIS).source, "WS")

    def test_missed_heartbeat_closes_session_boundary(self):
        stop, sock = Mock(), Mock()
        stop.is_set.return_value = False
        sent = []
        sock.send.side_effect = lambda raw: sent.append(json.loads(raw))
        events = iter(("welcome", "ack", "silent"))

        def receive():
            event = next(events)
            if event == "silent":
                self.now += 11
                raise websocket.WebSocketTimeoutException
            return json.dumps({"id": "test" if event == "welcome" else sent[-1]["id"], "type": event})

        sock.recv.side_effect = receive
        with self.assertRaisesRegex(Unavailable, "heartbeat"):
            self.client._stream(sock, "test", 18, 10, stop, None)

    def test_balance_available_held_validation_and_refresh(self):
        self.assertEqual(self.client.balances()["TEST"].held, Decimal(1))
        self.rest.rows[0]["holds"] = "0"
        self.assertEqual(self.client.balances()["TEST"].held, Decimal(1))
        self.now += 300
        with self.assertRaisesRegex(Unavailable, "inconsistent"):
            self.client.balances()

    def test_fok_worst_price_limit_and_profit_recheck(self):
        buy = prepare(self.client, TEST, "buy", Decimal(10000), QUOTE, "test", profit_check=lambda *_: True)
        sell = prepare(self.client, TEST, "sell", Decimal(10000), QUOTE, "test", profit_check=lambda *_: True)
        self.assertEqual((buy.payload["price"], sell.payload["price"]), ("1.010", "0.980"))
        self.assertEqual(buy.payload["timeInForce"], "FOK")
        self.assertEqual(buy.maximum_quote, Decimal("10110.1"))
        with self.assertRaisesRegex(Unavailable, "profit"):
            prepare(self.client, TEST, "buy", Decimal(10000), QUOTE, "test", profit_check=lambda *_: False)

    def test_unknown_restart_no_duplicate_and_terminal_zero_fill(self):
        self.port.behavior = "timeout"
        executor = self.order(authorize=lambda: True)
        self.assertEqual(self.attempt(executor).status, "UNKNOWN")
        self.assertEqual(self.port.lookup_calls[0][2], 30)
        restarted = self.order(authorize=lambda: True)
        self.assertEqual(self.attempt(restarted, "different").status, "UNKNOWN")
        self.assertEqual(len(self.port.sent), 1)
        self.port.behavior = "zero"
        self.assertEqual(restarted.reconcile().status, "ZERO_FILL")
        with self.assertRaisesRegex(Unavailable, "duplicate"):
            self.attempt(restarted)
        self.assertEqual(len(self.port.sent), 1)

    def test_partial_and_actual_fee_mismatch_hold_lock(self):
        self.port.behavior, self.port.fee = "partial", "5"
        executor = self.order(authorize=lambda: True)
        self.assertEqual(self.attempt(executor).status, "ANOMALOUS")
        self.assertEqual(executor.pending()[2], "ANOMALOUS")
        self.port.behavior = "full"
        self.port.fee, self.port.fee_currency = "1", "KCS"
        self.assertEqual(executor.reconcile().status, "ANOMALOUS")
        self.port.fee, self.port.fee_currency = "10", "USDT"
        result = executor.reconcile()
        self.assertEqual(result.status, "FULL_FILL")
        self.assertEqual(result.fees, (("USDT", Decimal(10)),))
        self.assertEqual(len(self.port.sent), 1)

    def test_unavailable_balance_and_normal_gates(self):
        with self.assertRaisesRegex(Unavailable, "Normal"):
            self.attempt(self.order())
        self.assertFalse(self.rest.calls)
        self.rest.rows[2]["available"], self.rest.rows[2]["balance"] = "100", "101"
        with self.assertRaisesRegex(Unavailable, "available"):
            self.attempt(self.order(authorize=lambda: True))
        self.assertFalse(self.port.sent)

    def test_worker_simulation_reload_and_no_private_side_effects(self):
        worker = QuoteWorker(self.client, TEST, buy_policy=QUOTE, sell_policy=QUOTE)
        with self.assertRaises(ValueError):
            worker.control("RELOAD", {"amount": "500", "mode": "Normal"})
        self.assertEqual(worker.amount, Decimal(10000))
        with self.assertRaises(ValueError):
            worker.control("RELOAD", {"ipv4": True})
        self.assertEqual(worker.control("RELOAD", {"amount": "500", "interval": 12}), "APPLIED")
        self.assertEqual(worker.tick()[0].net_size, Decimal(500))
        self.assertNotIn(("balances", None), self.rest.calls)
        self.assertIsNone(QuoteWorker(self.client, TEST).tick())
        self.assertFalse(self.port.sent)

    def test_transport_auth_rate_limit_and_scope(self):
        creds = Credentials("test-key", "test-secret", "test-passphrase", "3")
        expected = creds.headers("/api/v1/accounts?type=trade", int(self.now * 1000))
        self.assertEqual(expected["KC-API-KEY-VERSION"], "3")
        self.assertTrue(all(value not in repr(creds) for value in ("test-key", "test-secret", "test-passphrase")))
        conn = Mock()
        response = conn.getresponse.return_value
        response.status = 200
        reset = {"gw-ratelimit-reset": "2500"}
        response.getheader.side_effect = reset.get
        transport = ClassicRest(Settings(), creds, connection=Mock(return_value=conn),
                                clock=lambda: self.now, wall=lambda: self.now, wait=lambda _: None)
        response.read.side_effect = [
            json.dumps({"code": "200000", "data": int(self.now * 1000)}).encode(),
            b'{"code":"200000","data":[]}',
            b'{"code":"429000"}',
        ]
        self.assertEqual(transport.request("balances"), [])
        self.assertEqual(conn.request.call_args.args, ("GET", "/api/v1/accounts?type=trade"))
        self.assertEqual(conn.request.call_args.kwargs["headers"]["KC-API-SIGN"], expected["KC-API-SIGN"])
        with self.assertRaises(Unavailable):
            transport.request("depth", TEST)
        with self.assertRaisesRegex(Unavailable, "cooling down"):
            transport.request("depth", METIS)
        with self.assertRaisesRegex(Unavailable, "unsupported"):
            transport.request("order")

    def test_retry_backoff_is_bounded_and_invalidates_ws(self):
        stop = Mock()
        stop.is_set.side_effect = [False] * 9 + [True]
        self.client.ingest(self.frame(), 0)
        self.client._session = Mock(side_effect=Unavailable("synthetic signed-header content"))
        logger = Mock()
        self.client.run(stop, logger)
        self.assertEqual([call.args[0] for call in stop.wait.call_args_list],
                         [1, 2, 4, 8, 16, 32, 60, 60, 60])
        self.assertNotIn(TEST, self.client._books)
        self.assertNotIn("signed-header", str(logger.warning.call_args_list))

    def test_html_429_and_clock_skew(self):
        conn = Mock()
        response = conn.getresponse.return_value
        response.status = 429
        response.read.return_value = b"<html>not JSON</html>"
        response.getheader.side_effect = {"Retry-After": "9"}.get
        transport = ClassicRest(Settings(), Credentials("test-key", "test-secret", "test-pass"),
                                connection=Mock(return_value=conn), clock=lambda: self.now,
                                wall=lambda: self.now, wait=lambda _: None)
        with self.assertRaises(Unavailable):
            transport.request("depth", TEST)
        with self.assertRaisesRegex(Unavailable, "cooling down"):
            transport.request("depth", METIS)
        self.now += 10
        response.status = 200
        response.read.return_value = b'{"code":"200000","data":1}'
        with self.assertRaisesRegex(Unavailable, "skew"):
            transport.request("balances")
        self.assertEqual(conn.request.call_args.args, ("GET", "/api/v1/timestamp"))

    def test_fok_rejects_book_change_during_profit_check(self):
        self.client.ingest(self.frame(), 0)

        def changed(*_):
            self.now += 1
            self.client.ingest(self.frame(), 0)
            return True

        with self.assertRaisesRegex(Unavailable, "changed"):
            prepare(self.client, TEST, "buy", Decimal(10000), QUOTE, "test", profit_check=changed)

    def test_websocket_connect_binds_tls_host_and_refuses_redirect(self):
        with patch("kucoin.transport.dial") as dialer, patch(
            "kucoin.transport.ssl.create_default_context"
        ) as context, patch("kucoin.transport.websocket.create_connection") as connect:
            channel = connect.return_value
            channel.getstatus.return_value = 302
            with self.assertRaisesRegex(Unavailable, "connection unavailable"):
                connect_ws("wss://ws-api-spot.kucoin.com/", "test-token", "abc", Settings(ipv4=True))
            dialer.assert_called_once_with("ws-api-spot.kucoin.com", 443, 5, True)
            context.return_value.wrap_socket.assert_called_once_with(
                dialer.return_value, server_hostname="ws-api-spot.kucoin.com")
            self.assertEqual(connect.call_args.kwargs["redirect_limit"], 0)

    def test_ipv4_is_transport_local(self):
        endpoint = ("192.0.2.1", 443)
        with patch("kucoin.transport.socket.getaddrinfo", return_value=[
            (socket.AF_INET, socket.SOCK_STREAM, 0, "", endpoint)
        ]) as resolve, patch("kucoin.transport.socket.socket") as make:
            result = dial("api.kucoin.com", 443, 5, True)
            resolve.assert_called_once_with("api.kucoin.com", 443, socket.AF_INET, socket.SOCK_STREAM)
            result.connect.assert_called_once_with(endpoint)
            make.assert_called_once_with(socket.AF_INET, socket.SOCK_STREAM, 0)
