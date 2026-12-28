"""Regression for the release-test host isolation boundary."""
from contextlib import nullcontext
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

from shared_control import selected
from worker_broker import Broker
from control_protocol import NETSWAP


class OfflineIsolationTests(unittest.TestCase):
    def test_installed_config_permission_error_does_not_select_legacy_mode(self):
        # A denied production read must not be interpreted as missing config.
        with patch("shared_control.read_config",side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                selected()
        broker=Broker(system=Mock(),netswap=Mock(),shared=Mock(side_effect=PermissionError),
                      locks=lambda _:nullcontext(),metadata=lambda _: (None,None))
        with patch("telemetry_reader.slot",return_value="primary"),patch("telemetry_reader.backup",side_effect=FileNotFoundError):
            status=broker.status(NETSWAP)
            self.assertEqual(status["state"],"unknown")
            self.assertEqual(status["actions"],[])
            result=broker.operate(NETSWAP,"start",status["revision"])
            self.assertEqual(result["result"],"denied")
            broker.system.show.assert_not_called()
            broker.netswap.action.assert_not_called()

    def test_tripwire_denies_before_any_real_host_read(self):
        # Child process only: an intentional denied-path probe must not taint
        # the ordinary runner, and must never read the actual files.
        code="""
import os,sqlite3
from tools.offline_paths import deny_installed_paths,verify
attempts=deny_installed_paths()
for access in (
    lambda:os.stat('/etc/bot-dashboard-workers/general.json'),
    lambda:open('/etc/bot-dashboard-workers/general.json','rb'),
    lambda:sqlite3.connect('file:/var/lib/metis-bot/kucoin.sqlite3?mode=ro',uri=True),
):
    try:access()
    except PermissionError:pass
    else:raise SystemExit('Installed path was not denied')
assert {path for path,_ in attempts} == {"/etc/bot-dashboard-workers/general.json","/var/lib/metis-bot/kucoin.sqlite3"}
assert not verify(attempts)
"""
        result=subprocess.run([sys.executable,"-EsB","-c",code],
                              cwd=Path(__file__).resolve().parents[1],capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn("TEST HOST ISOLATION FAILED",result.stderr)
