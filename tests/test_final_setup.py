"""Owner setup acceptance using temporary trees, mock providers and no host operations."""
from contextlib import ExitStack, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Timer
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch, call

from deploy import install
from dex.netswap import cli
from dex.netswap.normal import account_files, execution_history
from lock_fixture import isolated_lock
import metis_cli
import metis_service
import metis_telegram
import notify_events
import owner_cli as owner
import service_setup as setup
from test_netswap import KEY, WALLET

PROFILE = dict(key=KEY.hex(), uid="123", kucoin=dict(key="fixture-key", secret="fixture-secret",
                                                   passphrase="fixture-passphrase"))
TG = dict(token="123:fixture", user="17", chat="17")


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(TemporaryDirectory()))
        self.bot = self.root/"etc/metis-bot"
        self.tg = self.root/"etc/metis-telegram"
        self.state = self.root/"var/lib/metis-bot"
        self.config = self.bot/"service.json"
        self.stack.enter_context(isolated_lock(self.root))
        # Legacy fixture must not consult the installed shared-mode profile.
        self.stack.enter_context(patch("shared_control.GENERAL_PATH",self.root/"absent-peer-config"/"general.json"))
        self.stack.enter_context(patch.object(notify_events,"GROUP_REQUEST",self.root/"group-request"))
        self.stack.enter_context(patch.object(notify_events,"RUNTIME",self.root/"notify-runtime"))
        self.stack.enter_context(patch.multiple(cli, CONFIG=self.config, STATE=self.state))
        self.stack.enter_context(patch.multiple(owner, BOT=self.bot, TELEGRAM=self.tg, STATE=self.state))
        self.stack.enter_context(patch.object(install, "users"))
        self.stack.enter_context(patch("pwd.getpwnam", return_value=SimpleNamespace(pw_uid=os.getuid(),
                                                                                  pw_gid=os.getgid())))
        self.stack.enter_context(patch("os.chown"))
        self.stack.enter_context(patch("os.fchown"))
        self.calls = []
        self.stack.enter_context(patch.object(install, "run", side_effect=self.run_host))
        self.output = self.stack.enter_context(redirect_stdout(StringIO()))

    def run_host(self, *args):
        self.calls.append(args)
        if args[0] == "runuser":
            setup.provision(self.bot, self.state, fresh=args[-1] == "initialize")

    def test_clean_install_and_runtime_imports(self):
        install.install(self.root)
        self.assertEqual(cli.config(self.config)[0].mode, "Dry-Run")
        self.assertEqual(execution_history(self.bot/"journals.json").open(), [])
        self.assertFalse((self.state/"running").exists())
        self.assertFalse((self.bot/"approved-mode").exists())
        self.assertTrue(any("venv" in c for c in self.calls))
        self.assertTrue(any("pip" in c and "install" in c for c in self.calls))
        self.assertFalse(any(set(c) & {"start", "restart", "--now"} for c in self.calls))
        self.assertIn(("systemctl", "disable", "metis-bot.service"), self.calls)
        self.assertTrue(any("enable" in c and "metis-resume.service" in c for c in self.calls))
        for name in install.UNITS:
            self.assertTrue((self.root/"etc/systemd/system"/name).is_file())
        self.assertEqual(self.tg.stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.bot/"credentials").stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o640)
        subprocess.run([sys.executable, "-B", "-c",
                        "import owner_cli, metis_service, metis_telegram, metis_cli; "
                        "import worker_diagnostics, tools.check_quickswap, tools.check_ubeswap; "
                        "import dex.mmfinance.worker, dex.quickswap.client, dex.ubeswap.client"],
                       cwd=self.root/"opt/metis-bot", check=True)

    def test_reinstall_preserves_state_and_secrets(self):
        install.install(self.root)
        cli.edit(self.config, "amount", "40")
        setup.save(self.bot/"credentials/profile", json.dumps(PROFILE))
        setup.save(self.tg/"profile", json.dumps(TG))
        setup.running(self.state, True)
        setup.save(self.bot/"approved-mode", "Dry-Run")
        setup.save(self.root/"var/lib/metis-telegram/state.sqlite", "fixture")
        def snapshot():
            return {p: p.read_bytes() for folder in (self.bot, self.tg, self.root/"var/lib")
                    for p in folder.rglob("*") if p.is_file()}
        before = snapshot()
        install.install(self.root)
        self.assertEqual(snapshot(), before)
        self.assertEqual([c[-1] for c in self.calls if c[0] == "runuser"], ["initialize", "verify"])

    def test_missing_history_never_reinitialized(self):
        install.install(self.root)
        journal = self.state/"kucoin.sqlite3"
        journal.rename(self.root/"moved")
        with self.assertRaises(ValueError):
            install.install(self.root)
        self.assertFalse(journal.exists())
        (self.bot/"journals.json").rename(self.root/"manifest")
        with self.assertRaises(SystemExit):
            install.install(self.root)

    def test_installer_cli_only_after_success_interactive(self):
        with patch("os.geteuid", return_value=0), patch.object(install, "prerequisites"), patch.object(install, "install") as deploy, \
                patch("pathlib.Path.open"), patch("fcntl.flock"), patch("os.execl") as launch, \
                patch("sys.stdin.isatty", return_value=True), patch("sys.stdout.isatty", return_value=True):
            install.main()
            launch.assert_called_once_with("/usr/local/bin/metis-bot", "metis-bot")
            deploy.side_effect = RuntimeError
            with self.assertRaises(RuntimeError):
                install.main()
            self.assertEqual(launch.call_count, 1)

    def test_dedicated_nonlogin_accounts(self):
        self.stack.close()
        with patch("pwd.getpwnam", side_effect=[KeyError(), SimpleNamespace(pw_uid=5, pw_gid=5, pw_shell="/bin/false"),
                   KeyError(), SimpleNamespace(pw_uid=6, pw_gid=6, pw_shell="/bin/false"),
                   SimpleNamespace(pw_gid=5), SimpleNamespace(pw_gid=6)]), \
                patch("os.getgrouplist", side_effect=[[5], [6]]), patch.object(install, "run") as run:
            install.users()
            self.assertEqual(run.call_count, 2)
            for args in run.call_args_list:
                self.assertIn("--no-create-home", args.args)
                self.assertIn("/usr/sbin/nologin", args.args)

    def test_installed_menu_and_nested_dispatch(self):
        install.install(self.root)
        with patch.object(metis_cli, "INSTALLED_MARKER", self.bot/"installed"), patch("os.geteuid", return_value=0), \
                patch("builtins.input", return_value="0") as prompt:
            metis_cli.menu()
        for title in ("Select Mode", "Start", "Stop", "Restart", "Status", "Configuration",
                      "Balances", "Logs", "Telegram Settings", "Exit"):
            self.assertIn(title, prompt.call_args.args[0])
        with patch.object(owner, "action") as action, patch.object(owner, "select_mode") as select:
            cli.action("restart")
            cli.select_mode()
            action.assert_called_once_with("restart")
            select.assert_called_once()

    def test_mode_change_requires_verified_stop_and_new_start(self):
        install.install(self.root)
        setup.running(self.state, True)
        setup.save(self.bot/"approved-mode", "Dry-Run")
        with patch("builtins.input", side_effect=["2", "y"]), patch.object(cli, "service_state", return_value="active"), \
                patch.object(metis_telegram, "control", return_value="Blocked"):
            with self.assertRaises(setup.SetupError):
                owner.select_mode()
        self.assertEqual(cli.config(self.config)[0].mode, "Dry-Run")
        with patch("builtins.input", side_effect=["2", "y"]), patch.object(cli, "service_state",
                side_effect=["active", "inactive"]), patch.object(metis_telegram, "control", return_value="Stopped") as act:
            owner.select_mode()
            act.assert_called_once_with("stop_bot", request=owner.REQUEST)
        self.assertEqual(cli.config(self.config)[0].mode, "Normal")
        self.assertFalse((self.state/"running").exists())
        self.assertFalse((self.bot/"approved-mode").exists())

    def test_dry_first_start_and_reuse(self):
        install.install(self.root)
        with patch.object(cli, "service_state", return_value="inactive"), patch("subprocess.run") as system, \
                patch.object(metis_telegram, "control") as control, patch.object(owner, "trading_profile") as trading, \
                patch.object(owner, "getpass", side_effect=list(TG.values())) as hidden, \
                patch.object(metis_telegram, "api", side_effect=[{"is_bot": True}, {"type":"private", "id":17}]):
            owner.action("start")
            owner.action("start")
            self.assertEqual(hidden.call_count, 3)
            trading.assert_not_called()
            self.assertEqual(control.call_count, 2)
            self.assertNotIn(TG["token"], str(system.call_args_list))
        self.assertEqual((self.tg/"profile").stat().st_mode & 0o777, 0o600)
        self.assertEqual((self.bot/"approved-mode").read_text().strip(), "Dry-Run")
        self.assertFalse(any((self.bot/"credentials").iterdir()))

    def test_first_normal_collects_and_reuses_all(self):
        install.install(self.root)
        cli.edit(self.config, "mode", "Normal", mode_change=True)
        values = [PROFILE["key"], *PROFILE["kucoin"].values(), PROFILE["uid"], *TG.values()]
        with patch.object(cli, "service_state", return_value="inactive"), patch("subprocess.run") as system, \
                patch.object(metis_telegram, "control"), patch.object(owner, "verify_exchange") as verify, \
                patch.object(owner, "verify_rpc"), patch.object(owner, "check_telegram"), \
                patch.object(owner, "getpass", side_effect=values) as hidden:
            owner.action("start")
            owner.action("start")
            self.assertEqual(verify.call_count, 2)
            self.assertEqual(hidden.call_count, 8)
            for value in (PROFILE["key"], *PROFILE["kucoin"].values(), TG["token"]):
                self.assertNotIn(value, self.output.getvalue()+str(system.call_args_list))
        uid, keys, _ = account_files(self.bot/"credentials", WALLET)
        self.assertEqual((uid, keys.key), ("123", "fixture-key"))
        self.assertEqual((self.bot/"credentials/profile").stat().st_mode & 0o777, 0o600)

    def test_correction_atomicity_and_no_echo(self):
        install.install(self.root)
        path = self.tg/"profile"
        setup.save(path, "old")
        with patch.object(owner, "getpass", side_effect=["bad", "17", "17", *TG.values()]), \
                patch("builtins.input", return_value="y"), patch.object(metis_telegram, "api",
                side_effect=[{"is_bot": True}, {"type":"private","id":17}]):
            owner.collect(path, owner.telegram_profile, owner.check_telegram, replace=True)
        self.assertEqual(json.loads(path.read_text()), TG)
        self.assertNotIn("bad", self.output.getvalue())
        with patch("os.replace", side_effect=OSError):
            with self.assertRaises(OSError):
                setup.save(path, "invalid")
        self.assertEqual(json.loads(path.read_text()), TG)
        self.assertEqual(list(self.tg.iterdir()), [path])

    def test_read_only_identity_and_permission_checks(self):
        _, uid, cred, _ = setup.account(PROFILE)
        with patch.object(setup, "ClassicRest") as rest:
            request = rest.return_value.request
            request.side_effect = [{"uid":123, "permission":"General,Spot"}, [],
                                   {"uid":4, "permission":"Spot"}, {"uid":123, "permission":"General"},
                                   RuntimeError("private-key")]
            setup.verify_exchange(uid, cred)
            self.assertEqual(request.call_args_list, [call("identity"), call("balances")])
            for _ in range(3):
                with self.assertRaises(setup.SetupError) as error:
                    setup.verify_exchange(uid, cred)
                self.assertNotIn("private-key", str(error.exception))
        for change in (dict(key="invalid"), dict(uid="0"), dict(kucoin={})):
            with self.assertRaises(setup.SetupError):
                setup.account(PROFILE | change)

    def test_telegram_wrong_owner_and_chat(self):
        with patch.object(metis_telegram, "api", side_effect=[{"is_bot": True}, {"type":"group","id":17}]) as api:
            with self.assertRaises(setup.SetupError):
                owner.check_telegram(TG | dict(user="18"))
            api.assert_not_called()
            with self.assertRaises(setup.SetupError):
                owner.check_telegram(TG)
            self.assertEqual([c.args[1] for c in api.call_args_list], ["getMe", "getChat"])

    def test_drain_stop_restart_reboot(self):
        install.install(self.root)
        request = self.root/"request"
        with patch.dict(os.environ, METIS_MANAGED="1", INVOCATION_ID="id"), patch.object(setup, "STATE", self.state), \
                patch.object(notify_events, "RUNTIME", self.root), patch.object(notify_events, "_mode", "Normal"), patch.object(notify_events, "_restart", False):
            for action in ("restart_bot", "stop_bot"):
                setup.running(self.state, True)
                stop = Event()
                request.write_text(f"id {action} {time.time()+30}")
                self.assertTrue(notify_events.drain(stop, blocked=True))
                self.assertTrue((self.state/"running").exists())
                self.assertFalse(stop.is_set())
                self.assertTrue(notify_events.drain(stop))
                self.assertEqual((self.state/"running").exists(), action == "restart_bot")
        unit = (self.root/"etc/systemd/system/metis-resume.service").read_text()
        self.assertIn("ConditionPathExists=/var/lib/metis-bot/running", unit)
        self.assertIn("ConditionPathExists=/etc/metis-bot/approved-mode", unit)

    def test_managed_paper_pipeline_without_private_reads(self):
        from test_metis_service import MissionTest
        case = MissionTest()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.config.write_text('{"mode":"Dry-Run","retry_interval":1}')
        case.config.with_name("balances.json").write_text(json.dumps(case.balances))
        watchdog = Timer(5, case.stop.set)
        self.addCleanup(watchdog.cancel)
        watchdog.start()
        def finish(*args, **kwargs):
            case.stop.set()
            return "blocked"
        with patch.dict(os.environ, METIS_MANAGED="1"), patch.object(metis_service, "_market", return_value=case.market) as market, \
                patch.object(metis_service, "_metis_worker", return_value=case.worker), \
                patch.object(metis_service, "worker_logging", return_value=(Mock(), Mock())), \
                patch.object(metis_service.PaperLedger, "trade", side_effect=finish) as trade, \
                patch.object(case.market, "balances", side_effect=AssertionError):
            with self.assertRaises(FileNotFoundError):
                metis_service.serve(case.config, case.root, case.stop)
            case.config.with_name("approved-mode").write_text("Dry-Run")
            metis_service.serve(case.config, case.root, case.stop)
            market.assert_called_once_with(False)
            trade.assert_called_once()
            self.assertTrue((case.root/"running").exists())

    def test_pending_requires_original_accounts(self):
        journal = Mock()
        assets = [dict(venue="NETSWAP", account=WALLET), dict(venue="KUCOIN", account="123")]
        journal.open.return_value = [dict(resources=json.dumps(assets))]
        setup.check_recovery(journal, WALLET, "123")
        for wallet, uid in ((WALLET, "456"), ("0x"+"1"*40, "123")):
            with self.assertRaises(setup.SetupError):
                setup.check_recovery(journal, wallet, uid)
        journal.open.return_value = [dict(resources="[]")]
        with self.assertRaises(setup.SetupError):
            setup.check_recovery(journal, WALLET, "123")

    def test_telegram_rotation_keeps_replay_history(self):
        store = metis_telegram.Store(self.root/"tg.db")
        self.addCleanup(store.db.close)
        metis_telegram.bind_owner(store, "11:hidden", 17, 17)
        store.put("offset", 99)
        store.put("message", 123)
        store.put("confirm", ["fixture", "restart_bot", 100])
        metis_telegram.bind_owner(store, "22:other", 17, 17)
        self.assertIsNone(store.get("confirm"))
        self.assertEqual(store.get("offset"), 0)
        metis_telegram.bind_owner(store, "11:rotated", 17, 17)
        self.assertEqual((store.get("offset"), store.get("message")), (99, 123))
        self.assertNotIn("hidden", str(list(store.db.iterdump())))

    def test_managed_normal_rechecks_before_market_or_signer(self):
        install.install(self.root)
        cli.edit(self.config, "mode", "Normal", mode_change=True)
        setup.save(self.bot/"approved-mode", "Normal")
        setup.save(self.root/"account_profile", json.dumps(PROFILE))
        with patch.dict(os.environ, METIS_MANAGED="1", CREDENTIALS_DIRECTORY=str(self.root)), \
                patch.object(setup, "verify_exchange", side_effect=setup.SetupError("Invalid UID")), \
                patch.object(metis_service, "_market") as market, \
                patch.object(metis_service, "_metis_worker", return_value=SimpleNamespace(wallet=WALLET)), \
                patch("logging_utils.worker_logging", return_value=(Mock(), Mock())):
            with self.assertRaisesRegex(ValueError, "Invalid UID"):
                metis_service.serve(self.config, self.state, Event(), ownership=lambda: True)
            market.assert_not_called()
            self.assertEqual(os.environ["METIS_ACCOUNT_ADDRESS"].lower(), WALLET.lower())

    def test_credential_rotation_no_telegram_dependency(self):
        install.install(self.root)
        cli.edit(self.config, "mode", "Normal", mode_change=True)
        setup.save(self.tg/"profile", json.dumps(TG))
        with patch.object(cli, "service_state", return_value="inactive"), patch.object(owner, "verify_rpc"), \
                patch.object(owner, "verify_exchange"), patch.object(owner, "trading_profile", return_value=PROFILE), \
                patch.object(metis_telegram, "api", side_effect=AssertionError), patch.object(metis_telegram, "control") as ctl:
            owner.credentials()
            self.assertFalse((self.bot/"approved-mode").exists())
            ctl.assert_not_called()
            owner.action("start")
            ctl.assert_called_once_with("start_bot", request=owner.REQUEST)

    def test_no_insecure_terminal_fallback(self):
        import warnings
        def fallback(_):
            warnings.warn("No echo protection", owner.GetPassWarning)
            self.fail("would continue to unprotected read")
        with patch.object(owner, "getpass", side_effect=fallback):
            with self.assertRaises(setup.SetupError):
                owner.secret("Test")

    def test_paper_edit_preserves_inventory_and_validates(self):
        install.install(self.root)
        path = self.bot/"balances.json"
        with patch.object(cli, "service_state", return_value="inactive"), \
                patch("builtins.input", side_effect=["y", "10", "50", "", "60", "30"]):
            owner.balances()
        saved = path.read_bytes()
        self.assertEqual(json.loads(saved)["NetSwap"]["METIS"], "10")
        with patch.object(cli, "service_state", return_value="inactive"), \
                patch("builtins.input", side_effect=["y", "-1", "", "", "", ""]):
            with self.assertRaises(ValueError):
                owner.balances()
        self.assertEqual(path.read_bytes(), saved)
        self.assertFalse((self.state/"paper.sqlite3").exists())

    def test_cli_active_operations_use_cooperative_control(self):
        install.install(self.root)
        with patch.object(cli, "service_state", return_value="active"), patch.object(metis_telegram, "control") as ctl:
            owner.action("restart")
            owner.action("stop")
            self.assertEqual(ctl.call_args_list, [call("restart_bot", request=owner.REQUEST),
                                                 call("stop_bot", request=owner.REQUEST)])
            with self.assertRaises(setup.SetupError):
                owner.action("arbitrary")

    def test_installer_ubuntu_prerequisites_and_active_refusal(self):
        with patch("os.geteuid", return_value=0), patch.object(Path, "is_dir", return_value=True), \
                patch.object(Path, "read_text", return_value="ID=ubuntu\n"), patch("subprocess.run") as query:
            query.return_value.stdout = "active"
            with self.assertRaises(SystemExit):
                install.prerequisites()
            self.assertFalse(self.calls)
            query.return_value.stdout = "inactive"
            install.prerequisites()
            self.assertIn(("apt-get", "update"), self.calls)
            self.assertTrue(any("python3-venv" in c and "polkitd" in c for c in self.calls))

    def test_managed_start_rejects_stale_mode_and_missing_bundle(self):
        install.install(self.root)
        cli.edit(self.config, "mode", "Normal", mode_change=True)
        with patch.dict(os.environ, METIS_MANAGED="1", CREDENTIALS_DIRECTORY=str(self.root)), \
                patch.object(metis_service, "serve_normal") as run:
            setup.save(self.bot/"approved-mode", "Dry-Run")
            with self.assertRaisesRegex(ValueError, "Explicit CLI Start"):
                metis_service.serve(self.config, self.state, Event(), ownership=lambda: True)
            setup.save(self.bot/"approved-mode", "Normal")
            with self.assertRaisesRegex(ValueError, "Missing managed"):
                metis_service.serve(self.config, self.state, Event(), ownership=lambda: True)
            run.assert_not_called()
            self.assertFalse((self.state/"running").exists())

    def test_failed_checks_do_not_arm_normal(self):
        install.install(self.root)
        cli.edit(self.config, "mode", "Normal", mode_change=True)
        with patch.object(cli, "service_state", return_value="inactive"), patch.object(owner, "verify_rpc"), \
                patch.object(owner, "verify_exchange", side_effect=setup.SetupError("Invalid UID")), \
                patch.object(owner, "trading_profile", return_value=PROFILE), patch("builtins.input", return_value="n"), \
                patch.object(metis_telegram, "control") as ctl:
            with self.assertRaises(setup.SetupError):
                owner.action("start")
            ctl.assert_not_called()
        self.assertFalse((self.bot/"approved-mode").exists())
        self.assertFalse((self.bot/"credentials/profile").exists())
        self.assertNotIn(PROFILE["key"], self.output.getvalue())
