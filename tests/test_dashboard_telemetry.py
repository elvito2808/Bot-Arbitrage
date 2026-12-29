import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from contextlib import nullcontext
from decimal import Decimal
import time

from control_protocol import UNITS, packet
from telemetry_writer import Publisher, safe_read, atomic, net_quote, cex_quote
from telemetry_schema import quote, observation, with_deviation
from telemetry_reader import Reader
from worker_broker import Systemd

NET,PEER,*_=UNITS
NOW=1800000000
INV="a"*32
APPLIED="b"*64
REV="c"*64
HASH="0x"+"d"*64


def test_quote():
    return dict(venue="DEX",base="METIS",quote="m.USDT",amount="50",buy_price="0.04",sell_price="0.03",
        buy_cost="2",sell_revenue="1.5",reserve_base="10000",reserve_quote="350",fee_bps=30,
        block=123,block_hash=HASH,observed_at=NOW-1,expires_at=NOW+9,latency_ms=200,router="reserve_calculation")


def status(w):
    return dict(state="active",invocation=INV,mode="Dry-Run" if w==NET else "Read-only",revision=REV,
                configuration_revision="f"*64,reboot_intent=False)


def netdata(w=NET):
    return dict(worker_id=w,schema_version=1,invocation_id=INV,mode="Dry-Run",published_at=NOW-1,
                configuration_version=APPLIED,quotes=[test_quote()],health=[],events=[])


