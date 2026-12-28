from contextlib import nullcontext
import io,json,os
from pathlib import Path
import sqlite3,tarfile,tempfile,unittest
from unittest.mock import Mock, patch
from maintenance_schema import empty,revision,STEPS,BRANCH
from maintenance_queue import Queue
from maintenance_vault import Vault
from release_manager import Releases,fingerprint,upstream,BUILD_CHECK,LEGACY_F08
from maintenance_admin import Admin
from tools.prepare_release import unpack
SHA_A="a"*40
SHA_B="b"*40
NOW=1800000000

def fixture_data(root):
    (root/"etc/metis-bot").mkdir(parents=True);(root/"var/lib/metis-bot").mkdir(parents=True)
    (root/"etc/metis-bot/service.json").write_text('{"mode":"Dry-Run"}')
    (root/"etc/metis-bot/journals.json").write_text(json.dumps({k:"/var/lib/metis-bot/"+k+".sqlite3" for k in ("netswap","kucoin")}))
    cred=root/"etc/metis-bot/credentials";cred.mkdir();(cred/"metis-signing-key").write_text("PRIVATE-FIXTURE")
    for k in ("netswap","kucoin","paper"):
        with sqlite3.connect(root/"var/lib/metis-bot"/(k+".sqlite3")) as db:
            db.execute("CREATE TABLE fixture(id INTEGER PRIMARY KEY, value TEXT)");db.execute("INSERT INTO fixture VALUES(1,'original')")
            if k=="paper":
                db.execute("CREATE TABLE paper_inventory(id INTEGER PRIMARY KEY, balances TEXT)")
                db.execute("INSERT INTO paper_inventory VALUES(1,?)",(json.dumps({"NetSwap":{"METIS":"1"},"KuCoin":{"USDT":"1"}}),))
        (root/"var/lib/metis-bot"/(k+".sqlite3")).chmod(0o600)
    (root/"var/lib/metis-bot/running").write_text("old boot intent")
def fixture_slot(root,v):
    p=root/"versions"/v
    for rel in ("bot/.venv/bin/python","web/.venv/bin/python","web/.web-venv/bin/python","web/tools/run_offline_tests.py","web/web/tests/run_offline.py","web/web/frontend/dist/index.html","web/web/frontend/package-lock.json","bot/metis_service.py","web/metis_service.py","bot/worker_broker.py","web/worker_broker.py"):
        f=p/rel;f.parent.mkdir(parents=True,exist_ok=True);f.write_text(Path(rel).name)
    (p/"bot/tools").mkdir();(p/"bot/tools/run_offline_tests.py").write_text("run_offline_tests.py")
    (p/"release.json").write_text(json.dumps({"sha":v,"branch":BRANCH}))
    return p

