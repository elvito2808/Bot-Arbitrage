"""Offline acceptance checks for DEX-INDEPENDENCE-001."""
import ast
from decimal import Decimal
from importlib.util import resolve_name
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import Mock

from balance_manager import BalanceManager, Requirement, Resource
from dex.netswap import Settings
from dex.netswap.worker import MetisWorker
from execution_journal import execution_ownership
from lock_fixture import isolated_lock
from main_bot import run_workers
from rpc import RpcError

ROOT = Path(__file__).resolve().parents[1]


def dependencies(path, package):
    """Include package initializers, relative imports and local imports inside functions."""
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            yield from (item.name for item in node.names)
        elif isinstance(node, ast.ImportFrom):
            name = resolve_name("." * node.level + (node.module or ""), package)
            yield name
            for item in node.names:
                yield f"{name}.{item.name}"
        elif isinstance(node, ast.Call) and node.args:
            function = getattr(node.func, "id", getattr(node.func, "attr", None))
            if function in {"import_module", "__import__"} and isinstance(node.args[0], ast.Constant):
                yield resolve_name(node.args[0].value, package)


def violations(root):
    graph = {}
    for path in root.rglob("*.py"):
        parts = path.relative_to(root).with_suffix("").parts
        if parts[0] in {"tests", "project"} or any(p.startswith(".") for p in parts):
            continue
        package = ".".join(parts[:-1])
        module = package if parts[-1] == "__init__" else ".".join(parts)
        graph[module] = set(dependencies(path, package))
    for start in graph:
        if not start.startswith("dex."):
            continue
        owner = start.split(".")[1]
        pending = [(start,), (start, "dex")]
        visited = set()
        while pending:
            chain = pending.pop()
            name = chain[-1]
            if name in visited:
                continue
            visited.add(name)
            if name.startswith("dex.") and name.split(".")[1] != owner:
                yield " -> ".join(chain)
                continue
            for dependency in graph.get(name, ()):
                parts = dependency.split(".")
                for index in range(1, len(parts) + 1):
                    prefix = ".".join(parts[:index])
                    if prefix in graph or (index == 2 and parts[0] == "dex"):
                        pending.append((*chain, prefix))


class IndependenceTests(unittest.TestCase):
    def test_dex_independence_001(self):
        self.assertEqual(list(violations(ROOT)), [])
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "dex/alpha").mkdir(parents=True)
            (root / "dex/alpha/__init__.py").write_text("from . import client")
            (root / "dex/alpha/client.py").write_text("import shared")
            (root / "shared.py").write_text("from dex import beta")
            self.assertTrue(any("shared -> dex.beta" in path for path in violations(root)))

    def test_dex_independence_002(self):
        # A fresh interpreter inherits seccomp. No imports cached by test discovery.
        subprocess.run([sys.executable, "-E", "-c", """
import sys
sys.path.insert(0, sys.argv[1])
class Block:
    def find_spec(self, name, *args):
        if name.startswith(("hiero_sdk_python", "dex.saucerswap")):
            raise ModuleNotFoundError(name)
sys.meta_path.insert(0, Block())
from dex.netswap import NetSwap
from dex.netswap.worker import MetisWorker
from dex.netswap.service import config
from pathlib import Path
settings, retry = config(Path(sys.argv[1]) / 'examples/metis-service.json')
worker = MetisWorker(NetSwap(None, None, settings), '0x' + '12' * 20)
assert settings.mode == 'Dry-Run' and retry == 5
worker.control('RELOAD', {'enabled': False})
assert worker.tick().quote is None
""", str(ROOT)], check=True, timeout=30)

    def test_dex_independence_003(self):
        with TemporaryDirectory() as tmp:
            package = Path(tmp, "dex")
            package.mkdir()
            (package / "__init__.py").write_text(f"__path__.append({str(ROOT / 'dex')!r})")
            peer = package / "peer.py"
            peer.write_text("def price(): return 42")
            for installed in (True, False):
                if not installed:
                    peer.unlink()
                subprocess.run([sys.executable, "-E", "-B", "-c", """
import sys
sys.path[:0] = sys.argv[1:3]
from importlib.util import find_spec
if sys.argv[3] == 'True':
    from dex import peer
    assert peer.price() == 42
else:
    assert find_spec('dex.peer') is None
from dex.netswap.config import native_units, Settings
assert native_units(Settings().amount) == 50 * 10**18
""", tmp, str(ROOT), str(installed)], check=True, timeout=30)

    def test_dex_independence_004(self):
        with TemporaryDirectory() as tmp, isolated_lock(Path(tmp)), execution_ownership() as held:
            balances = BalanceManager(lambda: dict.fromkeys(("netswap", "kucoin"), "complete_resolved"),
                                      clock=lambda: 1)
            key = Resource("KuCoin", "spot", "classic-spot", "USDT")
            need = Requirement(key, Decimal(10), Decimal(0), Decimal(0))
            self.assertTrue(balances.publish(balances.begin_refresh(), {key: Decimal(10)}, 100))
            stop, failed = Event(), Event()
            peer, healthy = Mock(), Mock()
            dex = Mock(settings=Settings(enabled=False))
            disabled = MetisWorker(dex, "0x" + "12" * 20)
            idle = Event()
            tick = disabled.tick

            def disabled_cycle():
                tick()
                idle.set()

            disabled.tick = disabled_cycle
            peer.run.side_effect = RpcError("offline")
            results = []

            def cycle(signal):
                failed.wait(2)
                idle.wait(2)
                results.extend([signal.is_set(), held(), balances.reserve("a", "healthy", [need], 5),
                                balances.reserve("b", "peer", [need], 5)])
                signal.set()

            healthy.run.side_effect = cycle

            def on_failure(worker, error):
                if worker is peer and isinstance(error, RpcError):
                    failed.set()

            self.assertTrue(run_workers([peer, disabled, healthy], stop, on_worker_failure=on_failure))
            self.assertTrue(idle.is_set())
            dex.connect.assert_not_called()
            dex.quote.assert_not_called()
            self.assertTrue(failed.is_set())
            self.assertEqual(results, [False, True, True, False])
            with self.assertRaises(BlockingIOError), execution_ownership():
                self.fail("execution lock bypassed")

    def test_removal_001(self):
        banned = re.compile(r"saucer|hedera|hbar|hashio|hiero[-_]sdk|tinybar|weibar|hashgraph", re.I)
        self.assertFalse((ROOT / "dex/saucerswap").exists())
        for path in ROOT.rglob("*"):
            parts = path.relative_to(ROOT).parts
            if (parts[0] in {"project", "tests"} or "__pycache__" in parts
                    or any(p.startswith(".") and p not in {".env.example", ".github"} for p in parts)):
                continue
            if path.is_file() and (path.suffix == ".py" or parts[0] in {"examples", "deploy", ".github", "dex"}
                                   or path.name in {"requirements.txt", ".env.example"}):
                self.assertIsNone(banned.search(str(path.relative_to(ROOT)) + "\n" + path.read_text()), str(path))