class ProjectionTests(unittest.TestCase):
    def setUp(self):
        # No installed RPC slot or backup endpoint belongs to this fixture.
        for fixture in (patch("telemetry_reader.slot",return_value="primary"),
                        patch("telemetry_reader.backup",side_effect=FileNotFoundError)):
            fixture.start();self.addCleanup(fixture.stop)
        self.broker=Mock()
        self.broker.clock.return_value=NOW
        self.broker.status.side_effect=status
        self.broker._snapshot.side_effect=status
        self.broker.locks.side_effect=lambda *a:nullcontext()
        self.data=netdata()
        self.reader=Reader(self.broker,read=lambda *a:self.data,probe_read=Mock(side_effect=OSError),
                           telegram_read=Mock(side_effect=OSError),identity=lambda w:APPLIED)

    def test_exact_quote_unchanged(self):
        live=self.reader.live(NET)
        self.assertEqual(live["quotes"],[with_deviation(test_quote())])
        self.assertEqual(live["price_state"],"fresh")
        self.assertEqual(live["applied"],APPLIED)
        packet(live)

    def test_expired_price_hidden(self):
        self.data["quotes"][0]["expires_at"]=NOW
        live=self.reader.live(NET)
        self.assertEqual(live["price_state"],"expired")
        self.assertEqual(live["quotes"],[])

    def test_expired_or_invalidated_price_retained_only_as_last_known(self):
        previous=test_quote()|{"expires_at":NOW}
        self.data.update(quotes=[],last_quotes=[previous])
        live=self.reader.live(NET)
        self.assertEqual(live["quotes"],[])
        self.assertEqual(live["last_quotes"],[with_deviation(previous)])
        self.assertEqual(live["price_state"],"expired")
        self.data["invocation_id"]="e"*32
        self.assertEqual(self.reader.live(NET)["last_quotes"],[])

    def test_publication_during_status_read_is_not_rejected_as_future(self):
        # Read clock must be sampled after the snapshot, not before systemd/file I/O.
        self.data["published_at"]=NOW+0.1
        self.broker.clock.side_effect=[NOW,NOW+0.2,NOW+0.3]
        self.assertEqual(self.reader.live(NET)["quotes"],[with_deviation(test_quote())])

    def test_read_only_snapshot_does_not_contend_with_mutations(self):
        from worker_broker import Broker
        broker=Broker(locks=Mock(side_effect=BlockingIOError),clock=lambda:NOW)
        with patch.object(broker,"_snapshot",side_effect=status):
            reader=Reader(broker,read=lambda *a:self.data,probe_read=Mock(side_effect=OSError),telegram_read=Mock(side_effect=OSError),identity=lambda w:APPLIED)
            self.assertEqual(reader.live(NET)["price_state"],"fresh")
        broker.locks.assert_not_called()

    def test_wrong_invocation_configuration_and_future_never_live(self):
        for key,value in (("invocation_id","e"*32),("configuration_version","e"*64),("published_at",NOW+1),("mode","Normal")):
            with self.subTest(key=key):
                self.data=netdata()|{key:value}
                self.assertEqual(self.reader.live(NET)["quotes"],[])

    def test_inactive_and_race_never_live(self):
        self.broker.status.side_effect=lambda w:status(w)|{"state":"inactive"}
        self.assertEqual(self.reader.live(NET)["quotes"],[])
        self.broker.status.side_effect=[status(NET),status(NET)|{"revision":"e"*64}]
        self.assertEqual(self.reader.live(NET)["quotes"],[])

    def test_peer_exact_quote_and_units(self):
        q=test_quote(); q.update(base="WCRO",quote="USDC",amount="500",base_decimals=18,quote_decimals=6,
                   reserve_base_atomic="10000000000000000000000",reserve_quote_atomic="350000000")
        self.data=netdata(PEER)|dict(mode="Read-only",status="quote",quote=q,reason=None,latency_ms=30)
        live=self.reader.live(PEER)
        self.assertEqual(live["quotes"][0]["buy_price"],q["buy_price"])
        self.assertEqual(Decimal(live["quotes"][0]["reserve_base"]),Decimal(10000))
        self.assertEqual(live["quotes"][0]["router"],"matched")
        self.assertEqual(live["health"][0]["chain_id"],25)
        self.data.update(status="unavailable",quote=None,reason="quote_failed")
        self.assertEqual(self.reader.live(PEER)["health"][0]["status"],"failed")

    def test_arbitrary_text_rejected_and_history_bounded(self):
        self.data["quotes"][0]["secret"]="credential"
        self.assertNotIn("credential",str(self.reader.live(NET)))
        self.assertEqual(self.reader.live(NET)["quotes"],[])
        self.data["events"]=[dict(id=f"{i:032x}",at=NOW-i,code="quote",block=i) for i in range(160)]
        for p in range(4):
            rows=self.reader.logs(NET,p)
            self.assertEqual(len(rows["events"]),40)
            self.assertEqual(rows["more"],p<3)
            packet(rows)
        self.data["events"][0]["message"]="SECRET"
        self.assertFalse(self.reader.logs(NET,0)["available"])
        self.assertNotIn("SECRET",str(self.reader.logs(NET,0)))

    def test_latest_prices_still_available_after_stop(self):
        self.data["last_quotes"]=[test_quote()]
        self.broker.status.side_effect=lambda w:status(w)|{"state":"inactive"}
        result=self.reader.live(NET)
        self.assertEqual(result["quotes"],[])
        self.assertEqual(result["last_quotes"],[with_deviation(test_quote())])

    def test_latest_twenty_logs_and_allowlisted_cycle(self):
        from logging_utils import CycleCapture
        from telemetry_schema import event
        emitted=[]
        capture=CycleCapture(Mock(),emitted.append)
        capture.info("Starting arbitrage check cycle")
        capture.info("Quickswap Orbs_USDC.e prices: Sell=%s, Buy=%s","0.0054","0.0055")
        capture.info("No Arbitrage")
        capture.finish()
        self.assertEqual(len(emitted),1)
        self.assertEqual(emitted[0][-1],"No Arbitrage")
        rows=[dict(id=f"{i:032x}",at=NOW-i,code="cycle_report",block=None,lines=emitted[0]) for i in range(50)]
        self.data["events"]=rows
        self.assertEqual(len(self.reader.logs(NET,0,20)["events"]),20)
        with self.assertRaises(ValueError):event(rows[0]|{"lines":["Starting arbitrage check cycle","credential=secret"]})

    def test_rate_limit_and_fixed_probe(self):
        row=observation("RPC","success",NOW,chain_id=25,block=123,source="provider_probe")
        self.reader.probe_read=lambda w:dict(id=INV,worker=w,slot="primary",started_at=NOW-1,completed_at=NOW,health=[row])
        with patch("telemetry_reader.slot",return_value="primary"):
            self.assertEqual(self.reader.dispatch(dict(action="connection_probe",worker=PEER)),{"result":"denied"})
        self.broker.system.probe.assert_not_called()
        with patch("worker_broker.subprocess.run") as run:
            Systemd().probe(PEER)
            self.assertEqual(run.call_args.args[0][-2:],["start","bot-rpc-probe@"+PEER+".service"])
            with self.assertRaises(ValueError):Systemd().probe("sshd")

    def test_selection_rejects_active_and_invalid_fields(self):
        with patch("telemetry_reader.selection_revision",return_value=REV):
            req=dict(action="connection_select",worker=PEER,slot="backup",expected=REV,selection_revision=REV)
            self.assertEqual(self.reader.dispatch(req),{"result":"denied"})
            with self.assertRaises(ValueError):self.reader.dispatch(req|{"url":"https://evil.invalid"})
            with self.assertRaises(ValueError):self.reader.dispatch(req|{"slot":"https://evil.invalid"})
            with self.assertRaises(ValueError):self.reader.dispatch(dict(action="live_logs",worker=PEER,page=4))


