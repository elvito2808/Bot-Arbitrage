"""Offline restricted broker and shared lifecycle acceptance; no real systemctl or RPC."""
from contextlib import contextmanager, nullcontext
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import Mock, patch

import control_protocol as protocol
from lifecycle_lock import lifecycle_lock
import worker_broker as wb
from dex.netswap import cli
import metis_telegram as tg

PEER = "cronos_mmfinance_v2"
NET = protocol.NETSWAP


class FakeSystem:
    def __init__(self):
        self.rows = {worker:dict(LoadState="loaded",ActiveState="inactive",MainPID="0",
                                  InvocationID="",ActiveEnterTimestampMonotonic="0",
                                  UnitFileState="disabled",Result="success") for worker in protocol.UNITS}
        self.calls = []
        self.bad_stop = False
        self.counter = 0

    def show(self, worker):
        return dict(self.rows[worker])

    def command(self,worker,action):
        self.calls.append((worker,action))
        row = self.rows[worker]
        if action=="start":
            self.counter+=1
            row.update(ActiveState="active",MainPID="91",InvocationID=f"{self.counter:032x}",
                       ActiveEnterTimestampMonotonic="1000000")
        elif action=="stop":
            row.update(ActiveState="failed" if self.bad_stop else "inactive",MainPID="0",
                       Result="timeout" if self.bad_stop else "success")
        elif action in ("enable","disable"):
            row["UnitFileState"]="enabled" if action=="enable" else "disabled"
        else:
            raise AssertionError(action)

    def running(self,worker):
        self.command(worker,"start")
        self.calls.clear()


