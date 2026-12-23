"""Exercise both operator menus without a systemd connection."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import call, patch

import metis_cli
from dex.netswap import cli


class StatusTests(unittest.TestCase):
    def run_menu(self, nested, state, error=False):
        query = ["systemctl", "show", "-p", "ActiveState", "--value", cli.UNIT]
        response = subprocess.CompletedProcess(query, 0, stdout=state + "\n")
        results = [subprocess.CalledProcessError(1, query)] if error else [response]
        if nested:
            results = [response, *results, response]
        output = StringIO()
        with TemporaryDirectory() as root:
            config = Path(root) / "service.json"
            original = '{"mode":"Dry-Run","usdc":{}}'
            config.write_text(original)
            with patch.multiple(cli, CONFIG=config, STATE=Path(root)), redirect_stdout(output), \
                    patch.object(metis_cli, "INSTALLED_MARKER", config.with_name("installed")), \
                    patch("builtins.input", side_effect=["5", "4", "0", "0"] if nested else ["4", "0"]), \
                    patch("subprocess.run", side_effect=results) as run:
                metis_cli.menu()
            self.assertEqual(config.read_text(), original)
            self.assertEqual(list(Path(root).iterdir()), [config])
            self.assertEqual(run.call_args_list, [call(query, capture_output=True, text=True, check=True)] * len(results))
        return output.getvalue()

    def test_both_status_choices_only_read_active_state(self):
        for state, label in (("active", "Running"), ("inactive", "Stopped"), ("failed", "Failed"),
                             ("activating", "Starting"), ("deactivating", "Stopping"), ("maintenance", "Unknown")):
            for nested in (True, False):
                with self.subTest(state=state, nested=nested):
                    self.assertEqual(self.run_menu(nested, state), f"NetSwap Status: {label}\n")

    def test_systemctl_failure_is_an_error_in_both_menus(self):
        for nested in (True, False):
            self.assertEqual(self.run_menu(nested, "active", error=True), "System command failed. Exit code 1\n")
