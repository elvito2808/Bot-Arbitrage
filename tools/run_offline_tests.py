"""Run unittest discovery with socket creation denied by Linux seccomp."""

import ctypes
import errno
from pathlib import Path
import sys
import unittest


def deny_sockets():
    library = ctypes.CDLL("libseccomp.so.2")
    library.seccomp_init.argtypes = [ctypes.c_uint32]
    library.seccomp_init.restype = ctypes.c_void_p
    library.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    library.seccomp_rule_add.argtypes = [
        ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint,
    ]
    library.seccomp_load.argtypes = [ctypes.c_void_p]
    library.seccomp_release.argtypes = [ctypes.c_void_p]
    context = library.seccomp_init(0x7FFF0000)  # SCMP_ACT_ALLOW
    if not context:
        raise RuntimeError("could not initialize seccomp")
    try:
        deny = 0x00050000 | errno.EPERM  # SCMP_ACT_ERRNO
        for name in (b"socket", b"socketpair"):
            number = library.seccomp_syscall_resolve_name(name)
            if number < 0 or library.seccomp_rule_add(context, deny, number, 0) != 0:
                raise RuntimeError("could not configure socket restrictions")
        if library.seccomp_load(context) != 0:
            raise RuntimeError("could not enforce socket restrictions")
    finally:
        library.seccomp_release(context)


def main():
    deny_sockets()
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from tools.offline_paths import deny_installed_paths, verify
    attempts = deny_installed_paths()
    suite = unittest.defaultTestLoader.discover(str(root / "tests"))
    if not suite.countTestCases():
        raise RuntimeError("no tests discovered")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    isolated = verify(attempts)
    return 0 if result.wasSuccessful() and isolated else 1


if __name__ == "__main__":
    sys.exit(main())
