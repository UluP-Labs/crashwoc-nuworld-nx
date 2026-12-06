#!/usr/bin/env python3
"""Switch compiler launcher: runs a devkitA64 GCC compile line through clang instead.

The decomp units need clang (softdouble.py rewrites clang's IR, and the decomp flags are clang's), while the rest of
the Switch build uses devkitA64's GCC. CMake hands this launcher the GCC command; it swaps in clang with the same
target, sysroot and include paths, drops what clang does not take, and, with --softdouble, goes through softdouble.py.

usage: nxcc.py [--softdouble] <gcc> <args...>
Environment: NW_NX_CLANG (default clang-22), DEVKITPRO (default /opt/devkitpro).
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

DKP = Path(os.environ.get("DEVKITPRO", "/opt/devkitpro"))
CLANG = os.environ.get("NW_NX_CLANG", "clang-22")
SYSROOT = DKP / "devkitA64" / "aarch64-none-elf"

# What devkitA64's GCC flags mean for clang. GCC reads the thread pointer through __aarch64_read_tp (-mtp=soft),
# which clang does not do on AArch64, so clang's thread-locals are emulated (libgcc's __emutls_get_address).
TARGET = [
    "--target=aarch64-none-elf",
    "-march=armv8-a+crc+crypto",
    "-mtune=cortex-a57",
    "-fPIC",
    "-femulated-tls",
    "-ffunction-sections",
    "-fdata-sections",
    f"--sysroot={SYSROOT}",
    "-D__SWITCH__",
    "-isystem", str(DKP / "libnx" / "include"),
    "-isystem", str(DKP / "portlibs" / "switch" / "include"),
]
# GCC-only, or replaced by TARGET.
DROP_EXACT = {"-mtp=soft", "-fPIE", "-fpie", "-fPIC", "-fpic", "-fno-plt"}
DROP_PREFIX = ("-march=", "-mtune=", "-mcpu=", "-ftls-model=", "-specs=", "-mtp=")


def clang_args(args: list[str]) -> list[str]:
    out = []
    for a in args:
        if a in DROP_EXACT or a.startswith(DROP_PREFIX):
            continue
        out.append(a)
    return [*TARGET, *out]


def main(argv: list[str]) -> int:
    soft = False
    if argv and argv[0] == "--softdouble":
        soft, argv = True, argv[1:]
    if len(argv) < 2:
        raise SystemExit(__doc__)
    args = clang_args(argv[1:])
    if soft:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import softdouble  # noqa: E402

        softdouble.INLINE_FPU = True
        return softdouble.main([CLANG, *args])
    return subprocess.run([CLANG, *args]).returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