class BrokerTests(unittest.TestCase):
    def setUp(self):
        # No installed RPC slot or backup endpoint belongs to this fixture.
        for fixture in (patch("telemetry_reader.slot",return_value="primary"),
                        patch("telemetry_reader.backup",side_effect=FileNotFoundError)):
            fixture.start();self.addCleanup(fixture.stop)
        self.system=FakeSystem()
        self.netswap=Mock()
        self.netswap.mode.return_value="Dry-Run"
        self.netswap.approved.return_value="Dry-Run"
        self.netswap.intent.return_value=False
        self.broker=wb.Broker(system=self.system,netswap=self.netswap,locks=lambda _:nullcontext(),
                              clock=lambda:100,monotonic=lambda:50,shared=lambda:False,
                              metadata=lambda _: (None,None))

    def act(self, worker, action):
        before=self.broker.status(worker)
        return self.broker.operate(worker,action,before["revision"])

    def test_registered_read_only_worker_lifecycle_and_boot(self):
        self.assertEqual(self.broker.status(PEER)["mode"],"Read-only")
        self.assertEqual(self.act(PEER,"enable_boot")["result"],"success")
        self.assertEqual(self.act(PEER,"start")["result"],"success")
        status=self.broker.status(PEER)
        self.assertEqual(status["pid"],91)
        self.assertEqual(status["uptime_seconds"],49)
        self.assertEqual(self.act(PEER,"restart")["result"],"success")
        self.assertNotEqual(self.broker.status(PEER)["invocation"],status["invocation"])
        self.assertEqual(self.act(PEER,"stop")["result"],"success")
        self.assertFalse(self.broker.status(PEER)["reboot_intent"])
        self.assertEqual(self.system.calls,[(PEER,"enable"),(PEER,"start"),(PEER,"stop"),
                                            (PEER,"start"),(PEER,"disable"),(PEER,"stop")])
        self.assertEqual(self.broker.status("polygon_quickswap_v2")["state"],"inactive")
        self.netswap.action.assert_not_called()

    def test_stale_replay_and_unknown_worker_action_denied(self):
        token=self.broker.status(PEER)["revision"]
        self.assertEqual(self.broker.operate(PEER,"start",token)["result"],"success")
        self.assertEqual(self.broker.operate(PEER,"start",token)["result"],"denied")
        self.assertEqual(self.system.calls,[(PEER,"start")])
        for bad in ({"action":"stop","worker":"ssh.service","expected":token},
                    {"action":"execute","worker":PEER,"expected":token},
                    {"action":"status_all","command":"rm"}, {"action":"status","worker":[]},
                    {"action":"start","worker":PEER,"expected":"x"}):
            with self.assertRaises((ValueError,TypeError)):
                self.broker.dispatch(bad)
        self.assertEqual(len(self.system.calls),1)

    def test_unclean_restart_never_restarts(self):
        self.system.running(PEER)
        self.system.bad_stop=True
        self.assertEqual(self.act(PEER,"restart")["result"],"unverified")
        self.assertEqual(self.system.calls,[(PEER,"stop")])

    def test_systemd_timeout_and_unavailable_never_fake_state(self):
        self.system.rows[PEER]["LoadState"]="not-found"
        status=self.broker.status(PEER)
        self.assertEqual(status["state"],"unknown")
        self.assertEqual(status["actions"],[])
        self.assertIsNone(status["observed_at"])
        with patch.object(self.system,"show",side_effect=subprocess.TimeoutExpired("show",8)):
            self.assertEqual(self.broker.status(PEER)["state"],"unknown")
        self.system.rows[PEER]["LoadState"]="loaded"
        with patch.object(self.system,"command",side_effect=subprocess.TimeoutExpired("start",45)) as cmd:
            self.assertEqual(self.act(PEER,"start")["result"],"unverified")
            cmd.assert_called_once()

    def test_unprovisioned_normal_cannot_start_or_restart_but_cooperative_stop_allowed(self):
        self.netswap.mode.return_value="Normal"
        self.netswap.approved.return_value="Normal"
        self.assertNotIn("start",self.broker.status(NET)["actions"])
        self.assertEqual(self.act(NET,"start")["result"],"denied")
        self.system.running(NET)
        self.netswap.intent.return_value=True
        self.assertEqual(self.act(NET,"restart")["result"],"denied")
        self.netswap.action.assert_not_called()
        def stop(action,before):
            self.assertEqual(action,"stop")
            self.system.rows[NET].update(ActiveState="inactive",MainPID="0")
            self.netswap.intent.return_value=False
            return True
        self.netswap.action.side_effect=stop
        self.assertEqual(self.act(NET,"stop")["result"],"success")
        self.assertEqual(self.system.calls,[])

    def test_provisioned_normal_start_and_restart_are_verified(self):
        self.netswap.mode.return_value="Normal"
        self.netswap.approved.return_value="Normal"
        self.netswap.normal_ready.return_value=True
        def start(action,before):
            self.assertIn(action,("start","restart"))
            self.assertEqual(before["mode"],"Normal")
            self.system.counter+=1
            self.system.rows[NET].update(ActiveState="active",MainPID="14",InvocationID=f"{self.system.counter:032x}")
            self.netswap.intent.return_value=True
            return True
        self.netswap.action.side_effect=start
        self.assertIn("start",self.broker.status(NET)["actions"])
        self.assertEqual(self.act(NET,"start")["result"],"success")
        self.assertIn("restart",self.broker.status(NET)["actions"])
        self.assertEqual(self.act(NET,"restart")["result"],"success")
        self.assertEqual(self.system.calls,[])

    def test_dry_run_start_requires_actual_new_invocation_and_intent(self):
        self.netswap.action.return_value=True
        self.assertEqual(self.act(NET,"start")["result"],"unverified")
        def start(action,before):
            self.system.rows[NET].update(ActiveState="active",MainPID="14",InvocationID="a"*32)
            self.netswap.intent.return_value=True
            return True
        self.netswap.action.side_effect=start
        self.assertEqual(self.act(NET,"start")["result"],"success")
        self.assertEqual(self.system.calls,[])

    def test_busy_lock_fails_without_mutation(self):
        @contextmanager
        def busy(_):
            raise BlockingIOError
            yield
        self.broker.locks=busy
        self.assertEqual(self.broker.status(PEER)["reason"],"busy")
        self.assertEqual(self.broker.operate(PEER,"start","a"*64)["result"],"busy")
        self.assertEqual(self.system.calls,[])

    def test_fixed_systemd_argv_and_netswap_raw_forbidden(self):
        system=wb.Systemd()
        with patch("worker_broker.subprocess.run") as run:
            system.command(PEER,"start")
            self.assertEqual(run.call_args.args[0],
                 ["/usr/bin/systemctl","--no-ask-password","--no-pager","start",protocol.UNITS[PEER]])
            for worker,action in ((NET,"stop"),(PEER,"kill"),("evil.service","start")):
                with self.assertRaises(ValueError):
                    system.command(worker,action)
            self.assertEqual(run.call_count,1)

    def test_protocol_reject_duplicate_and_untrusted_uid(self):
        channel=Mock()
        channel.getsockopt.return_value=struct.pack("3i",1,77,77)
        broker=Mock()
        wb.serve_connection(channel,broker,allowed_uid=100)
        channel.recv.assert_not_called()
        broker.dispatch.assert_not_called()
        channel.getsockopt.return_value=struct.pack("3i",1,100,100)
        channel.recv.return_value=b'{"action":"status_all","action":"start"}\n'
        wb.serve_connection(channel,broker,allowed_uid=100)
        broker.dispatch.assert_not_called()
        channel.recv.return_value=protocol.packet({"action":"status_all"})
        broker.dispatch.return_value={"workers":[]}
        wb.serve_connection(channel,broker,allowed_uid=100)
        channel.sendall.assert_called_once_with(protocol.packet({"workers":[]}))


