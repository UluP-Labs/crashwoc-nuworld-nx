#!/usr/bin/env python3
"""Compiler launcher: double arithmetic and C runtime float calls go through src/hle/eedouble.c."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

CONSTRAINED = re.compile(r"@llvm\.experimental\.constrained\.(\w+)\.([\w.]+)\(")
HELPERS = {
    ("fadd", "f64"): ("nw_sd_add", 2),
    ("fsub", "f64"): ("nw_sd_sub", 2),
    ("fmul", "f64"): ("nw_sd_mul", 2),
    ("fdiv", "f64"): ("nw_sd_div", 2),
    ("fma", "f64"): ("nw_sd_fma", 3),
    ("fptrunc", "f32.f64"): ("nw_sd_to_f32", 1),
    ("sitofp", "f32.i64"): ("nw_sd_s64_to_f32", 1),
    ("uitofp", "f32.i64"): ("nw_sd_u64_to_f32", 1),
    ("fadd", "f32"): ("nw_fpu_add", 2),
    ("fsub", "f32"): ("nw_fpu_sub", 2),
    ("fdiv", "f32"): ("nw_fpu_div", 2),
    ("sqrt", "f32"): ("nw_fpu_sqrt", 1),
}
HELPER_DECLS = {
    "nw_sd_add": "double @nw_sd_add(double, double)",
    "nw_sd_sub": "double @nw_sd_sub(double, double)",
    "nw_sd_mul": "double @nw_sd_mul(double, double)",
    "nw_sd_div": "double @nw_sd_div(double, double)",
    "nw_sd_fma": "double @nw_sd_fma(double, double, double)",
    "nw_sd_to_f32": "float @nw_sd_to_f32(double)",
    "nw_sd_s64_to_f32": "float @nw_sd_s64_to_f32(i64)",
    "nw_sd_u64_to_f32": "float @nw_sd_u64_to_f32(i64)",
    "nw_fpu_add": "float @nw_fpu_add(float, float)",
    "nw_fpu_sub": "float @nw_fpu_sub(float, float)",
    "nw_fpu_div": "float @nw_fpu_div(float, float)",
    "nw_fpu_sqrt": "float @nw_fpu_sqrt(float)",
}
# Exact in any rounding.
EXACT = {"fpext", "fcmp", "fcmps", "fptosi", "fptoui", "floor", "ceil", "trunc", "round", "roundeven", "maxnum",
         "minnum", "maximum", "minimum", "lround", "llround"}
EXACT_INT = re.compile(r"f64\.i(8|16|32)$")
PLAIN = re.compile(r"=\s*(?:f(?:add|sub|mul|div|rem)\b[^=]*\bdouble\b|frem\b|fptrunc\s+(?:<[^>]*>\s*)?double\b|"
                   r"[su]itofp\s+(?:<[^>]*>\s*)?i64\b)")
# Lowered to C runtime calls after the rewrite.
LIBM = re.compile(r"@llvm\.(?:experimental\.constrained\.)?(?:sin|cos|tan|asin|acos|atan|atan2|sinh|cosh|tanh|exp|"
                  r"exp2|exp10|log|log2|log10|pow|powi|frem)\.")
DEFINE = re.compile(r"^define\b[^@]*@\"?([\w.$]+)\"?\(")
# Called as nw_host_<name>.
HOST_FP = ("sin", "cos", "tan", "asin", "acos", "atan", "atan2", "sinh", "cosh", "tanh", "exp", "exp2", "expm1",
           "log", "log2", "log10", "log1p", "pow", "fmod", "remainder", "cbrt", "hypot")
HOST = {*HOST_FP, *(f + "f" for f in HOST_FP), "atof", "strtod", "strtof"}
HOST_REF = re.compile(r"@(" + "|".join(sorted(HOST, key=len, reverse=True)) + r")(?![\w.$])")


FPU = {"fadd", "fsub", "fdiv", "sqrt"}
PLAIN_FLOAT = re.compile(r"=\s*f(?:add|sub|div)\b[^=]*\bfloat\b|@llvm\.sqrt\.v\d+f32\(")
SQRT = "@llvm.sqrt.f32("
VU0 = re.compile(r"vu0", re.I)


# Switch (tools/nxcc.py): nw_fpu_add/sub written into the function instead of called. The same guard as
# src/hle/eefpu.c, then the add itself under the thread's rounding: no call, so no spills of the registers a call
# clobbers around every float add.
INLINE_FPU = False
INLINE_OPS = {"nw_fpu_add": "fadd", "nw_fpu_sub": "fsub"}
_inline_n = 0


def inline_guard(a: str, b: str) -> tuple[list[str], str, str]:
    """IR for nw_fpu_guard(&a, &b): the operands' low bits past one guard bit of the larger one's exponent, cut."""
    global _inline_n
    _inline_n += 1
    p = f"%nwfpu.{_inline_n}."
    ir = [
        f"{p}ia = bitcast {a} to i32",
        f"{p}ib = bitcast {b} to i32",
        f"{p}ea = lshr i32 {p}ia, 23",
        f"{p}ea8 = and i32 {p}ea, 255",
        f"{p}eb = lshr i32 {p}ib, 23",
        f"{p}eb8 = and i32 {p}eb, 255",
        f"{p}d = sub i32 {p}ea8, {p}eb8",
        f"{p}nd = sub i32 {p}eb8, {p}ea8",
    ]
    # x is the smaller operand by n = its exponent's distance: n >= 25 keeps its sign, 1..24 cuts below bit n - 1.
    for x, n in (("b", "d"), ("a", "nd")):
        ir += [
            f"{p}s{x}0 = add i32 {p}{n}, -1",
            f"{p}s{x} = and i32 {p}s{x}0, 31",
            f"{p}m{x}0 = shl i32 -1, {p}s{x}",
            f"{p}big{x} = icmp sge i32 {p}{n}, 25",
            f"{p}m{x}1 = select i1 {p}big{x}, i32 -2147483648, i32 {p}m{x}0",
            f"{p}cut{x} = icmp sgt i32 {p}{n}, 0",
            f"{p}m{x} = select i1 {p}cut{x}, i32 {p}m{x}1, i32 -1",
            f"{p}g{x} = and i32 {p}i{x}, {p}m{x}",
            f"{p}f{x} = bitcast i32 {p}g{x} to float",
        ]
    return ir, f"float {p}fa", f"float {p}fb"


class Unsupported(Exception):
    pass


def operands(text: str, start: int) -> tuple[list[str], int]:
    depth, args, cur = 0, [], start + 1
    for i in range(start, len(text)):
        c = text[i]
        if c in "([{<":
            depth += 1
        elif c in ")]}>":
            depth -= 1
            if depth == 0:
                args.append(text[cur:i].strip())
                return args, i + 1
        elif c == "," and depth == 1:
            args.append(text[cur:i].strip())
            cur = i + 1
    raise Unsupported("unterminated call")


def rewrite_line(line: str, fn: str, used: set[str], fpu: bool = True) -> str:
    out, pos, pre = [], 0, []
    for m in CONSTRAINED.finditer(line):
        op, over = m.group(1), m.group(2)
        helper = HELPERS.get((op, over))
        if helper is not None and over == "f32" and not fpu:
            continue
        if helper is None:
            if fpu and op in FPU and over.endswith("f32"):
                raise Unsupported(f"{fn}: no EE float for {op}.{over}")
            if "f64" in over and op not in EXACT and not (op in ("sitofp", "uitofp") and EXACT_INT.search(over)):
                raise Unsupported(f"{fn}: no software double for {op}.{over}")
            continue
        name, n = helper
        args, end = operands(line, m.end() - 1)
        out.append(line[pos:m.start()])
        if INLINE_FPU and name in INLINE_OPS:
            ir, a, b = inline_guard(args[0], args[1])
            indent = line[:len(line) - len(line.lstrip())]
            pre += [indent + i for i in ir]
            # dynamic: the add rounds as the thread's FPCR says (toward zero), never folded as if to nearest
            out.append(f"@llvm.experimental.constrained.{INLINE_OPS[name]}.f32({a}, {b}, "
                       f"metadata !\"round.dynamic\", {args[3]})")
        else:
            out.append(f"@{name}({', '.join(args[:n])})")
            used.add(name)
        pos = end
    out.append(line[pos:])
    return "\n".join([*pre, "".join(out)])


def rewrite(ir: str, fpu: bool = True) -> str:
    lines = ir.split("\n")
    defined = {m.group(1) for line in lines if (m := DEFINE.match(line))}
    used: set[str] = set()
    fn = None
    for i, line in enumerate(lines):
        if m := DEFINE.match(line):
            fn = m.group(1)
        elif line.startswith("}"):
            fn = None
        elif fn is not None:
            if PLAIN.search(line) or LIBM.search(line):
                raise Unsupported(f"{fn}: no software double for {line.strip()}")
            if fpu and PLAIN_FLOAT.search(line):
                raise Unsupported(f"{fn}: no EE float for {line.strip()}")
            if fpu and SQRT in line:
                lines[i] = line = line.replace(SQRT, "@nw_fpu_sqrt(")
                used.add("nw_fpu_sqrt")
            if "@llvm.experimental.constrained." in line:
                lines[i] = line = rewrite_line(line, fn, used, fpu)
        if "@" in line:
            host = HOST_REF.sub(lambda h: h.group(0) if h.group(1) in defined else "@nw_host_" + h.group(1), line)
            if host != line and line.startswith("declare dllimport "):
                host = "declare " + host[len("declare dllimport "):]
            lines[i] = host
    declared = {m.group(1) for line in lines if (m := re.match(r"declare\b[^@]*@([\w.$]+)\(", line))}
    lines += [f"declare {HELPER_DECLS[n]}" for n in sorted(used - declared)]
    return "\n".join(lines)


def split(args: list[str]) -> tuple[str, str]:
    obj = src = None
    for i, a in enumerate(args[:-1]):
        if a == "-o":
            obj = args[i + 1]
        elif a == "-c":
            src = args[i + 1]
    if obj is None or src is None:
        raise SystemExit(f"softdouble: expected -o <obj> -c <src> in {args}")
    return obj, src


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        raise SystemExit("usage: softdouble.py <clang> <args...> -o <obj> -c <src>")
    cc, args = argv[0], argv[1:]
    obj, src = split(args)
    ll = Path(obj + ".ll")
    first = []
    for i, a in enumerate(args):
        if a == "-c":
            first += ["-S", "-emit-llvm"]
        elif i > 0 and args[i - 1] == "-o":
            first.append(str(ll))
        else:
            first.append(a)
    r = subprocess.run([cc, *first])
    if r.returncode:
        return r.returncode
    try:
        ll.write_text(rewrite(ll.read_text(encoding="utf-8"), not VU0.search(Path(src).name)), encoding="utf-8",
                      newline="\n")
    except Unsupported as e:
        print(f"{src}: softdouble: {e}", file=sys.stderr)
        return 1
    opt = [a for a in args if re.fullmatch(r"-O[0-3sz]?", a)][-1:]
    codegen = [a for a in args if a.startswith(("-m", "--target", "-ffunction-sections", "-fdata-sections"))
               or a in ("-fPIC", "-fpic", "-fPIE", "-fpie", "-fno-pic", "-fno-pie", "-femulated-tls")]
    r = subprocess.run([cc, *opt, *codegen, "-Wno-unused-command-line-argument", "-Xclang", "-disable-llvm-passes",
                        "-c", str(ll), "-o", obj])
    if r.returncode == 0:
        ll.unlink()
    return r.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
