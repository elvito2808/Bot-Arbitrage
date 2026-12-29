"""QS02: two public symbols, exact volumes, nonblocking local cache."""
from dataclasses import FrozenInstanceError, replace
from decimal import Decimal
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest
from unittest.mock import Mock, patch

from kucoin.client import FeePolicy, KuCoin
from kucoin.config import Settings, SYMBOLS
from kucoin.price_manager import Cache, Manager, Request
from kucoin.transport import ClassicRest, Unavailable

D = Decimal
QUOTE = FeePolicy("quote")
METIS = "METIS-USDT"
ORBS = "ORBS-USDT"


class Clock:
    def __init__(self):
        self.now = 1800000000

    def __call__(self):
        return self.now


class Rest:
    def __init__(self, clock):
        self.clock = clock
        self.calls = []
        self.failure = set()
        self.stamp = {}
        self.overrides = {}
        self.metadata_overrides = {}

    def request(self, route, symbol):
        self.calls.append((route, symbol))
        if (route, symbol) in self.failure:
            raise Unavailable("fixture failure")
        if route == "symbol":
            return {"symbol": symbol, "baseCurrency": symbol.split("-")[0], "quoteCurrency": "USDT",
                    "baseIncrement": "0.001", "quoteIncrement": "0.001", "priceIncrement": "0.001",
                    "baseMinSize": "0.001", "baseMaxSize": "100000", "minFunds": "0.1",
                    "enableTrading": True} | self.metadata_overrides.get(symbol, {})
        if route == "depth":
            stamp = self.stamp.get(symbol, int(self.clock()*1000))
            asks = [["1.000", "4000"], ["1.010", "8000"]] if symbol == ORBS else [
                    ["30.000", "40"], ["31.000", "80"]]
            bids = [["0.990", "6000"], ["0.980", "6000"]] if symbol == ORBS else [
                    ["29.000", "60"], ["28.000", "60"]]
            return {"time": stamp, "sequence": "154", "asks": asks, "bids": bids} | self.overrides.get(symbol, {})
        raise AssertionError("unexpected private call: " + route)