class SharedLifecycleTests(unittest.TestCase):
    def test_fixed_inode_reentrant_blocks_other_thread_not_other_worker(self):
        with TemporaryDirectory() as temp:
            path=Path(temp)/"net.lock"
            peer=Path(temp)/"peer.lock"
            for p in (path,peer):
                p.touch(mode=0o600)
            result=[]
            def compete():
                try:
                    with lifecycle_lock(path,owner_uid=os.geteuid()):
                        result.append("acquired")
                except BlockingIOError:
                    result.append("busy")
                with lifecycle_lock(peer,owner_uid=os.geteuid()):
                    result.append("peer")
            with lifecycle_lock(path,owner_uid=os.geteuid()):
                with lifecycle_lock(path,owner_uid=os.geteuid()):
                    thread=Thread(target=compete)
                    thread.start();thread.join()
            self.assertEqual(result,["busy","peer"])
            with lifecycle_lock(path,owner_uid=os.geteuid()):
                self.assertTrue(path.is_file())
            path.chmod(0o666)
            with self.assertRaises(PermissionError):
                with lifecycle_lock(path,owner_uid=os.geteuid()):
                    pass

    def test_cli_and_companion_share_lock_and_deny_when_held(self):
        with TemporaryDirectory() as temp:
            lock=Path(temp)/"lifecycle"
            lock.touch(mode=0o600)
            config=Path(temp)/"service.json"
            def guard():
                return lifecycle_lock(lock,owner_uid=os.geteuid())
            with patch.object(cli,"CONFIG",config),patch.object(cli,"INSTALLED_CONFIG",config), \
                 patch.object(cli,"lifecycle_lock",side_effect=guard),patch.object(tg,"lifecycle_lock",side_effect=guard), \
                 patch.object(tg,"_control",return_value="Started") as call:
                result=[]
                with cli.operator_lock():
                    # CLI nested cooperative operation allowed in same thread.
                    self.assertEqual(tg.control("start_bot"),"Started")
                    thread=Thread(target=lambda:result.append(tg.control("start_bot")))
                    thread.start();thread.join()
                self.assertIn("Blocked",result[0])
                call.assert_called_once()
