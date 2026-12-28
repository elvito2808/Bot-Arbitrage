"""Linux ASGI regression with socket/connect creation denied.

Asyncio requires the local socketpair self-pipe; leave socketpair alone while
disallowing socket(), connect(), bind(), and listen(). No server socket, RPC or
CEX can be reached in the test process.
"""
import ctypes
import errno
from pathlib import Path
import sys
import unittest


def deny_network():
    lib = ctypes.CDLL("libseccomp.so.2")
    lib.seccomp_init.argtypes = [ctypes.c_uint32]
    lib.seccomp_init.restype = ctypes.c_void_p
    lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    lib.seccomp_syscall_resolve_name.restype = ctypes.c_int
    lib.seccomp_rule_add.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint]
    lib.seccomp_rule_add.restype = ctypes.c_int
    lib.seccomp_load.argtypes = [ctypes.c_void_p]
    lib.seccomp_release.argtypes = [ctypes.c_void_p]
    ctx = lib.seccomp_init(0x7FFF0000)
    if not ctx:
        raise RuntimeError("Cannot initialize seccomp")
    try:
        for name in (b"socket", b"connect", b"bind", b"listen"):
            number = lib.seccomp_syscall_resolve_name(name)
            if number < 0 or lib.seccomp_rule_add(ctx, 0x00050000 | errno.EPERM, number, 0):
                raise RuntimeError("Cannot install seccomp rule")
        if lib.seccomp_load(ctx):
            raise RuntimeError("Cannot enforce seccomp")
    finally:
        lib.seccomp_release(ctx)


if __name__ == "__main__":
    deny_network()
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
    from tools.offline_paths import deny_installed_paths, verify
    attempts=deny_installed_paths()
    suite=unittest.defaultTestLoader.discover(str(Path(__file__).parent), pattern="test_*.py")
    if not suite.countTestCases():
        raise SystemExit("No tests discovered")
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    isolated=verify(attempts)
    raise SystemExit(0 if result.wasSuccessful() and isolated else 1)
