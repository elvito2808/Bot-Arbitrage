"""Boot resume must not create permission to run or race local controls."""
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch, Mock

from dex.netswap import cli
import metis_resume
import service_setup


class ResumeTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.bot = self.root/"etc"
        self.state = self.root/"state"
        self.bot.mkdir()
        self.state.mkdir()
        # This legacy boot fixture has no shared selection.
        selected=patch("shared_control.GENERAL_PATH",self.root/"absent-peer-config"/"general.json")
        selected.start()
        self.addCleanup(selected.stop)
        for target, attribute, value in (
            (service_setup, "BOT", self.bot), (service_setup, "STATE", self.state),
            (metis_resume, "lifecycle_lock", Mock(return_value=nullcontext())),
            (cli, "config", Mock(return_value=(Mock(mode="Dry-Run"),))),
            (cli, "service_state", Mock(side_effect=["inactive", "active"])),
            (metis_resume.subprocess, "run", Mock()),
        ):
            p = patch.object(target,attribute,value)
            p.start()
            self.addCleanup(p.stop)

    def arm(self, mode="Dry-Run"):
        (self.state/"running").touch()
        (self.bot/"approved-mode").write_text(mode)

    def test_requires_existing_matching_intent(self):
        self.assertFalse(metis_resume.resume())
        self.arm("Normal")
        self.assertFalse(metis_resume.resume())
        metis_resume.subprocess.run.assert_not_called()

    def test_fixed_command_preserving_previous_approval(self):
        for mode in ("Dry-Run", "Normal"):
            self.arm(mode)
            cli.config.return_value = (Mock(mode=mode),)
            cli.service_state.side_effect = ["inactive", "active"]
            self.assertTrue(metis_resume.resume())
            self.assertEqual((self.bot/"approved-mode").read_text(), mode)
        self.assertEqual(metis_resume.subprocess.run.call_count, 2)
        self.assertEqual(metis_resume.subprocess.run.call_args.args[0],
                         ["/usr/bin/systemctl","--no-ask-password","start","metis-bot.service"])

    def test_busy_or_transition_no_command(self):
        self.arm()
        cli.service_state.side_effect = ["activating"]
        self.assertFalse(metis_resume.resume())
        metis_resume.lifecycle_lock.side_effect = BlockingIOError
        with self.assertRaises(BlockingIOError):
            metis_resume.resume()
        metis_resume.subprocess.run.assert_not_called()
