import json
from pathlib import Path
import tempfile
import unittest

from tools.trial_preflight import verify_trial_mode


class TrialPreflightTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.bot = Path(temporary.name)
        self.config = self.bot / "service.json"
        self.config.write_text(json.dumps({"mode": "Dry-Run"}))
        self.marker = self.bot / "approved-mode"

    def test_disarmed_trial_allowed_without_creating_approval(self):
        verify_trial_mode(self.bot)
        self.assertFalse(self.marker.exists())

    def test_existing_dry_run_approval_allowed_but_unchanged(self):
        self.marker.write_text("Dry-Run\n")
        verify_trial_mode(self.bot)
        self.assertEqual(self.marker.read_text(), "Dry-Run\n")

    def test_normal_config_or_invalid_config_denied(self):
        for config in ('{"mode":"Normal"}', '{}', '[]', 'not json'):
            with self.subTest(config=config):
                self.config.write_text(config)
                with self.assertRaises(ValueError):
                    verify_trial_mode(self.bot)

    def test_conflicting_or_empty_approval_denied(self):
        for value in ("Normal", "", "unexpected"):
            with self.subTest(value=value):
                self.marker.write_text(value)
                with self.assertRaises(ValueError):
                    verify_trial_mode(self.bot)
                self.assertEqual(self.marker.read_text(), value)

    def test_dangling_approval_symlink_denied(self):
        self.marker.symlink_to(self.bot / "missing")
        with self.assertRaises(ValueError):
            verify_trial_mode(self.bot)
        self.assertTrue(self.marker.is_symlink())