class PublisherTests(unittest.TestCase):
    def test_ring_and_failure_invalidates(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{"INVOCATION_ID":INV}):
            p=Publisher(Path(d),NET)
            p.send("quote",test_quote());p.q.join()
            path=Path(d)/"dashboard-telemetry.json"
            self.assertEqual(safe_read(path,os.geteuid())["quotes"],[test_quote()])
            p.send("health",observation("RPC","failed",NOW,reason="quote_failed"))
            p.q.join()
            self.assertEqual(safe_read(path,os.geteuid())["quotes"],[])
            self.assertEqual(safe_read(path,os.geteuid())["last_quotes"],[test_quote()])
            p.close()
            self.assertFalse(p.thread.is_alive())

    def test_file_permissions_symlink_and_strict_shape(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);path=base/"data";atomic(path,{"ok":True})
            self.assertEqual(safe_read(path,os.geteuid()),{"ok":True})
            path.chmod(0o644)
            with self.assertRaises(PermissionError):safe_read(path,os.geteuid())
            path.chmod(0o600);link=base/"link";link.symlink_to(path)
            with self.assertRaises(OSError):safe_read(link,os.geteuid())
            path.write_text('{"k":1,"k":2}')
            with self.assertRaises(ValueError):safe_read(path,os.geteuid())

    def test_actual_netswap_quote_projection(self):
        from dex.netswap.client import Quote
        mark=time.monotonic()
        q=Quote(50*10**18,2000000,1500000,10000*10**18,350000000,3,"0x7b",HASH,mark,mark+10)
        sink=Mock()
        with patch("telemetry_writer._sink",sink):
            net_quote(q,25)
        row=sink.send.call_args_list[0].args[1]
        self.assertEqual(row["buy_price"],str(q.buy_price))
        self.assertEqual(row["sell_price"],str(q.sell_price))
        self.assertEqual(row["buy_cost"],"2.000000")
        self.assertEqual(row["router"],"reserve_calculation")
        quote(row)

    def test_cex_projection_exact_gross(self):
        mark=time.monotonic();sink=Mock()
        with patch("telemetry_writer._sink",sink):
            cex_quote("buy",Decimal("50"),Mock(gross=Decimal("2"),expires=mark+5),Mock(received=mark,expires=mark+5))
        row=sink.send.call_args.args[1]
        self.assertEqual(row["buy_price"],"0.04")
        self.assertEqual(row["buy_cost"],"2")
        self.assertIsNone(row["fee_bps"])

    def test_final_cex_fee_projection_preserves_gross(self):
        mark=time.monotonic();sink=Mock()
        with patch("telemetry_writer._sink",sink):
            cex_quote("buy",Decimal("50"),Mock(gross=Decimal("2"),net_total=Decimal("2.002"),expires=mark+5),Mock(received=mark,expires=mark+5))
        row=sink.send.call_args.args[1]
        self.assertEqual(row["buy_price"],"0.04")
        self.assertEqual(row["final"]["buy_cost"],"2.002")
        self.assertEqual(row["final"]["buy_price"],"0.04004")

