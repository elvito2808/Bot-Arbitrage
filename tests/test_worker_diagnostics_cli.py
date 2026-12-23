"""Offline coverage for the read-only, non-Metis diagnostics CLI."""
from contextlib import redirect_stdout
from io import StringIO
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
        with patch("metis_cli.Path") as installed, \
                patch("metis_cli.import_module") as imported, \
                patch("builtins.input", side_effect=["6", "0"]):
            installed.return_value.is_file.return_value = False
            metis_cli.menu()
            imported.assert_called_once_with("worker_diagnostics")
            imported.return_value.menu.assert_called_once_with()


    def test_installed_owner_menu_exposes_diagnostics_without_start(self):
        import owner_cli
        with patch("os.geteuid", return_value=0), \
                patch("builtins.input", side_effect=["11", "0"]), \
                patch("worker_diagnostics.menu") as diagnostic, \
                patch("owner_cli.action") as service:
            owner_cli.menu()
            diagnostic.assert_called_once_with()
            service.assert_not_called()

if __name__ == "__main__":
    unittest.main()