class PriceTests(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "prices.json"
        self.clock = Clock()
        self.rest = Rest(self.clock)
        self.cache = Cache(self.path, wall=self.clock, clock=self.clock)
        self.client = KuCoin(Settings(freshness=15), rest=self.rest, clock=self.clock, wall=self.clock)
        self.orbs = Request(ORBS, D(10000), "qs-v1", QUOTE, QUOTE)
        self.metis = Request(METIS, D(50), "metis-a", QUOTE, QUOTE)
        self.metis_other = Request(METIS, D(30), "metis-b", QUOTE, QUOTE)
        self.manager = Manager(self.cache, [self.orbs, self.metis, self.metis_other], client=self.client)

    def test_both_symbols_default_period_and_distinct_sizes(self):
        self.assertEqual((self.manager.interval, self.manager.validity), (15, 15))
        self.assertNotIn(ORBS, SYMBOLS)  # legacy order/default subscription guard
        self.assertTrue(self.manager.refresh())
        self.assertEqual(self.rest.calls.count(("depth", METIS)), 1)
        self.assertEqual(self.rest.calls.count(("depth", ORBS)), 1)
        self.assertEqual(len(self.rest.calls), 4)
        o = self.cache.read(self.orbs)
        m = self.cache.read(self.metis)
        other = self.cache.read(self.metis_other)
        self.assertIsNotNone(o)
        self.assertEqual((o.symbol, o.amount, o.source), (ORBS, D(10000), "REST"))
        self.assertEqual((o.buy.gross, o.sell.gross), (D(10060), D(9860)))
        self.assertEqual((o.buy.fee, o.sell.fee), (D("10.06"), D("9.86")))
        self.assertEqual((o.buy.net_total, o.sell.net_total), (D("10070.06"), D("9850.14")))
        self.assertEqual((o.buy.price, o.sell.price), (D("1.007006"), D("0.985014")))
        self.assertEqual((m.buy.gross, m.sell.gross, other.buy.gross), (D(1510), D(1450), D(900)))
        self.assertEqual(o.expires, self.clock.now + 15)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(FrozenInstanceError):
            o.buy.gross = 1

    def test_producer_observes_each_symbol_without_extra_requests(self):
        observer=Mock()
        self.manager.observer=observer
        self.rest.failure.add(("depth",ORBS))
        self.assertTrue(self.manager.refresh())
        reads={call.args[0]:call.args[1] for call in observer.market_read.call_args_list}
        self.assertEqual(reads,{ORBS:False,METIS:True})
        frames={call.args[0]:call.args[1] for call in observer.market_frames.call_args_list}
        self.assertEqual(frames[ORBS],())
        self.assertEqual({f.amount for f in frames[METIS]},{D(30),D(50)})
        self.assertEqual(len(self.rest.calls),4)
        self.assertIsNone(self.cache.read(self.orbs))

    def test_orbs_rejection_records_exact_stage_and_does_not_affect_metis(self):
        self.manager.observer=Mock()
        self.rest.overrides[ORBS]={"asks":[["1.000","2000"]],"bids":[["0.990","2000"]]}
        self.assertTrue(self.manager.refresh())
        self.manager.observer.market_failure.assert_called_with(
            ORBS,"kucoin_price","insufficient_full_volume_depth","insufficient_depth",D(10000),"buy")
        self.assertIsNone(self.cache.read(self.orbs))
        self.assertIsNotNone(self.cache.read(self.metis))
        self.clock.now+=20
        self.rest.stamp[ORBS]=int((self.clock.now-16)*1000)
        self.manager.refresh()
        self.manager.observer.market_failure.assert_called_with(
            ORBS,"kucoin_depth","stale_or_future_snapshot","stale_quote",None,None)

    def test_orbs_low_price_exact_amount_fee_and_cache_validation(self):
        self.rest.overrides[ORBS]={"asks":[["0.006","6000"],["0.007","6000"]],
                                  "bids":[["0.005","12000"]]}
        self.assertTrue(self.manager.refresh())
        frame=self.cache.read(self.orbs)
        self.assertIsNotNone(frame)
        self.assertEqual((frame.buy.gross,frame.sell.gross),(D(64),D(50)))
        self.assertEqual((frame.buy.net_total,frame.sell.net_total),(D("64.064"),D("49.950")))

    def orbs_metadata(self):
        # Actual increments observed in the owner's public VPS diagnostic.
        self.rest.metadata_overrides[ORBS] = {
            "baseIncrement": "1", "quoteIncrement": "0.00001",
            "priceIncrement": "0.000001", "baseMinSize": "1",
        }

    def test_orbs_fractional_depth_sizes_preserve_exact_volume_and_fee(self):
        self.orbs_metadata()
        # Synthetic remaining sizes, not new orders. Even rows beyond the
        # required volume may be fractional and must not veto an exact quote.
        self.rest.overrides[ORBS] = {
            "asks": [["0.005500", "4000.25"], ["0.005501", "6000.5"],
                     ["0.006002", "50.125"]],
            "bids": [["0.005300", "6000.75"], ["0.005299", "5000.5"],
                     ["0.004999", "80.25"]],
        }
        self.assertTrue(self.manager.refresh())
        frame = self.cache.read(self.orbs)
        self.assertIsNotNone(frame)
        self.assertEqual((frame.buy.size, frame.sell.size), (D(10000), D(10000)))
        self.assertEqual((frame.buy.gross, frame.sell.gross),
                         (D("55.00599975"), D("52.99600075")))
        self.assertEqual((frame.buy.fee, frame.sell.fee), (D("0.05501"), D("0.05300")))
        self.assertEqual((frame.buy.net_total, frame.sell.net_total),
                         (D("55.06100975"), D("52.94300075")))
        self.assertEqual((frame.buy.limit, frame.sell.limit), (D("0.005501"), D("0.005299")))
        self.assertIsNotNone(self.cache.read(self.metis))
        self.assertEqual(len(self.rest.calls), 4)

    def test_orbs_off_tick_market_prices_keep_order_limit_on_tick(self):
        self.orbs_metadata()
        self.rest.overrides[ORBS] = {
            "asks": [["0.005500", "4000.25"], ["0.0055009", "6000"]],
            "bids": [["0.005300", "6000.75"], ["0.0052991", "5000.5"]],
        }
        self.assertTrue(self.manager.refresh())
        frame = self.cache.read(self.orbs)
        self.assertIsNotNone(frame)
        self.assertEqual((frame.buy.gross, frame.sell.gross),
                         (D("55.005399775"), D("52.996400675")))
        self.assertEqual((frame.buy.limit, frame.sell.limit), (D("0.005501"), D("0.005299")))
        self.assertEqual((frame.buy.bound, frame.sell.bound), (D("55.010000"), D("52.990000")))
        self.assertEqual((frame.buy.net_total, frame.sell.net_total),
                         (D("55.060409775"), D("52.943400675")))
        self.assertEqual((frame.buy.limit % frame.price_step, frame.sell.limit % frame.price_step),
                         (0, 0))

    def test_orbs_fractional_depth_does_not_relax_requested_size_or_limit(self):
        self.orbs_metadata()
        self.rest.overrides[ORBS] = {
            "asks": [["0.0055001", "13000.25"]],
            "bids": [["0.005300", "13000.75"]],
        }
        # Valid observed prices, but a zero-slippage order cannot be filled
        # at a permitted price tick: the FOK depth recheck must still reject.
        strict = replace(self.orbs, slippage=D(0))
        invalid_size = replace(self.orbs, amount=D("10000.25"))
        self.manager = Manager(self.cache, [strict, invalid_size, self.metis], client=self.client)
        observer = self.manager.observer = Mock()
        self.assertTrue(self.manager.refresh())
        self.assertIsNone(self.cache.read(strict))
        self.assertIsNone(self.cache.read(invalid_size))
        observer.market_failure.assert_any_call(
            ORBS, "kucoin_price", "insufficient_depth_at_limit", "insufficient_depth", D(10000), "buy")
        observer.market_failure.assert_any_call(
            ORBS, "kucoin_price", "requested_size_outside_limits", "invalid_data", D("10000.25"), "buy")
        self.assertIsNotNone(self.cache.read(self.metis))

    def test_orbs_fractional_depth_total_below_full_volume_still_rejected(self):
        self.orbs_metadata()
        self.rest.overrides[ORBS] = {
            "asks": [["0.005500", "9999.99"]],
            "bids": [["0.005300", "13000.75"]],
        }
        self.manager.observer = Mock()
        self.assertTrue(self.manager.refresh())
        self.assertIsNone(self.cache.read(self.orbs))
        self.manager.observer.market_failure.assert_called_with(
            ORBS, "kucoin_price", "insufficient_full_volume_depth", "insufficient_depth", D(10000), "buy")
        self.assertIsNotNone(self.cache.read(self.metis))

    def test_cache_rejects_mutated_derived_fee_and_debit(self):
        self.manager.refresh()
        raw=json.loads(self.path.read_text())
        for field in ("fee_bound","fee","kcs_debit"):
            body=json.loads(json.dumps(raw))
            body["frames"][self.orbs.key]["buy"][field]="0" if field!="kcs_debit" else "1"
            self.path.write_text(json.dumps(body))
            self.assertIsNone(self.cache.read(self.orbs))
            self.assertIsNotNone(self.cache.read(self.metis))

    def test_cache_read_no_client_and_request_key(self):
        self.assertIsNone(self.cache.read(self.orbs))
        self.manager.refresh()
        reader = Cache(self.path, wall=self.clock, clock=self.clock)
        before = list(self.rest.calls)
        self.assertIsNotNone(reader.read(self.metis))
        self.assertIsNone(reader.read(replace(self.metis, amount=D(51))))
        self.assertIsNone(reader.read(replace(self.metis, revision="changed")))
        self.assertIsNone(reader.read(replace(self.metis, fee=D("0.002"))))
        self.assertIsNone(reader.read(replace(self.metis, sell_policy=FeePolicy("base", D(".001")))))
        self.assertEqual(before, self.rest.calls)

    def test_source_age_and_configurable_expiry(self):
        self.rest.stamp[ORBS] = int((self.clock.now - 4) * 1000)
        self.manager.refresh()
        frame = self.cache.read(self.orbs)
        self.assertEqual(frame.expires, self.clock.now + 11)
        self.clock.now += 3
        self.assertIsNone(self.cache.read(self.orbs, validity=7))
        self.assertIsNotNone(self.cache.read(self.orbs))
        self.clock.now += 8
        self.assertIsNone(self.cache.read(self.orbs))
        self.assertIsNotNone(self.cache.read(self.metis))
        self.clock.now += 4
        self.assertIsNone(self.cache.read(self.metis))

    def test_update_same_book_does_not_extend_expiry(self):
        self.rest.stamp[ORBS] = int(self.clock.now * 1000)
        self.manager.refresh()
        first = self.cache.read(self.orbs)
        self.clock.now += 10
        self.manager.refresh()
        next_frame = self.cache.read(self.orbs)
        self.assertEqual(next_frame.exchange_ms, first.exchange_ms)
        self.assertEqual(next_frame.expires, first.expires)
        self.assertEqual(next_frame.received, first.received)
        self.clock.now += 5
        self.manager.refresh()
        self.assertIsNone(self.cache.read(self.orbs))
        self.assertIsNotNone(self.cache.read(self.metis))

    def test_partial_symbol_failure_invalidates_only_failed_symbol(self):
        self.manager.refresh()
        self.clock.now += 1
        self.rest.failure.add(("depth", ORBS))
        self.manager.refresh()
        self.assertIsNone(self.cache.read(self.orbs))
        self.assertIsNotNone(self.cache.read(self.metis))
        self.assertIsNotNone(self.cache.read(self.metis_other))
        self.rest.failure = {("symbol", METIS)}
        self.clock.now += 1
        self.manager.refresh()
        self.assertIsNotNone(self.cache.read(self.orbs))
        self.assertIsNone(self.cache.read(self.metis))
        self.assertIsNone(self.cache.read(self.metis_other))

    def test_insufficient_depth_one_size_only(self):
        self.rest.overrides[METIS] = {"asks": [["30.000", "40"]], "bids": [["29.000", "40"]]}
        self.manager.refresh()
        self.assertIsNone(self.cache.read(self.metis))
        self.assertIsNotNone(self.cache.read(self.metis_other))
        self.assertIsNotNone(self.cache.read(self.orbs))

    def test_corruption_unsafe_mode_clock_and_boot_fail_closed(self):
        self.manager.refresh()
        original = self.path.read_text()
        body = json.loads(original)
        body["frames"][self.orbs.key]["buy"]["net_total"] = "1"
        self.path.write_text(json.dumps(body))
        self.assertIsNone(self.cache.read(self.orbs))
        self.path.write_text(original)
        self.path.chmod(0o644)
        self.assertIsNone(self.cache.read(self.orbs))
        self.path.chmod(0o600)
        self.clock.now -= 1
        self.assertIsNone(self.cache.read(self.orbs))
        self.clock.now += 1
        self.cache.boot = "different-boot"
        self.assertIsNone(self.cache.read(self.orbs))

    def test_shorter_producer_validity(self):
        manager = Manager(self.cache, [self.metis], validity=6, interval=6, client=self.client)
        manager.refresh()
        self.assertEqual(self.cache.read(self.metis).expires, self.clock.now + 6)
        self.clock.now += 6
        self.assertIsNone(self.cache.read(self.metis))

    def test_blocked_symbol_reader_never_waits_for_refresh(self):
        self.manager.refresh()
        entered, release = Event(), Event()
        real = self.rest.request

        def request(route, symbol):
            if route == "depth" and symbol == ORBS:
                entered.set()
                if not release.wait(5):
                    raise AssertionError("fixture deadlock")
            return real(route, symbol)

        with patch.object(self.rest, "request", side_effect=request):
            thread = Thread(target=self.manager.refresh)
            thread.start()
            try:
                self.assertTrue(entered.wait(2))
                self.assertIsNotNone(self.cache.read(self.metis))
                self.assertIsNotNone(self.cache.read(self.orbs))
                self.assertFalse(self.manager.refresh())
                self.clock.now += 15
                self.assertIsNone(self.cache.read(self.orbs))
            finally:
                release.set()
                thread.join(5)
            self.assertFalse(thread.is_alive())

    def test_orbs_public_requests_never_enable_order_or_private_fees(self):
        client = ClassicRest(Settings())
        with patch.object(client, "_request", return_value={"fixture": True}) as request:
            self.assertEqual(client.request("depth", ORBS), {"fixture": True})
            self.assertEqual(client.request("symbol", ORBS), {"fixture": True})
            self.assertEqual(request.call_count, 2)
            with self.assertRaises(Unavailable):
                client.request("fees", ORBS)

    def test_manager_starts_immediately_and_uses_interval(self):
        class Stop:
            done = False
            waits = []

            def is_set(self):
                return self.done

            def wait(self, seconds):
                self.waits.append(seconds)
                self.done = True
        stop = Stop()
        self.manager.run(stop)
        self.assertEqual(stop.waits, [15])
        self.assertIsNotNone(self.cache.read(self.orbs))

    def test_completed_symbol_publishes_before_slow_symbol(self):
        entered, release, published = Event(), Event(), Event()
        real, real_publish = self.rest.request, self.cache.publish
        def request(route, symbol):
            if route == "depth" and symbol == ORBS:
                entered.set()
                if not release.wait(5):
                    raise AssertionError("fixture deadlock")
            return real(route, symbol)
        def publish(frames):
            real_publish(frames)
            if self.metis.key in frames:
                published.set()
        with patch.object(self.rest, "request", side_effect=request), patch.object(
                self.cache, "publish", side_effect=publish):
            thread = Thread(target=self.manager.refresh)
            thread.start()
            try:
                self.assertTrue(entered.wait(2))
                self.assertTrue(published.wait(2))
                self.assertIsNotNone(self.cache.read(self.metis))
                self.assertIsNone(self.cache.read(self.orbs))
            finally:
                release.set()
                thread.join(5)
            self.assertFalse(thread.is_alive())
        self.assertIsNotNone(self.cache.read(self.orbs))

    def test_read_from_other_process(self):
        self.manager.refresh()
        code = """
from decimal import Decimal
import sys
from kucoin.client import FeePolicy
from kucoin.price_manager import Cache, Request
clock = lambda: float(sys.argv[2])
frame = Cache(sys.argv[1], wall=clock, clock=clock).read(
    Request("ORBS-USDT", Decimal(10000), "qs-v1", FeePolicy("quote"), FeePolicy("quote")))
assert frame is not None and frame.buy.net_total == Decimal("10070.06"), frame
"""
        subprocess.run([sys.executable, "-B", "-c", code, str(self.path), str(self.clock.now)],
                       check=True, timeout=5)

    def test_fee_policies_and_valuation_expiry(self):
        base = replace(self.orbs, revision="base", buy_policy=FeePolicy("base", D(".001")),
                       sell_policy=FeePolicy("base", D(".001")))
        kcs_policy = FeePolicy("KCS", D(".001"), D("10"), self.clock.now + 5)
        kcs = replace(self.orbs, revision="kcs", buy_policy=kcs_policy, sell_policy=kcs_policy)
        Manager(self.cache, [base, kcs], client=self.client).refresh()
        b, k = self.cache.read(base), self.cache.read(kcs)
        self.assertEqual(b.buy.size - b.buy.fee, base.amount)
        self.assertEqual(b.sell.size + b.sell.fee, base.amount)
        self.assertEqual(b.buy.fee_currency, "ORBS")
        self.assertEqual(k.buy.fee_currency, "KCS")
        self.assertEqual(k.buy.fee_usdt, k.buy.fee * D(10))
        self.clock.now += 5
        self.assertIsNone(self.cache.read(kcs))
        self.assertIsNotNone(self.cache.read(base))

    def test_nonregular_or_oversized_cache_is_miss(self):
        os.mkfifo(self.path, 0o600)
        self.assertIsNone(self.cache.read(self.orbs))
        self.path.unlink()
        self.path.symlink_to(Path(self.folder.name) / "missing")
        self.assertIsNone(self.cache.read(self.orbs))
        self.path.unlink()
        self.path.write_bytes(b" "*262145)
        self.path.chmod(0o600)
        self.assertIsNone(self.cache.read(self.orbs))

    def test_future_and_malformed_depth_isolated(self):
        self.rest.stamp[ORBS] = int((self.clock.now + 2)*1000)
        self.manager.refresh()
        self.assertIsNone(self.cache.read(self.orbs))
        self.assertIsNotNone(self.cache.read(self.metis))
        self.rest.stamp[ORBS] = 10**400
        self.manager.refresh()
        self.assertIsNone(self.cache.read(self.orbs))
        self.assertIsNotNone(self.cache.read(self.metis))
