import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from eth_utils import keccak
from rpc import RpcError
from dex.netswap.normal import MetisPort, owner_granted


class NormalEvidenceTests(unittest.TestCase):
    def test_separate_owner_grant_binds_time_config_wallet_and_uid(self):
        with TemporaryDirectory() as directory:
            config = Path(directory, "service.json")
            config.write_text('{"mode":"Normal"}')
            grant = config.with_name("owner-grant")
            grant.write_text(json.dumps(dict(mission="METIS-OWNER-SIMPLIFY-001", authorize_normal=True, chain=1088,
                                expires_unix=200, wallet="0xabc", kucoin_uid="123",
                                config_sha256=sha256(config.read_bytes()).hexdigest())))
            with patch("dex.netswap.normal.GRANT", grant), patch("dex.netswap.normal.time", return_value=100):
                self.assertTrue(owner_granted(config, "0xABC", "123"))
                self.assertFalse(owner_granted(config, "0xDEF", "123"))
                self.assertFalse(owner_granted(config, "0xABC", "456"))
                with patch("dex.netswap.normal.time", return_value=200):
                    self.assertFalse(owner_granted(config, "0xABC", "123"))
                config.write_text('{"mode":"Dry-Run"}')
                self.assertFalse(owner_granted(config, "0xABC", "123"))

    def test_rpc_boundary_and_unknown_settlement(self):
        dex, writer = Mock(), Mock()
        port = MetisPort(dex, lambda: False, writer)
        with self.assertRaises(RpcError):
            port.submit(b"offline")
        writer.make_request.assert_not_called()
        port.authorized = lambda: True
        payload = b"synthetic unsigned bytes for mock transport only"
        identity = "0x" + keccak(payload).hex()
        writer.make_request.side_effect = [{"result":"0x440"}, {"result":identity}]
        self.assertEqual(port.submit(payload), identity)
        dex.finalized_transaction.return_value = None
        self.assertIsNone(port.receipt(identity, 2))

    def test_direct_pair_event_and_revert(self):
        from dex.netswap.config import M_USDT, M_USDC, METIS, PAIR, USDC_PAIR
        for token, pair in ((M_USDT, PAIR), (M_USDC, USDC_PAIR)):
            dex = Mock(stable_token=token)
            port = MetisPort(dex, lambda: False, Mock())
            obs = dex.finalized_transaction.return_value
            obs.block_hash = "block"
            obs.network_fee, obs.separate_l1_fee = 27, 7
            topic = "0x" + keccak(text="Swap(address,uint256,uint256,uint256,uint256,address)").hex()
            amounts = (0, 100, 50, 0) if METIS < token else (100, 0, 0, 50)
            log = dict(address=pair, topics=[topic], data="0x"+"".join(f"{n:064x}" for n in amounts))
            dex.rpc.return_value = dict(transactionHash="tx", blockHash="block", logs=[log])
            record = port.receipt("tx", 2)
            self.assertEqual((record.native_principal, record.stable_principal), (50, 100))
            log["removed"] = True
            self.assertIsNone(port.receipt("tx", 2))
            obs.succeeded = False
            self.assertEqual(port.receipt("tx", 2).native_principal, 0)
