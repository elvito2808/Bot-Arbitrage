"""F03 stopped-only config gate: real file transactions, fake systemd, no network."""
from contextlib import nullcontext, contextmanager
from decimal import Decimal
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from configuration_schema import GENERAL, NETSWAP, PEERS, validate
from peer_configuration import profile, runtime, default_profile, make_pair, read_public
from settings_store import SettingsStore, net_document, public_net, identifier, lifecycle_metadata
from worker_broker import Broker
from test_worker_broker import FakeSystem
from dex.netswap.service import config, apply_market_settings
from kucoin.client import KuCoin
import peer_worker

MM,QUICK,UBE=PEERS


class ConfigTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.peers=self.root/"peers";self.peers.mkdir()
        self.history=self.root/"history";self.history.mkdir(mode=0o700)
        self.net=self.root/"service.json"
        self.net.write_text('{"mode":"Dry-Run","usdc":{"enabled":true,"amount":"50","profit_threshold":"0.15"}}')
        self.net.chmod(0o640)
        # No installed RPC slot or backup endpoint belongs to this fixture.
        for fixture in (patch("telemetry_reader.slot",return_value="primary"),
                        patch("telemetry_reader.backup",side_effect=FileNotFoundError)):
            fixture.start();self.addCleanup(fixture.stop)
        self.system=FakeSystem()
        net=Mock(mode=Mock(return_value="Dry-Run"),intent=Mock(return_value=False),approved=Mock(return_value="Dry-Run"))
        from shared_control import selected
        self.broker=Broker(system=self.system,netswap=net,locks=lambda _:nullcontext(),
                           shared=lambda:selected(self.peers/"general.json",owner=os.geteuid()))
        self.broker.metadata=lambda w:lifecycle_metadata(w,net_path=self.net,peer_dir=self.peers,owner=os.geteuid())
        self.store=SettingsStore(self.broker,net_path=self.net,peer_dir=self.peers,history=self.history,
                                 owner=os.geteuid(),net_guard=lambda _:nullcontext(),clock=lambda:100)

    def get(self,scope):
        r=self.store.dispatch(dict(action="config_get",scope=scope))
        self.assertEqual(r["result"],"success",r)
        return r["config"]

    def save(self,scope,updates,view=None):
        view=self.get(scope) if view is None else view
        return self.store.dispatch(dict(action="config_save",scope=scope,expected=view["revision"],values=view["values"]|updates))

    def restore(self,scope,version,view=None):
        view=self.get(scope) if view is None else view
        return self.store.dispatch(dict(action="config_restore",scope=scope,expected=view["revision"],version=version))

    def backup(self,scope,view=None):
        view=self.get(scope) if view is None else view
        return self.store.dispatch(dict(action="config_backup",scope=scope,expected=view["revision"]))

    def test_global_inheritance_override_and_stale_peer(self):
        before=self.get(MM)
        self.assertEqual(before["effective"]["interval"],5)
        self.assertIsNone(before["values"]["interval"])
        self.assertEqual(self.save(GENERAL,{"interval":17,"timeout":9})["result"],"success")
        self.assertEqual(self.save(MM,{"interval":3},before)["result"],"denied")
        self.assertEqual(runtime(MM,self.peers,owner=os.geteuid())["interval"],17)
        self.assertEqual(self.save(MM,{"interval":3,"amount":"501.25"})["result"],"success")
        self.assertEqual(runtime(MM,self.peers,owner=os.geteuid())["interval"],3)
        self.assertEqual(runtime(QUICK,self.peers,owner=os.geteuid())["interval"],17)
        self.assertEqual(runtime(UBE,self.peers,owner=os.geteuid())["timeout"],9)
        self.assertIsNone(self.get(QUICK)["values"]["interval"])
        self.assertEqual(make_pair(MM,self.get(MM)["values"]).amount_atomic,501250000000000000000)
        self.assertEqual(self.system.calls,[])

    def test_lifecycle_revision_binds_configuration_and_market(self):
        before=self.broker.status(MM)
        self.assertEqual(self.save(MM,{"base_symbol":"TEST","amount":"600"})["result"],"success")
        after=self.broker.status(MM)
        self.assertNotEqual(before["revision"],after["revision"])
        self.assertEqual(after["configured_markets"],["TEST/USDC"])
        self.assertEqual(after["configuration_revision"],self.get(MM)["revision"])
        self.assertEqual(self.broker.operate(MM,"start",before["revision"])["result"],"denied")
        self.assertEqual(self.system.calls,[])

    def test_manual_backup_preview_save_restore_and_permissions(self):
        before=self.get(QUICK)
        b=self.backup(QUICK)
        self.assertEqual(b["result"],"success")
        self.assertFalse((self.peers/(QUICK+".json")).exists())
        version=before["version"]
        self.assertEqual(b["config"]["history"],[{"version":version,"saved_at":100}])
        after=self.save(QUICK,{"amount":"1234","base_symbol":"TEST"})
        self.assertEqual(after["result"],"success")
        saved=after["config"]["version"]
        self.assertNotEqual(saved,version)
        self.assertEqual((self.peers/(QUICK+".json")).stat().st_mode&0o777,0o644)
        archive=self.history/QUICK/(version+".json")
        self.assertEqual(archive.stat().st_mode&0o777,0o600)
        show=self.store.dispatch(dict(action="config_version",scope=QUICK,version=version))
        self.assertEqual(show["version"],before["values"])
        restored=self.restore(QUICK,version)
        self.assertEqual(restored["result"],"success")
        self.assertEqual(restored["config"]["values"],before["values"])
        self.assertIn(saved,[r["version"] for r in restored["config"]["history"]])
        self.assertEqual(self.restore(UBE,version)["result"],"invalid")

    def test_history_pages_retain_previous_versions(self):
        for value in range(6,28):
            self.assertEqual(self.save(GENERAL,{"interval":value})["result"],"success")
        first=self.get(GENERAL)
        second=self.store.dispatch(dict(action="config_get",scope=GENERAL,page=1))["config"]
        self.assertEqual(first["history_count"],22)
        self.assertEqual(len(first["history"]),20)
        self.assertEqual(len(second["history"]),2)
        self.assertFalse(set(x["version"] for x in first["history"]) & set(x["version"] for x in second["history"]))
        self.assertEqual(first["revision"],second["revision"])

    def test_active_or_armed_denial_and_independence(self):
        self.system.running(MM)
        self.assertFalse(self.get(GENERAL)["writable"])
        self.assertEqual(self.save(GENERAL,{"interval":4})["result"],"denied")
        self.assertEqual(self.save(MM,{"amount":"100"})["result"],"denied")
        self.assertEqual(self.backup(MM)["result"],"success")
        self.assertEqual(self.save(UBE,{"amount":"10"})["result"],"success")
        self.system.rows[QUICK]["UnitFileState"]="enabled"
        self.assertEqual(self.save(QUICK,{"enabled":False})["result"],"denied")
        self.assertEqual(self.system.calls,[])

    def test_net_actual_json_engine_and_mode_protection(self):
        before=self.get(NETSWAP)
        self.assertEqual(before["values"]["mode"],"Dry-Run")
        self.assertEqual(before["fixed"]["chain_id"],1088)
        self.assertEqual(self.get(QUICK)["fixed"]["chain_id"],137)
        self.assertEqual(self.save(NETSWAP,{"mode":"Normal"})["result"],"invalid")
        self.assertEqual(self.save(NETSWAP,{"second_leg_retries":1})["result"],"invalid")
        updates=dict(amount="75.125",allowance_cap="400",reserve="3.1",log_level="DEBUG",
                     kucoin_timeout=8,kucoin_ipv4=False,kucoin_slippage="0.002",usdc_amount="15")
        self.assertEqual(self.save(NETSWAP,updates)["result"],"success")
        settings,_=config(self.net)
        self.assertEqual(settings.amount,Decimal("75.125"))
        self.assertEqual(settings.allowance_cap,Decimal("400"))
        self.assertEqual(settings.reserve,Decimal("3.1"))
        self.assertEqual(settings.usdc.amount,Decimal("15"))
        self.assertEqual(settings.log_level,"DEBUG")
        market=Mock(settings=None,rest=Mock())
        apply_market_settings(market,settings)
        self.assertEqual(market.settings.timeout,8)
        self.assertEqual(market.rest.settings.ipv4,False)
        self.assertEqual(market.settings.slippage,Decimal("0.002"))
        self.assertEqual(self.net.stat().st_mode&0o777,0o640)
        self.assertEqual(self.restore(NETSWAP,before["version"])["result"],"success")
        self.assertEqual(config(self.net)[0].amount,Decimal("50"))
        self.assertEqual(self.system.calls,[])

    def test_guard_and_legacy_external_change(self):
        before=self.get(NETSWAP)
        self.net.write_text('{"mode":"Dry-Run","amount":"51"}')
        self.assertEqual(self.save(NETSWAP,{"amount":"52"},before)["result"],"denied")
        @contextmanager
        def blocked(_):
            raise PermissionError("test")
            yield
        self.store.net_guard=blocked
        self.assertEqual(self.save(NETSWAP,{"amount":"53"})["result"],"denied")
        self.assertEqual(config(self.net)[0].amount,Decimal("51"))

    def test_validation_no_secret_unknown_or_bad_numbers(self):
        for scope,changes in ((MM,{"amount":3}),(MM,{"amount":"1e8"}),(MM,{"amount":"0.0000000000000000001"}),
            (MM,{"pool":"0x"+"0"*40}),(MM,{"base_symbol":"arbitrary URL"}),(MM,{"api_key":"SECRET"}),
            (MM,{"base_decimals":True}),(GENERAL,{"budget":301}),(GENERAL,{"interval":None}),
            (NETSWAP,{"profit_threshold":"0.0000001"}),(NETSWAP,{"fee_cap":"0"}),
            (NETSWAP,{"kucoin_slippage":"1"}),(NETSWAP,{"usdc_present":False})):
            with self.subTest(scope=scope,changes=changes):
                self.assertEqual(self.save(scope,changes)["result"],"invalid")
        self.assertFalse(any(self.history.iterdir()))
        self.assertFalse(any(self.peers.iterdir()))
        self.assertNotIn("SECRET",self.net.read_text())
        self.assertEqual(self.restore(MM,"../../secret")["result"],"invalid")
        with self.assertRaises(ValueError):
            self.store.dispatch(dict(action="config_save",scope="../../secret",expected="x",values={}))

    def test_failed_live_replace_preserves_backup_and_old_settings(self):
        path=self.peers/(MM+".json")
        before=self.get(MM)
        real=os.replace
        def fail(src,dst):
            if dst==path: raise OSError("fixture disk failure")
            return real(src,dst)
        with patch("settings_store.os.replace",side_effect=fail):
            self.assertEqual(self.save(MM,{"amount":"999"})["result"],"unverified")
        self.assertFalse(path.exists())
        self.assertEqual(self.get(MM)["version"],before["version"])
        self.assertEqual(len(self.get(MM)["history"]),1)
        self.assertFalse(any(self.peers.iterdir()))

    def test_refuse_symlink_duplicate_json_corrupt_backup_and_nan(self):
        path=self.peers/(MM+".json")
        secret=self.root/"secret";secret.write_text("fixture secret")
        path.symlink_to(secret)
        r=self.store.dispatch(dict(action="config_get",scope=MM))
        self.assertEqual(r["result"],"unavailable");self.assertNotIn("fixture secret",str(r))
        path.unlink()
        for bad in ('{"enabled":true,"enabled":false}', '{"interval":NaN}'):
            path.write_text(bad)
            with self.assertRaises(ValueError):read_public(path,owner=os.geteuid())
        path.unlink()
        view=self.backup(MM)["config"]
        archived=self.history/MM/(view["version"]+".json")
        raw=json.loads(archived.read_text());raw["values"]["amount"]="123"
        archived.write_text(json.dumps(raw))
        self.assertEqual(self.store.dispatch(dict(action="config_get",scope=MM))["result"],"unavailable")

    def test_busy_or_untrusted_history_fails_closed(self):
        @contextmanager
        def busy(_):
            raise BlockingIOError
            yield
        self.broker.locks=busy
        self.assertEqual(self.store.dispatch(dict(action="config_get",scope=GENERAL))["result"],"busy")
        self.broker.locks=lambda _:nullcontext()
        self.history.chmod(0o777)
        self.assertEqual(self.store.dispatch(dict(action="config_get",scope=GENERAL))["result"],"unavailable")

    @patch("connection_config.slot", return_value="primary")
    def test_all_peer_clients_consume_profile_values_and_no_account(self, _fixture_slot):
        for worker,module,constructor in ((MM,"dex.mmfinance.worker","qualify"),
                                            (QUICK,"dex.quickswap.client","QuickSwap"),
                                            (UBE,"dex.ubeswap.client","Ubeswap")):
            with self.subTest(worker=worker):
                self.assertEqual(self.save(worker,{"amount":"2.5","validity":8,"timeout":7,"ipv4":False,
                                                   "base_symbol":"TEST"})["result"],"success")
                settings=runtime(worker,self.peers,owner=os.geteuid())
                with patch("peer_worker.ReadOnlyRpc") as rpc, patch(module+"."+constructor) as adapter:
                    reader=peer_worker.quote_reader(worker,settings)
                    self.assertTrue(callable(reader))
                    self.assertEqual(rpc.call_args.kwargs,dict(timeout=7,ipv4=False))
                    if worker==MM:
                        with self.assertRaises(KeyError):
                            adapter.return_value={}
                            reader()
                        self.assertIsNone(adapter.call_args.kwargs["account"])
                        self.assertEqual(adapter.call_args.kwargs["validity"],8)
                        self.assertEqual(adapter.call_args.kwargs["pair"].amount_atomic,2500000000000000000)
                    else:
                        self.assertEqual(adapter.call_args.kwargs["validity"],8)
                        pair=adapter.call_args.kwargs["pair"]
                        self.assertEqual(pair.amount,2500000000000000000 if worker==QUICK else Decimal("2.5"))

    def test_false_peer_enabled_does_not_read(self):
        from threading import Event
        stop=Event()
        state=self.root/"state";state.mkdir(mode=0o700)
        settings=runtime(MM,self.peers,owner=os.geteuid()) | {"enabled":False}
        read=Mock()
        peer_worker.run(MM,state,stop,settings=settings,read=read,wait=lambda _:stop.set())
        read.assert_not_called()
        snapshot=json.loads((state/"snapshot.json").read_text())
        self.assertEqual(snapshot["status"],"stopped")
        self.assertEqual(snapshot["configuration_version"],identifier(MM,settings))
