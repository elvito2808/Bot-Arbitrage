"""Offline notification and isolation checks. Never open a network connection."""
from decimal import Decimal
import json
import os
from pathlib import Path
import queue
import socket
import struct
from tempfile import TemporaryDirectory
from threading import Event
import time
import unittest
from unittest.mock import Mock, patch

import metis_telegram as tg
from lifecycle_lock import lifecycle_lock
import notify_events as events
from telegram_store import ASSETS, Store, report


def message(text, number=1, **fields):
    msg = {"text": text, "message_id": number, "date": 100, "from": {"id": 7},
           "chat": {"type": "private", "id": 8}}
    return {"update_id": number, "message": msg | fields}


class TelegramTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        from notification_schema import DEFAULT
        policy=patch("telegram_store.load_policy",return_value=DEFAULT)
        policy.start();self.addCleanup(policy.stop)
        for target,value in (("shared_control.GENERAL_PATH",self.root/"absent-peer-config"/"general.json"),
                             ("notify_events.GROUP_REQUEST",self.root/"group-request"),
                             ("notify_events.RUNTIME",self.root/"notify-runtime")):
            fixture=patch(target,value);fixture.start();self.addCleanup(fixture.stop)
        lock = self.root/"lifecycle.lock"
        lock.touch(mode=0o600)
        guard = patch.object(tg, "lifecycle_lock",
                             side_effect=lambda: lifecycle_lock(lock, owner_uid=os.geteuid()))
        guard.start()
        self.addCleanup(guard.stop)
        self.open_store()
        self.before = dict.fromkeys(ASSETS, "100")
        self.after = dict(zip(ASSETS, ["99", "105", "100.9", "97", "100"]))
        self.trade = dict(kind="trade", mode="Normal", pair="METIS", at=100, identity="unique",
                          status="COMPLETE", before=self.before, price="5",
                          changes=list(zip(ASSETS, ["-1", "5", ".9", "-3", "0"])))

    def open_store(self):
        self.store = Store(self.root/"state")
        self.addCleanup(self.store.db.close)

    def bodies(self):
        return [r[0] for r in self.store.db.execute("SELECT body FROM queue ORDER BY rowid")]

    def test_owner_formula(self):
        text, profit = report(self.trade, self.after)
        self.assertEqual(Decimal(profit), Decimal("1.5"))
        for field in ("total_usdt=302", "total_metis=199.9", "diff_metis=-0.1", "diff_usdt=2",
                      "metis_price=5", "arbitrage=METIS/m.USDT", "status=COMPLETE"):
            self.assertIn(field, text)

    def test_no_fabricated_profit(self):
        for price in ("NaN", "0", None, "-1", "Infinity"):
            self.assertEqual(report(self.trade | dict(price=price), self.after)[1], "Pending")
        for after in ({}, self.after | {ASSETS[4]: "101"}, self.after | {ASSETS[2]: "-1"}):
            self.assertEqual(report(self.trade, after)[1], "Pending")

    def test_unknown_completion_restart(self):
        with self.store.db:
            for status in ("UNKNOWN", "UNKNOWN", "COMPLETE"):
                self.store.ingest(self.trade | dict(status=status))
        self.open_store()
        self.store.ingest(dict(kind="balance", mode="Normal", at=102, values=self.after))
        self.assertEqual(len(self.bodies()), 3)
        self.assertIn("profit=1.5", self.bodies()[-1])
        self.assertIn("00:01:40", self.bodies()[-1])
        self.assertIsNone(self.store.get("Dry-Runprofit"))

    def test_independent_consecutive_and_recovery(self):
        def event(key, kind="error"):
            self.store.ingest(dict(kind=kind, mode="Dry-Run", key=key, at=10, critical=True))
        with self.store.db:
            for _ in range(20):
                event("one")
                event("two")
            event("two", "ok")
        self.open_store()
        self.assertEqual(self.bodies(), [])
        for _ in range(43):
            event("one")
        event("two")
        event("one", "ok")
        event("one", "ok")
        self.assertEqual(len(self.bodies()), 4)
        for n, body in zip((21, 42, 63), self.bodies()):
            self.assertIn(f"failures={n}", body)
        self.assertIn("Recovery", self.bodies()[-1])
        self.assertEqual(self.store.get("errors"), {"Dry-Run two": 1})

    def test_capacity_restart_priority(self):
        with self.store.db, self.assertLogs(level="WARNING") as drops:
            for i in range(1000):
                self.store.enqueue(2, str(i))
            self.store.enqueue(4, "opportunity")
            self.store.enqueue(0, "resolution")
        self.open_store()
        self.assertEqual(len(drops.records), 2)
        self.assertEqual(len(self.bodies()), 1000)
        send = Mock()
        tg.deliver(self.store, send)
        self.assertIn("resolution", send.call_args.args[0])

    def test_outage_and_global_rate_limit(self):
        self.store.enqueue(0, "result")
        original = self.bodies()
        send = Mock(side_effect=[tg.Retry(30), None])
        with patch("time.time", return_value=100):
            tg.deliver(self.store, send)
        self.open_store()
        with patch("time.time", return_value=129):
            tg.deliver(self.store, send)
        self.assertEqual(send.call_count, 1)
        self.assertEqual(self.bodies(), original)
        with patch("time.time", return_value=131):
            tg.deliver(self.store, send)
        self.assertEqual(self.bodies(), [])

    def test_authentication(self):
        for i, change in enumerate(({"from": {"id": 8}}, {"chat": {"id": 8, "type": "group"}},
                                    {"chat": {"id": 9, "type": "private"}}, {"date": 40},
                                    {"forward_origin": {}}, {"via_bot": {}}), 1):
            tg.command(self.store, message("/start_bot", i, **change), 7, 8, 100)
        self.assertIsNone(self.store.get("confirm"))
        self.assertEqual(self.bodies(), [])

    def test_confirmation_expiry_replay_restart(self):
        with self.store.db:
            tg.command(self.store, message("/stop_bot"), 7, 8, 100)
            code = self.store.get("confirm")[0]
            confirm = message("/confirm "+code, 2)
            self.assertEqual(tg.command(self.store, confirm, 7, 8, 101), "stop_bot")
        self.open_store()
        self.assertIsNone(tg.command(self.store, confirm, 7, 8, 102))
        self.assertIsNone(tg.command(self.store, message("/confirm "+code, 3), 7, 8, 102))
        tg.command(self.store, message("/restart_bot", 4), 7, 8, 103)
        code = self.store.get("confirm")[0]
        self.assertIsNone(tg.command(self.store, message("/confirm "+code, 5, date=162), 7, 8, 163))

    def test_menu_logs_and_no_echo(self):
        for cmd in tg.COMMANDS:
            self.assertIn("/"+cmd, tg.MENU)
        for i in range(101):
            self.store.log("logs", str(i))
        for args, count in (([], 20), (["999"], 100)):
            self.assertEqual(len(tg.reply(self.store, "Normal", "logs", args).splitlines()), count)
        tg.command(self.store, message("/start_bot ; secret"), 7, 8, 100)
        self.assertNotIn("secret", str(self.bodies()))
        self.assertIsNone(self.store.get("confirm"))

    def test_service_control_fail_closed(self):
        with patch.object(tg, "systemctl") as run:
            self.assertEqual(tg.control("stop; danger"), "Blocked")
            run.assert_not_called()
        with patch.object(tg, "REQUEST", self.root/"request"), patch.object(tg, "state", return_value="active"), \
                patch.object(tg, "systemctl", return_value="a"*32) as run, patch("time.sleep"):
            self.assertIn("Blocked", tg.control("stop_bot"))
            self.assertEqual(run.call_count, 1)
            self.assertFalse(tg.REQUEST.exists())

    def test_drain_gate(self):
        stop = Event()
        with patch.object(events, "_mode", "Normal"), patch.object(events, "RUNTIME", self.root), \
                patch.dict("os.environ", INVOCATION_ID="current"), patch.object(events, "_restart", False):
            for target, expiry in (("current", -1), ("old", 20)):
                (self.root/"request").write_text(f"{target} restart_bot {time.time()+expiry}")
                self.assertFalse(events.drain(stop))
            (self.root/"request").write_text(f"current restart_bot {time.time()+50}")
            self.assertTrue(events.drain(stop, blocked=True))
            self.assertFalse(stop.is_set())
            self.assertFalse(events._restart)
            self.assertTrue(events.drain(stop))
            self.assertTrue(stop.is_set())
            self.assertTrue(events._restart)

    def test_sender_credentials(self):
        channel = Mock()
        for uid in (12, 13):
            data = struct.pack("3i", 1, uid, 20)
            channel.recvmsg.return_value = (json.dumps(self.trade).encode(),
                                            [(socket.SOL_SOCKET, socket.SCM_CREDENTIALS, data)], 0, None)
            tg.receive(channel, 13, self.store)
            self.assertEqual(len(self.bodies()), int(uid == 13))

    def test_transport_no_redirect_or_token_log(self):
        with patch("http.client.HTTPSConnection") as https:
            response = https.return_value.getresponse.return_value
            response.status = 302
            response.read.return_value = b'{"ok":false,"description":"private-token"}'
            with self.assertRaises(tg.Retry) as err:
                tg.api("fixture", "sendMessage")
            self.assertNotIn("private-token", str(err.exception))
            https.assert_called_once_with("api.telegram.org", timeout=35)

    def test_dry_run_real_pipeline(self):
        from test_metis_dual_pair import DualPairTests
        case = DualPairTests()
        self.addCleanup(case.doCleanups)
        case.setUp()
        pending = queue.Queue()
        with patch.object(events, "_mode", "Dry-Run"), patch.object(events, "_pending", pending):
            case.worker.assess(case.stop)
            case.worker.assess(case.stop)
        while not pending.empty():
            self.store.ingest(pending.get())
        bodies = self.bodies()
        self.assertEqual(sum("status=COMPLETE" in text for text in bodies), 2)
        self.assertTrue(any("funding insufficient" in text for text in bodies))
        self.assertTrue(any("profit=19.344676" in text for text in bodies))
        self.assertTrue(all("Dry-Run" in text for text in bodies))

    def test_normal_mocked_reconciliation(self):
        from test_trade_execution import TradeTest
        case = TradeTest()
        self.addCleanup(case.doCleanups)
        case.setUp()
        pending = queue.Queue()
        with patch.object(events, "_mode", "Normal"), patch.object(events, "_pending", pending):
            case.test_direct_metis_pipeline_with_mocked_transports()
        trades = [e for e in pending.queue if e["kind"] == "trade"]
        self.assertEqual([e["status"] for e in trades], ["UNKNOWN", "COMPLETE"])
        self.assertTrue(trades[-1]["price"])
        self.assertEqual(len(trades[-1]["before"]), 4)
        self.assertNotIn("wallet", json.dumps(trades))

    def test_silent_dispatch_anchor_and_transfer(self):
        for kind, at, fields in [
                ("balance", 94, dict(values=self.before)),
                ("anchor", 95, dict(pair="METIS", identity="unique")),
                ("balance", 96, dict(values=self.after | {ASSETS[-1]: "105"}))]:
            self.store.ingest(dict(mode="Normal", at=at, kind=kind, **fields))
        self.assertFalse(self.bodies())
        self.store.ingest(self.trade | {"before": {k: "100" for k in ASSETS[:-1]}})
        self.store.ingest(dict(mode="Normal", at=101, kind="balance", values=self.after | {ASSETS[-1]: "105"}))
        self.store.ingest(dict(mode="Normal", at=102, kind="balance", values=self.after))
        self.assertEqual(len(self.bodies()), 1)
        self.assertIn("profit=Pending", self.bodies()[0])

    def test_fixed_start_stop_restart(self):
        with patch.object(tg, "REQUEST", self.root/"request"), patch("time.sleep"):
            for action, expected in zip(tg.ACTIONS, ("Started", "Stopped", "Restarted")):
                initial = "inactive" if action == "start_bot" else "active"
                states = [initial, "inactive"] if action == "stop_bot" else [initial, "active", "active"]
                replies = ["a"*32]
                if action == "start_bot":
                    replies.append("")
                replies.extend(["success"] if action == "stop_bot" else ["b"*32, "b"*32])
                with patch.object(tg, "systemctl", side_effect=replies) as run, \
                        patch.object(tg, "state", side_effect=states):
                    self.assertEqual(tg.control(action), expected)
                    self.assertTrue(all(c.args[0] in ("show", "start") for c in run.call_args_list))

    def test_failed_incomplete_and_success_bypass_threshold(self):
        for status in ("FAILED", "INCOMPLETE", "COMPLETE"):
            self.store.ingest(self.trade | dict(status=status, identity=status))
        self.assertEqual(len(self.bodies()), 3)
        self.assertEqual(self.store.db.execute("SELECT DISTINCT rank FROM queue").fetchall(), [(0,)])

    def test_owner_configuration_and_health_are_read_only(self):
        self.store.ingest(dict(mode="Dry-Run", kind="config", text="amount=50", at=1))
        self.store.ingest(dict(mode="Dry-Run", kind="balance", values=self.before, at=2))
        self.assertFalse(self.bodies())
        for cmd in ("config", "balance"):
            self.assertNotEqual(tg.reply(self.store, "Dry-Run", cmd, ["overwrite"]), "Unavailable")
            self.assertEqual(tg.reply(self.store, "Normal", cmd, []), "Unavailable")
        self.assertEqual(self.store.get("Dry-Runconfig"), "amount=50")

    def test_safe_log_projection(self):
        from types import SimpleNamespace
        settings = SimpleNamespace(mode="Normal", usdc=None, enabled=True, amount=50,
                                   profit_threshold=1, interval=2, token="hidden", rpc="private-endpoint")
        pending = queue.Queue()
        with patch.dict("os.environ", METIS_NOTIFY="1"), patch.object(events, "_mode", "Normal"), \
                patch.object(events, "_pending", pending):
            events.configure(settings)
        item = pending.get_nowait()
        self.assertNotIn("hidden", str(item))
        self.assertNotIn("private-endpoint", str(item))

    def test_full_local_channel_never_blocks(self):
        pending = queue.Queue(1)
        pending.put({})
        with patch.object(events, "_mode", "Normal"), patch.object(events, "_pending", pending), \
                self.assertLogs(level="WARNING"):
            events.emit("ok", key="Depth")

    def status_message(self, active="active", invocation="current", now=110):
        properties = f"ActiveState={active}\nInvocationID={invocation}"
        with patch.object(tg, "systemctl", return_value=properties) as run, patch("time.time", return_value=now):
            number = self.store.get("offset", 1)
            tg.command(self.store, message("/status", number, date=now), 7, 8, now)
            run.assert_called_once_with("show", "-p", "ActiveState", "-p", "InvocationID")
        self.assertIsNone(self.store.get("confirm"))
        return self.bodies()[-1]

    def observe_health(self, mode="Dry-Run"):
        prior = self.bodies()
        pending = queue.Queue()
        with patch.object(events, "_mode", mode), patch.object(events, "_pending", pending), \
                patch.dict("os.environ", INVOCATION_ID="current"), patch("time.time", return_value=100):
            for venue in ("Metis", "KuCoin"):
                self.assertEqual(events.observed(venue, lambda: 1), 1)
        with self.store.db:
            while not pending.empty():
                self.store.ingest(pending.get())
        self.assertEqual(self.bodies(), prior)

    def test_running_status_persisted_and_read_only(self):
        self.observe_health()
        self.open_store()
        text = self.status_message()
        for field in ("Last observed mode: Dry-Run", "Trading service: active", "Metis: Read succeeded",
                      "KuCoin: Read succeeded", "00:01:40+00:00", "Trading readiness: Unknown"):
            self.assertIn(field, text)
        self.assertFalse(self.store.get("errors"))

    def test_status_stopped_or_restarted(self):
        self.observe_health("Normal")
        stopped = self.status_message("inactive")
        self.assertIn("Last observed mode: Normal", stopped)
        self.assertIn("Trading service: inactive", stopped)
        self.assertNotIn("Read succeeded", stopped)
        self.assertEqual(self.status_message(invocation="new").count("unverified service invocation"), 2)

    def test_status_missing_stale_and_mode_isolation(self):
        self.assertEqual(self.status_message().count("missing evidence"), 2)
        self.observe_health()
        self.assertEqual(self.status_message(now=160).count("stale evidence"), 2)
        self.assertNotIn("Read succeeded", self.status_message(now=99))
        self.store.ingest(dict(mode="Normal", kind="config", text="amount=50", at=110))
        self.assertEqual(self.status_message().count("missing evidence"), 2)

    def test_status_disconnected_and_failed_read(self):
        self.observe_health("Normal")
        pending = queue.Queue()
        with patch.object(events, "_mode", "Normal"), patch.object(events, "_pending", pending), \
                patch.dict("os.environ", INVOCATION_ID="current"), patch("time.time", return_value=105):
            events.health("Metis", "Disconnected")
            with self.assertRaises(OSError):
                events.observed("KuCoin", Mock(side_effect=OSError("private-endpoint")))
        while not pending.empty():
            self.store.ingest(pending.get())
        text = self.status_message()
        self.assertIn("Metis: Disconnected", text)
        self.assertIn("KuCoin: Read failed", text)
        self.assertNotIn("private-endpoint", text)
        self.assertFalse(self.store.get("errors"))

    def exact_pair(self, side="buy", missing=False):
        import test_normal_pnl as pnl
        from dataclasses import replace
        case = pnl.NormalProfitTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        # Match the harness's synthetic admission resource to the real adapter's stable.
        venue = pnl.harness.Venue

        def route(name, *args):
            adapter = venue(name, *args)
            if name == "NetSwap":
                adapter.quote_resource = replace(adapter.quote_resource, asset="m.USDT")
            return adapter

        pending = queue.Queue()
        with patch.object(events, "_mode", "Normal"), patch.object(events, "_pending", pending), \
                patch.object(pnl.harness, "Venue", side_effect=route), \
                patch.object(events, "outcome", wraps=events.outcome) as outcome:
            case.pair(pnl.M_USDT, side, 900000 if side == "buy" else 980000,
                      ".190" if side == "buy" else "-.130", priced=True, missing=missing)
        trade, status, actions, actuals, valuation = outcome.call_args.args
        self.assertEqual(status, "COMPLETE")
        self.assertIsNone(valuation)
        event, = [e for e in pending.queue if e["kind"] == "trade"]
        return event, trade, actions, actuals

    def test_exact_realized_without_valuation_resolves_owner_profit(self):
        event, *_ = self.exact_pair()
        self.assertEqual(Decimal(event["price"]), Decimal("1.10"))
        frame = dict.fromkeys(ASSETS, "100000")
        at = event["at"]
        self.store.ingest(dict(kind="balance", mode="Normal", values=frame, at=at-2))
        self.store.ingest(dict(kind="anchor", mode="Normal", identity=event["identity"], pair="METIS", at=at-1))
        self.store.ingest(event)
        self.assertIn("profit=Pending", self.bodies()[-1])
        values = dict(zip(ASSETS, ["99999", "100001.096", "100000.997", "99999.1", "100000"]))
        self.store.ingest(dict(kind="balance", mode="Normal", values=values, at=at+1))
        text = self.store.get("Normallast_trade")
        self.assertIn("metis_price=1.1", text)
        self.assertIn("profit=0.1927", text)
        self.assertEqual(len(self.bodies()), 2)

    def test_exact_kucoin_buy_reverses_fee_once(self):
        event, *_ = self.exact_pair("sell")
        self.assertEqual(Decimal(event["price"]), Decimal("1.10"))

    def test_exact_missing_fee_stays_pending(self):
        event, *_ = self.exact_pair(missing=True)
        self.assertIsNone(event["price"])
        self.assertEqual(report(event, self.after)[1], "Pending")

    def test_contradictory_fill_evidence(self):
        from dataclasses import replace
        _, trade, actions, legs = self.exact_pair()
        swap, fill = legs
        for bad in (replace(fill, cash=Decimal("3")), replace(fill, net=Decimal("0")),
                    replace(fill, status="partial"), replace(fill, fees=(("METIS", Decimal(".004")),)),
                    replace(fill, credits=())):
            self.assertIsNone(events.fill_price(trade, actions, [swap, bad], None))
        self.assertIsNone(events.fill_price(trade, actions[:-1], legs, None))
        self.assertIsNone(events.fill_price(trade, actions, legs, dict(vwap_usdt="2", order=fill.venue_id)))
