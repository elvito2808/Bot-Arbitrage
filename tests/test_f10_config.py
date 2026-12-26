import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "f10_config", Path(__file__).resolve().parents[1] / "deploy/f10_config.py")
config = importlib.util.module_from_spec(spec)
spec.loader.exec_module(config)
RANGES = "\n".join(f"104.{i}.0.0/16" for i in range(10, 20))
KEY = "a" * 64


class PublicProxyTests(unittest.TestCase):
    def test_scoped_ipv4_origin_firewall(self):
        files = config.render(RANGES, KEY)
        nft = files["firewall.nft"]
        self.assertIn("policy accept;", nft)
        self.assertIn('iifname "lo" tcp dport 8443 accept', nft)
        self.assertIn("ip saddr @cf4 tcp dport 8443 accept", nft)
        self.assertIn("tcp dport 8443 drop", nft)
        self.assertNotIn("flush ruleset", nft)
        self.assertNotIn("dport 443", nft)
        for network in RANGES.splitlines():
            self.assertIn(network, nft)
            self.assertIn(f"set_real_ip_from {network};", files["nginx.conf"])

    def test_origin_key_fits_nginx_map_hash(self):
        files = config.render(RANGES, KEY)
        # 64 ASCII bytes plus nginx hash entry metadata exceed a 64-byte bucket.
        self.assertIn("http {\n    # The origin map", files["nginx.conf"])
        self.assertIn("    map_hash_bucket_size 128;", files["nginx.conf"])
        self.assertEqual(len(KEY), 64)
        self.assertEqual(files["origin.map"], f'"{KEY}" 1;\n')

    def test_authentication_and_tls(self):
        files = config.render(RANGES, KEY)
        nginx = files["nginx.conf"]
        for directive in (
            'if ($origin_ok = 0) { return 403; }',
            "ssl_reject_handshake on;", "proxy_ssl_verify on;",
            "proxy_ssl_name bot.elvito.site;",
            "proxy_pass https://127.0.0.1:8765;",
            "real_ip_header CF-Connecting-IP;",
            'proxy_set_header X-Bot-Origin-Verify "";',
            "access_log off;", "limit_req_status 429;",
            "auth/(login|reauth)", "client_max_body_size 8k;",
        ):
            self.assertIn(directive, nginx)
        self.assertNotIn("auth_basic", nginx)
        self.assertNotIn(KEY, nginx)
        self.assertEqual(files["origin.map"], f'"{KEY}" 1;\n')

    def test_reject_unsafe_ranges_and_key(self):
        for ranges in ("", "0.0.0.0/0", RANGES + "\n10.0.0.0/16",
                       RANGES + "\n104.10.0.0/16", RANGES + "\n}"):
            with self.subTest(ranges=ranges), self.assertRaises(ValueError):
                config.render(ranges, KEY)
        with self.assertRaises(ValueError):
            config.render(RANGES, 'a"; malicious')

if __name__ == "__main__":
    unittest.main()
