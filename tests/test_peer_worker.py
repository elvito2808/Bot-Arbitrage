"""Read-only peer daemon tests: no sockets, order ports, signers or live RPC."""
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import peer_worker as peer

WORKER = peer.PEERS[0]


def quote():
    return dict(block=10, block_hash="0x"+"1"*64, observed_at=99, expires_at=110,
                amount="500", fee_bps=17, buy_cost="1", sell_revenue="0.9")


class PeerServiceTests(unittest.TestCase):
    def test_expired_quote_and_failed_read_replace_prior_result(self):
        stop = Event()
        snapshots = []
        observations = [quote(), dict(quote(), expires_at=100), ValueError("SECRET")]
        with TemporaryDirectory() as d:
            directory = Path(d)
            def wait(_):
                snapshots.append(json.loads((directory/"snapshot.json").read_text()))
                if len(snapshots)==3:
                    stop.set()
            peer.run(WORKER,directory,stop,read=Mock(side_effect=observations),clock=lambda:100,wait=wait)
            self.assertEqual([x["status"] for x in snapshots],["quote","unavailable","unavailable"])
            for item in snapshots[1:]:
                self.assertIsNone(item["quote"])
                self.assertNotIn("SECRET",json.dumps(item))
            last=json.loads((directory/"snapshot.json").read_text())
            self.assertEqual(last["status"],"stopped")
            self.assertEqual([x["sequence"] for x in snapshots],[2,3,4])
            self.assertEqual(last["sequence"],5)
            self.assertEqual((directory/"snapshot.json").stat().st_mode & 0o777,0o600)

    def test_duplicate_lock_and_separate_directories(self):
        with TemporaryDirectory() as d1, TemporaryDirectory() as d2:
            with peer.worker_lock(Path(d1)):
                with self.assertRaises(BlockingIOError):
                    with peer.worker_lock(Path(d1)):
                        pass
                with peer.worker_lock(Path(d2)):
                    pass
            self.assertTrue((Path(d1)/"worker.lock").exists())

    def test_unknown_worker_never_reads_or_publishes(self):
        read=Mock()
        with TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                peer.run("metis_netswap",Path(d),Event(),read=read)
            read.assert_not_called()
            self.assertEqual(list(Path(d).iterdir()),[])

    def test_stop_does_not_publish_a_late_quote(self):
        stop=Event()
        with TemporaryDirectory() as d:
            def read():
                stop.set()
                return quote()
            peer.run(WORKER,Path(d),stop,read=read,clock=lambda:100)
            result=json.loads((Path(d)/"snapshot.json").read_text())
            self.assertEqual(result["status"],"stopped")
            self.assertEqual(result["sequence"],2)
            self.assertIsNone(result["quote"])

    @patch("connection_config.slot", return_value="primary")
    def test_mmfinance_reader_explicitly_no_account(self, _fixture_slot):
        result=dict(quote(),height=10,received_at=99,base_decimals=18,quote_decimals=6,
                    amount_atomic="500000000000000000000",reserve_base="3000",reserve_quote="1000",
                    buy_price="1",sell_price="0.9",status="diagnostic_quote",calldata="SECRET")
        from peer_configuration import runtime
        with TemporaryDirectory() as d, \
                patch("peer_configuration.runtime", side_effect=lambda worker: runtime(worker, Path(d)/"absent")) as fixture, \
                patch("peer_worker.ReadOnlyRpc") as rpc, patch("dex.mmfinance.worker.qualify",return_value=result) as qualify:
            data=peer.quote_reader(WORKER)()
            fixture.assert_called_once_with(WORKER)
            self.assertEqual(qualify.call_args.kwargs["account"],None)
            self.assertEqual(qualify.call_args.args[0],rpc.return_value)
            self.assertNotIn("calldata",data)
            self.assertNotIn("SECRET",json.dumps(data))

    def test_v2_adapter_preserves_atomic_and_decimal(self):
        q=SimpleNamespace(block=1,anchor="0x"+"2"*64,timestamp=99,expires=110,amount=10**18,
                          buy=1234567,sell=1200000,buy_price=Decimal("1.234567"),
                          sell_price=Decimal("1.2"),reserve_base=20*10**18,reserve_quote=30000000)
        data=peer.normalize_v2(q,"BASE","QUOTE",18,6)
        self.assertEqual(data["buy_cost"],"1.234567")
        self.assertEqual(data["sell_revenue"],"1.200000")
        self.assertEqual(data["buy_price"],"1.234567")
        self.assertEqual(data["amount_atomic"],str(10**18))
        self.assertEqual(data["fee_bps"],30)

    def test_failure_to_publish_is_not_silently_ignored(self):
        with TemporaryDirectory() as d, patch("peer_worker.publish",side_effect=OSError):
            with self.assertRaises(OSError):
                peer.run(WORKER,Path(d),Event(),read=Mock())
