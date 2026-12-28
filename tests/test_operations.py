"""F06 offline coverage: fixed policy, test mailbox, delivery and host samples."""
import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock,patch

from notification_schema import DEFAULT,revision,load_policy
from operations_reader import Operations,write
from telegram_store import Store
from metis_telegram import deliver
from system_monitor import host,service,snapshot,SERVICES
from control_protocol import UNITS
from telemetry_schema import HEX32
import time

NOW=1800000000
INV="a"*32
def projection(now=NOW,rev=None):
    return dict(invocation=INV,at=now-1,revision=rev or revision(DEFAULT),queued=0,history=[])
def setup_ops(root,clock=lambda:NOW):
    return Operations(directory=root,owner=os.geteuid(),clock=clock,
        unit_read=lambda:dict(ActiveState="active",InvocationID=INV),projection=lambda:projection(clock()))
def worker_runner(*argv):
    if argv[0].endswith("timedatectl"):return "yes\n"
    if argv[-1] not in SERVICES.values():raise AssertionError(argv)
    return "LoadState=loaded\nActiveState=active\nResult=success\nMainPID=123\nMemoryCurrent=1000000\nCPUUsageNSec=2000000000\nTasksCurrent=2\nNRestarts=1\nActiveEnterTimestampMonotonic=1000000\n"

class OperationsTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup);self.root=Path(d.name)
        fixture=patch("telegram_store.load_policy",return_value=DEFAULT)
        fixture.start();self.addCleanup(fixture.stop)
    def test_policy_and_mailbox_are_fixed_revision_checked_and_rate_limited(self):
        op=setup_ops(self.root);state=op.status()
        self.assertTrue(state["can_test"])
        pref=copy.deepcopy(DEFAULT);pref["events"]["opportunity"]=False
        self.assertEqual(op.dispatch(dict(action="notifications_save",expected=state["revision"],policy=pref)),{"result":"success"})
        self.assertEqual(load_policy(self.root,os.geteuid()),pref)
        self.assertEqual(op.dispatch(dict(action="notifications_save",expected=state["revision"],policy=DEFAULT)),{"result":"denied"})
        with self.assertRaises(ValueError):op.dispatch(dict(action="notifications_test",expected=revision(pref),recipient="other"))
        result=op.dispatch(dict(action="notifications_test",expected=revision(pref)))
        self.assertEqual(result["result"],"success");self.assertTrue(HEX32.fullmatch(result["id"]))
        self.assertEqual(op.dispatch(dict(action="notifications_test",expected=revision(pref))),{"result":"denied"})
        self.assertEqual(set(op.last_test()),{"id","at","expires_at"})
    def test_stale_projection_and_symlink_are_unavailable(self):
        op=setup_ops(self.root);op.projection=lambda:projection(NOW-100)
        self.assertFalse(op.status()["can_test"])
        op.projection=lambda:projection()|{"token":"secret"}
        self.assertIsNone(op.status()["observed_at"])
        write(self.root/"else.json",DEFAULT);(self.root/"policy.json").symlink_to(self.root/"else.json")
        self.assertEqual(op.dispatch({"action":"notifications_get"}),{"result":"unavailable"})
    def test_policy_filters_new_alerts_without_filtering_commands(self):
        store=Store(self.root/"state.sqlite");self.addCleanup(store.db.close)
        pref=copy.deepcopy(DEFAULT);pref["minimum"]="WARNING";pref["events"]["error"]=False
        with patch("telegram_store.load_policy",return_value=pref):
            with store.db:
                store.alert("trade","INFO","Normal",0,"secret-body",NOW)
                store.alert("error","ERROR","Normal",1,"other-secret",NOW)
                store.enqueue(2,"command answer")
        self.assertEqual(store.db.execute("SELECT count(*) FROM queue").fetchone()[0],1)
        history=store.dashboard_history()
        self.assertEqual([x["delivery"] for x in history],["suppressed","suppressed"])
        self.assertNotIn("secret",str(history))
    def test_test_delivery_at_most_once_and_expiry(self):
        store=Store(self.root/"state.sqlite");self.addCleanup(store.db.close)
        req=dict(id="b"*32,at=NOW,expires_at=NOW+120)
        with store.db:store.test_alert(req,NOW);store.test_alert(req,NOW)
        sender=Mock(side_effect=OSError("private token"))
        with patch("metis_telegram.time.time",return_value=NOW+1):
            deliver(store,sender);deliver(store,sender)
        sender.assert_called_once();self.assertEqual(store.dashboard_history()[0]["delivery"],"unverified")
        self.assertEqual(store.dashboard_history()[0]["attempts"],1)
        self.assertNotIn("private",str(store.dashboard_history()))
        # Reopening the durable DB and seeing the same mailbox never resends.
        with store.db:store.test_alert(req,NOW+2)
        self.assertEqual(store.db.execute("SELECT count(*) FROM queue").fetchone()[0],0)
        req2=req|{"id":"c"*32}
        with store.db:store.test_alert(req2,NOW+2)
        with patch("metis_telegram.time.time",return_value=NOW+121):
            deliver(store,sender)
        sender.assert_called_once();self.assertEqual(store.dashboard_history()[0]["delivery"],"expired")
    def test_definitive_test_rejection_not_retried(self):
        from metis_telegram import Retry
        store=Store(self.root/"state.sqlite");self.addCleanup(store.db.close)
        req=dict(id="e"*32,at=NOW,expires_at=NOW+120)
        with store.db:store.test_alert(req,NOW)
        sender=Mock(side_effect=Retry(0))
        with patch("metis_telegram.time.time",return_value=NOW+1):
            deliver(store,sender);deliver(store,sender)
        sender.assert_called_once();self.assertEqual(store.dashboard_history()[0]["delivery"],"failed")
    def test_success_and_retry_are_distinct(self):
        store=Store(self.root/"state.sqlite");self.addCleanup(store.db.close)
        with store.db:store.alert("trade","INFO","Dry-Run",0,"body",NOW)
        with patch("metis_telegram.time.time",return_value=NOW):
            deliver(store,Mock(side_effect=OSError()))
        self.assertEqual(store.dashboard_history()[0]["delivery"],"retrying")
        with patch("metis_telegram.time.time",return_value=NOW+5):
            deliver(store,Mock())
        h=store.dashboard_history()[0];self.assertEqual(h["delivery"],"sent");self.assertEqual(h["attempts"],2)
    def test_host_proc_real_and_deterministic_cpu_delta(self):
        data=host();self.assertIsNotNone(data["memory"]);self.assertGreater(data["memory"]["total"],0)
        self.assertIsNotNone(data["cpu_percent"]);self.assertTrue(0<=data["cpu_percent"]<=100)
        p=self.root;(p/"net").mkdir();(p/"stat").write_text("cpu  10 0 0 90 0 0 0 0\n")
        (p/"net/dev").write_text("header\nheader\neth0: 100 0 0 0 0 0 0 0 200 0 0 0 0 0 0 0\n")
        (p/"meminfo").write_text("MemTotal: 1000 kB\nMemAvailable: 600 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n")
        (p/"loadavg").write_text("0.5 0.6 0.7 1/5 1");(p/"uptime").write_text("123.0 0")
        def advance(_):
            (p/"stat").write_text("cpu  20 0 0 100 0 0 0 0\n")
            (p/"net/dev").write_text("header\nheader\neth0: 110 0 0 0 0 0 0 0 220 0 0 0 0 0 0 0\n")
        times=iter([10,11]);d=host(p,advance,lambda:next(times))
        self.assertEqual(d["cpu_percent"],50);self.assertEqual(d["network"]["rx_per_second"],10)
    def test_system_allowlist_and_safe_error_projection(self):
        def read(w,_):
            return dict(worker_id=w,schema_version=1,events=[dict(id="d"*32,at=NOW-1,code="quote_failed",block=None)])
        with patch("system_monitor.journal",return_value=None),patch("system_monitor.disk",return_value=None):
            data=snapshot(clock=lambda:NOW,runner=worker_runner,read=read)
        self.assertEqual(len(data["services"]),len(SERVICES))
        self.assertEqual(len(data["errors"]),4);self.assertTrue(data["clock_sync"])
        self.assertEqual(data["services"][0]["memory_bytes"],1000000)
        with self.assertRaises(ValueError):
            setup_ops(self.root).dispatch({"action":"system_monitor","unit":"sshd.service"})
