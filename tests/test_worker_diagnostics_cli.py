"""Offline coverage for the read-only, non-Metis diagnostics CLI."""
from contextlib import redirect_stdout
from io import StringIO
from importlib import import_module
from unittest.mock import patch, Mock
import unittest

import worker_diagnostics as diag
import metis_cli


class WorkerDiagnosticsTests(unittest.TestCase):
    def test_submenu_selects_only_requested_worker(self):
        for choice, name in (("1", "MMFinance"), ("2", "QuickSwap"), ("3", "Ubeswap")):
            with self.subTest(name=name), patch("builtins.input", side_effect=[choice, "0"]), \
                    patch.object(diag, "check", return_value=0) as checked:
                diag.menu()
                checked.assert_called_once_with(name)

    def test_mmfinance_has_no_account_and_returns_quote(self):
        result = {"status": "diagnostic_quote", "buy_price": "1.5"}
        with patch("dex.mmfinance.worker.qualify", return_value=result) as qualify, \
                patch("rpc.ReadOnlyRpc", return_value=Mock()), \
                redirect_stdout(StringIO()) as output:
            self.assertEqual(diag.check("MMFinance"), 0)
            self.assertIn("diagnostic_quote", output.getvalue())
            self.assertEqual(qualify.call_args.kwargs["account"], None)

    def test_other_checks_delegate_to_existing_readonly_entrypoints(self):
        for name in ("QuickSwap", "Ubeswap"):
            with self.subTest(name=name), patch("worker_diagnostics.import_module") as imported:
                imported.return_value.main.return_value = 0
                self.assertEqual(diag.check(name), 0)
                imported.assert_called_once_with(diag.CHECKS[name])
                imported.return_value.main.assert_called_once_with()

    def test_failure_never_returns_a_price_or_raises(self):
        with patch("worker_diagnostics.import_module", side_effect=RuntimeError("provider")) as imported, \
                redirect_stdout(StringIO()) as output:
            self.assertEqual(diag.check("QuickSwap"), 1)
            self.assertIn("No quote available", output.getvalue())
            self.assertNotIn("provider", output.getvalue())
            imported.assert_called_once()

    def test_standalone_cli_exposes_diagnostic_submenu_without_service_commands(self):
        with patch.object(metis_cli, "INSTALLED_MARKER") as installed, \
                patch("metis_cli.import_module") as imported, \
                patch("builtins.input", side_effect=["6", "0"]):
            installed.is_file.return_value = False
            metis_cli.menu()
            imported.assert_called_once_with("worker_diagnostics")
            imported.return_value.menu.assert_called_once_with()


    def test_installed_owner_menu_exposes_worker_console_without_start(self):
        with patch.object(metis_cli, "INSTALLED_MARKER") as installed, \
                patch("os.geteuid", return_value=0), \
                patch("builtins.input", side_effect=["5","2","7","0","0","9"]), \
                patch("operator_menu.console") as console, \
                patch("owner_cli.action") as service:
            installed.is_file.return_value = True
            metis_cli.menu()
            console.assert_called_once_with("polygon_quickswap_v2","console")
            service.assert_not_called()

    def test_peer_menu_and_diagnostics_have_distinct_choices(self):
        peer, diagnostic = Mock(), Mock()
        entries = {"NetSwap": "dex.netswap.cli", "Fixture": "test_peer"}
        with patch.object(metis_cli, "INSTALLED_MARKER") as installed, \
                patch.dict(metis_cli.DEXES, entries, clear=True), \
                patch.object(metis_cli, "import_module", side_effect={
                    "test_peer": peer, metis_cli.DIAGNOSTICS: diagnostic
                }.__getitem__) as imported, \
                patch("builtins.input", side_effect=["6", "7", "0"]) as prompt:
            installed.is_file.return_value = False
            metis_cli.menu()
        self.assertIn("6. Fixture", prompt.call_args.args[0])
        self.assertIn("7. Read-only DEX diagnostics", prompt.call_args.args[0])
        self.assertEqual(imported.call_count, 2)
        peer.menu.assert_called_once_with()
        diagnostic.menu.assert_called_once_with()
        peer.action.assert_not_called()

    def test_installed_status_does_not_load_cross_dex_diagnostics(self):
        with patch.object(metis_cli, "INSTALLED_MARKER") as installed, \
                patch("os.geteuid", return_value=0), \
                patch("builtins.input", side_effect=["4","9"]), \
                patch("operator_menu.global_action") as action, \
                patch.object(metis_cli, "import_module", wraps=import_module) as imported:
            installed.is_file.return_value = True
            metis_cli.menu()
        action.assert_called_once_with("status")
        imported.assert_called_once_with("operator_menu")


if __name__ == "__main__":
    unittest.main()
