import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from eth_utils import keccak
from dex.saucerswap.rpc import RpcError
from metis_normal import MetisPort, owner_granted


class NormalEvidenceTests(unittest.TestCase):
    def test_separate_owner_grant_binds_time_config_wallet_and_uid(self):
        with TemporaryDirectory() as directory:
            config = Path(directory, "service.json")
            config.write_text('{"mode":"Normal"}')
            grant = config.with_name("owner-grant")
            grant.write_text(json.dumps(dict(mission="METIS-NORMAL-READY-001", authorize_normal=True, chain=1088,
                                expires_unix=200, wallet="0xabc", kucoin_uid="123",
                                config_sha256=sha256(config.read_bytes()).hexdigest())))
            with patch("metis_normal.GRANT", grant), patch("metis_normal.time", return_value=100):
                self.assertTrue(owner_granted(config, "0xABC", "123"))
                self.assertFalse(owner_granted(config, "0xDEF", "123"))
                self.assertFalse(owner_granted(config, "0xABC", "456"))
                with patch("metis_normal.time", return_value=200):
                    self.assertFalse(owner_granted(config, "0xABC", "123"))
                config.write_text('{"mode":"Dry-Run"}')
                self.assertFalse(owner_granted(config, "0xABC", "123"))

    def test_rpc_boundary_and_unknown_settlement(self):
        dex, site, writer = Mock(), Mock(), Mock()
        port = MetisPort(dex, site, lambda: False, writer)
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
        site.attributed_principal.assert_not_called()
        site.fee_enforceable.return_value = False
        with self.assertRaisesRegex(RpcError, "fee evidence"):
            port.estimate(Mock(), "wallet", 7, Mock())

    def test_signed_observation_binds_account_permissions_freshness_and_deployment(self):
        import base64
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from metis_evidence import VerifiedSite
        from dex.netswap import Deployment
        from dex.netswap.config import PAIR

        digest = "0x" + "12" * 32
        deployment = Deployment(PAIR, digest, digest, digest, digest, digest)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            key = Ed25519PrivateKey.generate()
            (root / "evidence-ed25519.pub").write_bytes(key.public_key().public_bytes_raw())
            (root / "kucoin-uid").write_text("123")
            (root / "kucoin-order").write_text(json.dumps(dict(key="write", secret="test", passphrase="x")))
            market = Mock()
            market.rest.credentials.key = "read"
            with patch.object(VerifiedSite, "credentials", root), patch.object(VerifiedSite, "feed", root / "feed"):
                site = VerifiedSite(Mock(deployment=deployment), "wallet", market)
                data = dict(observed_unix=100, expires_unix=110, wallet="wallet", uid="123", chain=1088,
                            deployment=vars(deployment), read_key_sha256=site.read_key, order_key_sha256=site.write_key,
                            audit=dict(complete=True, wallet_nonce=True, classic_spot=True, order_permission=True,
                                       no_transfer_permission=True))
                def emit():
                    raw = json.dumps(data).encode()
                    site.feed.write_text(json.dumps(dict(payload=base64.b64encode(raw).decode(),
                                                   signature=base64.b64encode(key.sign(raw)).decode())))
                emit()
                with patch("metis_evidence.time", return_value=105):
                    self.assertTrue(site.account_audit())
                    data["wallet"] = "other"
                    emit()
                    with self.assertRaises(ValueError):
                        site.account_audit()
                    data["wallet"] = "wallet"
                    emit()
                    with patch("metis_evidence.time", return_value=111), self.assertRaises(ValueError):
                        site.account_audit()
                    envelope = json.loads(site.feed.read_text())
                    envelope["signature"] = base64.b64encode(bytes(64)).decode()
                    site.feed.write_text(json.dumps(envelope))
                    with self.assertRaises(ValueError):
                        site.account_audit()
