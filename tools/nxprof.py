#!/usr/bin/env python3
"""Reads a Switch CPU profile (Debug > CPU profiler, profile-N.txt) with the ELF of the same build (the workflow's
NuWorld-elf artifact) and prints where the game thread's time goes.

usage: nxprof.py <profile-N.txt> <symbols> [--top N] [--callers FUNC ...]
  symbols: the build's ELF, its nm listing, or its log (gh run view RUN --log > run.log), which has them too
  self:      the function the game thread was in
  inclusive: the function was in the sample's frame chain (itself or a caller)
  --callers: who called FUNC (its return address), for helpers such as nw_fpu_add
An ELF needs llvm-nm (or nm) on the PATH.
"""
from __future__ import annotations

import argparse
import base64
import bisect
import gzip
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

# The game thread waiting (for a vblank, a lock or a file), not running.
WAITING = ("svcWaitSynchronization", "svcWaitProcessWideKeyAtomic", "svcArbitrateLock", "svcSleepThread",
           "svcWaitForAddress", "svcSendSyncRequest")


LOG_LINE = re.compile(r"\d{4}-\d\d-\d\dT[\d:.]+Z (.*)$")


def nm_text(path: Path) -> str:
    """The ELF's symbols as nm prints them: from the ELF itself, an nm listing, or the build's log."""
    data = path.read_bytes()
    if data[:4] == b"\x7fELF":
        nm = shutil.which("llvm-nm") or shutil.which("nm")
        if not nm:
            raise SystemExit("nxprof: llvm-nm or nm needed")
        return subprocess.run([nm, "-n", "-C", "--defined-only", str(path)], capture_output=True, text=True,
                              check=True).stdout
    text = data.decode("utf-8", "replace")
    if "----- nxprof nm begin -----" not in text:
        return text
    block, inside = [], False
    for line in text.splitlines():
        m = LOG_LINE.search(line)
        line = (m.group(1) if m else line).strip()
        if line == "----- nxprof nm begin -----":
            inside = True
        elif line == "----- nxprof nm end -----":
            break
        elif inside:
            block.append(line)
    return gzip.decompress(base64.b64decode("".join(block))).decode()


def symbols(elf: Path) -> tuple[list[int], list[str]]:
    addrs, names = [], []
    for line in nm_text(elf).splitlines():
        parts = line.split(" ", 2)
        if len(parts) == 3 and parts[1] in "tTwW":
            addrs.append(int(parts[0], 16))
            names.append(parts[2])
    return addrs, names


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("profile", type=Path)
    ap.add_argument("elf", type=Path)
    ap.add_argument("--top", type=int, default=40)
    ap.add_argument("--callers", nargs="*", default=[])
    a = ap.parse_args(argv)

    addrs, names = symbols(a.elf)
    by_name = {n: ad for ad, n in zip(addrs, names)}

    def name(off: int, ret: bool = False) -> str:
        if not off:
            return "?"
        i = bisect.bisect_right(addrs, off - 1 if ret else off) - 1
        return names[i] if i >= 0 else "?"

    header, samples = {}, []
    for line in a.profile.read_text().splitlines():
        if line.startswith("#"):
            w = line[1:].split()
            for k, v in zip(w, w[1:]):
                header.setdefault(k, v)
            if len(w) >= 3 and w[0] == "anchor":
                header["anchor_name"], header["anchor_off"] = w[1], int(w[2], 16)
            continue
        if line.strip():
            samples.append([int(x, 16) for x in line.split()])
    if "anchor_name" in header and header["anchor_name"] in by_name:
        want = by_name[header["anchor_name"]]
        if want != header["anchor_off"]:
            print(f"warning: the ELF is not this profile's build ({header['anchor_name']} at 0x{want:x} in the ELF, "
                  f"0x{header['anchor_off']:x} in the profile)", file=sys.stderr)
    n = len(samples)
    if not n:
        raise SystemExit("nxprof: no samples")
    secs = float(header.get("seconds", "0") or 0)
    print(f"{n} samples in {secs:.1f} s ({header.get('failed', '?')} failed)")

    self_c, incl_c, waiting = Counter(), Counter(), 0
    callers = {f: Counter() for f in a.callers}
    for s in samples:
        pc, lr, up = s[0], s[1], s[2:]
        f = name(pc)
        self_c[f] += 1
        if f.startswith(WAITING):
            waiting += 1
        # x30: the caller of a leaf (whose frame is still its caller's), else f itself or the frame's own caller
        chain = {f, name(lr, True)} if lr else {f}
        chain.update(name(r, True) for r in up)
        chain.discard("?")
        for g in chain:
            incl_c[g] += 1
        if f in callers:
            # a leaf helper keeps its caller in x30; else the first frame up is its caller
            callers[f][name(lr, True) if lr else (name(up[0], True) if up else "?")] += 1

    print(f"waiting (vblank, locks, files): {100.0 * waiting / n:.1f}%  running: {100.0 * (n - waiting) / n:.1f}%\n")
    print(f"{'self %':>7}  {'incl %':>7}  function")
    for f, c in self_c.most_common(a.top):
        print(f"{100.0 * c / n:7.2f}  {100.0 * incl_c[f] / n:7.2f}  {f}")
    print(f"\n{'incl %':>7}  {'self %':>7}  function (inclusive)")
    for f, c in incl_c.most_common(a.top):
        print(f"{100.0 * c / n:7.2f}  {100.0 * self_c[f] / n:7.2f}  {f}")
    for f, cc in callers.items():
        total = sum(cc.values())
        print(f"\ncallers of {f} ({100.0 * total / n:.2f}% self):")
        for g, c in cc.most_common(a.top):
            print(f"{100.0 * c / n:7.2f}  {g}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