class ProbeTests(unittest.TestCase):
    def test_only_public_rpc_methods_and_chain_failure(self):
        from connection_probe import probe
        rpc=Mock(side_effect=["0x19",{"number":"0x7b","hash":HASH}])
        with patch("connection_probe.slot",return_value="primary"),patch("connection_probe.resolve",return_value="https://example.invalid"),patch("rpc.ReadOnlyRpc",return_value=rpc):
            result=probe(PEER)
        self.assertEqual(result["health"][0]["status"],"success")
        self.assertEqual([x.args for x in rpc.call_args_list],[("eth_chainId",),("eth_getBlockByNumber","latest",False)])
        rpc=Mock(return_value="0x1")
        with patch("connection_probe.slot",return_value="primary"),patch("connection_probe.resolve",return_value="https://example.invalid"),patch("rpc.ReadOnlyRpc",return_value=rpc):
            result=probe(PEER)
        self.assertEqual(result["health"][0]["reason"],"wrong_chain")
        self.assertEqual(rpc.call_count,1)

class SelectionTests(unittest.TestCase):
    def test_select_saves_only_enum_and_requires_guard(self):
        broker=Mock();broker.locks.side_effect=lambda *a:nullcontext()
        broker._snapshot.side_effect=lambda w:status(w)|{"state":"inactive"}
        reader=Reader(broker)
        req=dict(action="connection_select",worker=PEER,slot="backup",expected=REV,selection_revision=REV)
        with patch("telemetry_reader.selection_revision",return_value=REV),patch("telemetry_reader.selected",return_value=("primary",True)),patch("telemetry_reader.slot",return_value="backup"),patch("settings_store.durable_write") as write:
            self.assertEqual(reader.dispatch(req),{"result":"success"})
            self.assertEqual(write.call_args.args[1],{"slot":"backup"})
            self.assertEqual(write.call_args.kwargs,{"mode":0o644})
        req["worker"]=NET
        with patch("telemetry_reader.selection_revision",return_value=REV),patch("telemetry_reader.selected",return_value=("primary",True)),patch("settings_store.netswap_guard",side_effect=PermissionError),patch("settings_store.durable_write") as write:
            self.assertEqual(reader.dispatch(req),{"result":"denied"})
            write.assert_not_called()

    def test_actual_deviation_from_reserve_and_quote(self):
        q=test_quote()
        result=with_deviation(q)
        self.assertEqual(result["buy_deviation_pct"],"14.285714")
        self.assertEqual(result["sell_deviation_pct"],"14.285714")
        self.assertEqual(result["buy_price"],q["buy_price"])

    def test_unreadable_rpc_slot_is_not_treated_as_missing(self):
        from connection_config import resolve
        primary=Mock(return_value="https://primary.invalid")
        with patch("connection_config.read",side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                resolve(PEER,primary)
        primary.assert_not_called()
        with patch("connection_config.read",side_effect=FileNotFoundError):
            self.assertEqual(resolve(PEER,primary),"https://primary.invalid")
        primary.assert_called_once_with()

    def test_endpoint_resolver_never_silently_fails_over(self):
        from connection_config import resolve
        primary=Mock(return_value="https://primary.invalid")
        with patch("connection_config.slot",return_value="backup"),patch("connection_config.backup",side_effect=PermissionError):
            with self.assertRaises(PermissionError):resolve(PEER,primary)
        primary.assert_not_called()
        with patch("connection_config.slot",return_value="primary"):
            self.assertEqual(resolve(PEER,primary),"https://primary.invalid")
