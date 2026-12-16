import unittest
from unittest.mock import Mock

from eth_utils import keccak
from rpc import RpcError
from dex.netswap.normal import MetisPort


class NormalEvidenceTests(unittest.TestCase):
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
            dex = Mock(stable_token=token, pair=pair)
            port = MetisPort(dex, lambda: False, Mock())
            obs = dex.finalized_transaction.return_value
            obs.block_hash = "block"
            obs.network_fee, obs.separate_l1_fee = 27, 7
            topic = "0x" + keccak(text="Swap(address,uint256,uint256,uint256,uint256,address)").hex()
            amounts = (0, 100, 50, 0) if METIS < token else (100, 0, 0, 50)
            log = dict(address=pair, topics=[topic, "0x" + "00"*32, "0x" + "00"*32],
                       logIndex=0, transactionIndex=0, transactionHash="tx", blockNumber=1, blockHash="block",
                       data="0x"+"".join(f"{n:064x}" for n in amounts))
            obs.logs = (log,)
            record = port.receipt("tx", 2)
            self.assertEqual((record.native_principal, record.stable_principal), (50, 100))
            log["removed"] = True
            self.assertIsNone(port.receipt("tx", 2))
            obs.succeeded = False
            self.assertEqual(port.receipt("tx", 2).native_principal, 0)