class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name)
        self.catalog=self.root/"catalog";self.catalog.mkdir(mode=0o700)
        self.vault_dir=self.root/"vault";self.vault_dir.mkdir(mode=0o700)
        self.data=self.root/"host";fixture_data(self.data)
        self.release_root=self.root/"releases";self.release_root.mkdir();fixture_slot(self.release_root,SHA_A);fixture_slot(self.release_root,SHA_B)
        self.queue=Queue(self.catalog,os.geteuid(),lambda:NOW)
        self.vault=Vault(self.vault_dir,self.data,os.geteuid(),lambda:NOW)
        self.run=Mock();self.releases=Releases(self.release_root,os.geteuid(),lambda:NOW,self.run,lambda:nullcontext(),lambda:None,state=self.data/"var/lib/metis-bot")
        self.admin=Admin(self.queue,self.vault,self.releases,lambda:nullcontext(),lambda:SHA_A,lambda:NOW)
    def request(self,op,v=None):
        return self.queue.dispatch(dict(action="maintenance_request",expected=revision(self.queue.read()),operation=op,target=v))
    def execute(self,op,v=None):
        j=self.request(op,v);self.assertEqual(j["result"],"success");return self.admin.execute(j["id"],j["id"])
    def test_requests_only_and_revision_cancel(self):
        c=self.queue.read();r=self.request("check");self.assertEqual(r["result"],"success");self.assertIsNone(self.queue.read()["upstream"])
        self.assertEqual(self.request("backup")["result"],"busy")
        self.assertEqual(self.queue.dispatch(dict(action="maintenance_cancel",expected=revision(c)))["result"],"denied")
        self.assertEqual(self.queue.dispatch(dict(action="maintenance_cancel",expected=revision(self.queue.read())))["result"],"success")
        with self.assertRaises(PermissionError):self.admin.execute(r["id"],r["id"])
        self.assertEqual(self.request("activate",SHA_A)["result"],"denied")
    def test_backup_recovery_preserves_live_and_never_exposes_secrets(self):
        self.assertEqual(self.execute("backup"),"success");b=self.queue.read()["backups"][0]
        self.assertNotIn("PRIVATE-FIXTURE",str(self.queue.read()))
        self.assertNotIn("var/lib/metis-bot/running",self.vault.validate(b["id"])["entries"])
        with sqlite3.connect(self.data/"var/lib/metis-bot/kucoin.sqlite3") as db:db.execute("UPDATE fixture SET value='new'")
        self.assertEqual(self.execute("recover",b["id"]),"success")
        with sqlite3.connect(self.vault_dir/("recovery-"+b["id"])/"data/var/lib/metis-bot/kucoin.sqlite3") as db:self.assertEqual(db.execute("SELECT value FROM fixture").fetchone()[0],"original")
        with sqlite3.connect(self.data/"var/lib/metis-bot/kucoin.sqlite3") as db:self.assertEqual(db.execute("SELECT value FROM fixture").fetchone()[0],"new")
    def test_tampering_and_missing_journal_fail_closed(self):
        b=self.vault.create();(self.vault_dir/b["id"]/"data/etc/metis-bot/service.json").write_text("modified")
        with self.assertRaises(ValueError):self.vault.recover(b["id"])
        (self.data/"var/lib/metis-bot/kucoin.sqlite3").unlink()
        with self.assertRaises(OSError):self.vault.create()
    def test_confirmation_gate_and_actual_pointer_rollback(self):
        self.assertEqual(self.execute("check"),"success");self.assertEqual(self.execute("test",SHA_A),"success")
        pending=self.request("activate",SHA_A)
        with self.assertRaises(PermissionError):self.admin.execute(pending["id"],"wrong")
        self.assertIsNone(self.releases.active());self.assertEqual(self.admin.execute(pending["id"],pending["id"]),"success")
        self.assertEqual(self.releases.active(),SHA_A)
        self.admin.check=lambda:SHA_B
        self.assertEqual(self.execute("check"),"success");self.assertEqual(self.execute("test",SHA_B),"success")
        self.assertEqual(self.execute("activate",SHA_B),"success")
        self.assertEqual(self.execute("rollback",SHA_A),"success")
        self.assertEqual(self.releases.active(),SHA_A);self.assertEqual(len(self.queue.read()["backups"]),3)
        self.assertEqual(self.queue.read()["previous"],SHA_B)
    def test_failed_tests_and_mutation_block_activation(self):
        self.assertEqual(self.execute("check"),"success");self.run.side_effect=RuntimeError()
        self.assertEqual(self.execute("test",SHA_A),"failed")
        self.assertEqual(self.request("activate",SHA_A)["result"],"denied")
        self.run.side_effect=None;self.assertEqual(self.execute("test",SHA_A),"success")
        (self.release_root/"versions"/SHA_A/"web/web/frontend/dist/index.html").write_text("changed")
        self.assertEqual(self.execute("activate",SHA_A),"denied");self.assertIsNone(self.releases.active())
    def test_guard_does_not_run_on_web_request_and_blocks_live_job(self):
        self.admin.guard=Mock(side_effect=PermissionError)
        r=self.request("backup");self.admin.guard.assert_not_called()
        self.assertEqual(self.admin.execute(r["id"],r["id"]),"denied")
        self.assertEqual(self.queue.read()["backups"],[])
    def test_unsafe_archive_and_release_secret(self):
        raw=io.BytesIO()
        with tarfile.open(fileobj=raw,mode="w") as tar:
            f=tarfile.TarInfo("../escape");f.size=1;tar.addfile(f,io.BytesIO(b"x"))
        raw.seek(0)
        with self.assertRaises(ValueError):unpack(raw,self.root)
        self.assertFalse((self.root.parent/"escape").exists())
        p=self.release_root/"versions"/SHA_A
        (p/"web/.env").write_text("private")
        with self.assertRaises(ValueError):fingerprint(p,os.geteuid())
    def test_activation_guard_and_backup_failure_preserve_pointer(self):
        record=self.releases.test(SHA_A)
        denied=Mock(side_effect=PermissionError)
        self.releases.guard=denied;backup=Mock()
        with self.assertRaises(PermissionError):self.releases.switch(SHA_A,record,None,backup)
        backup.assert_not_called();self.assertIsNone(self.releases.active())
        self.releases.guard=lambda:nullcontext()
        backup.return_value={"verified":False}
        with self.assertRaises(PermissionError):self.releases.switch(SHA_A,record,None,backup)
        self.assertIsNone(self.releases.active())
    def test_guard_rejects_active_systemd_unit_and_uses_fixed_args(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from release_manager import installed_guard
        with patch("lifecycle_lock.lifecycle_lock",return_value=nullcontext()),patch("settings_store.netswap_guard",return_value=nullcontext()),patch("dex.netswap.cli.config",return_value=(SimpleNamespace(mode="Dry-Run"),{})),patch("release_manager.fixed_run",return_value="LoadState=loaded\nActiveState=active\nJob=0\n") as run:
            with self.assertRaises(PermissionError):
                with installed_guard():self.fail("active service must block")
            self.assertEqual(run.call_args.args[0][-1],"metis-bot.service")
    def test_main_release_and_only_pinned_legacy_f08(self):
        self.assertEqual(BRANCH, "main")
        from tools.prepare_release import BRANCH as builder_branch
        self.assertEqual(builder_branch, BRANCH)
        p=fixture_slot(self.release_root,LEGACY_F08)
        (p/"release.json").write_text(json.dumps({"sha":LEGACY_F08,"branch":"feature/web-admin-dashboard"}))
        fingerprint(p,os.geteuid())
        p=self.release_root/"versions"/SHA_A
        (p/"release.json").write_text(json.dumps({"sha":SHA_A,"branch":"feature/web-admin-dashboard"}))
        with self.assertRaises(ValueError):fingerprint(p,os.geteuid())

    def test_upstream_only_exact_repository_branch(self):
        run=Mock(return_value=SHA_A+"\trefs/heads/"+BRANCH)
        self.assertEqual(upstream(run),SHA_A)
        self.assertIn("https://github.com/elvito2808/Bot-Arbitrage.git",run.call_args.args[0])
        run.return_value=SHA_A+" refs/heads/feature/web-admin-dashboard"
        with self.assertRaises(ValueError):upstream(run)


class FrontendBuildGateTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.frontend=Path(t.name)/"frontend"
        self.output=self.frontend/"dist"
        self.output.mkdir(parents=True)
        (self.output/"index.html").write_bytes(b"expected")
        (self.frontend/".vite").mkdir()
        self.cli=self.frontend/"node_modules/vite/dist/node/cli.js"
        self.cli.parent.mkdir(parents=True)
        self.cli.write_bytes(b"dependency CLI")

    def build(self,content):
        def run(args,*,cwd,check):
            self.assertEqual(args,["/usr/bin/npm","run","build"])
            self.assertTrue(check)
            self.assertFalse((cwd/"dist").exists())
            self.assertFalse((cwd/".vite").exists())
            self.assertEqual((cwd/self.cli.relative_to(self.frontend)).read_bytes(),b"dependency CLI")
            if content is not None:
                (cwd/"dist").mkdir()
                (cwd/"dist/index.html").write_bytes(content)
        with patch("sys.argv",["build-check",str(self.frontend)]),patch("subprocess.run",side_effect=run):
            exec(BUILD_CHECK,{})
        self.assertEqual((self.output/"index.html").read_bytes(),b"expected")

    def test_dependency_dist_survives_copy_and_matching_build_passes(self):
        self.build(b"expected")

    def test_missing_or_different_build_is_rejected(self):
        for content in (None,b"unexpected"):
            with self.subTest(content=content),self.assertRaisesRegex(SystemExit,"Build mismatch"):
                self.build(content)
