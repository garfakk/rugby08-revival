"""tools/make_tactics_payload.py — ama1's Tactics Mod -> src/assets/tactics

ama1's Tactics Mod is a whole Rugby08.exe: the stock one with a few header /
unpacker bytes changed and a ".r08mod" section added at the end, whose
installer patches the unpacked game in memory. This keeps only what is
ama1's (that section and those bytes, never EA's exe) and takes out the edits
the mod has its own version of (OURS below), so both run together:

    python tools/make_tactics_payload.py <stock Rugby08.exe> <ama1's Rugby08.exe>

writes tactics.bin (the section, zlib) and tactics.json (the bytes, sizes and
checksums), read by backend/tactics_mod.py. A new build of ama1's: run it
again, then check the edits against rugby08patches.dll again: OURS is matched
by game address, and an address it no longer finds stops the tool.
"""
import argparse
import hashlib
import json
import os
import struct
import sys
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from backend.tactics_mod import LAA, ASSETS, laa_offset, md5_without_laa  # noqa: E402

SECTION = b".r08mod\0"

# Edits left out: (why, [(first, last game address)]). The installer checks
# or writes these addresses one by one; those instructions become NOPs.
OURS = (
    ("end of half: penalty kicked to touch (penalty_touch_end)",
     [(0x428D40, 0x428D45), (0x4292A6, 0x4292AA), (0x429371, 0x429375),
      (0x439700, 0x439705), (0x43A039, 0x43A04B), (0x43A079, 0x43A07E)]),
    ("CPU penalty choice (cpu_penalty_touch)", [(0x4262CD, 0x4262D1)]),
    ("50:22 (rule_5022, a match setup law)", [(0x42D71F, 0x42D727), (0x428DA1, 0x428DA6)]),
    ("CPU ruck contest (cpu_edge); ama1's code there does nothing more than the stock game",
     [(0x658E73, 0x658E77), (0x658F8B, 0x658F8F)]),
    ("star kicking perks (star players)",
     [(a, a + 1) for a in (0x741E69, 0x741F28, 0x74440A, 0x749166, 0x749230, 0x7492C2,
                           0x74933E, 0x749406, 0x7494A3, 0x749526, 0x7495BA)]),
)
# ama1's end-of-half check (his code at 0x439648) still asks whether the ruling
# is a penalty kicked to touch, with the edits above gone: always "no", the
# game's (hooked) answer is used. call <check>; jne no -> or esp, 0; jne no
TOUCH_CHECK = (0x14751CC, 0x14752DD)

NOP = b"\x90"


def sections(exe):
    pe = struct.unpack_from("<I", exe, 0x3C)[0]
    count, = struct.unpack_from("<H", exe, pe + 6)
    opt, = struct.unpack_from("<H", exe, pe + 20)
    base, = struct.unpack_from("<I", exe, pe + 24 + 28)
    for i in range(count):
        at = pe + 24 + opt + 40 * i
        vsize, va, rsize, raw = struct.unpack_from("<4I", exe, at + 8)
        yield exe[at:at + 8], base + va, raw, rsize


def _blank(tail, first, last):
    """NOPs over the installer's writes to first..last, and over its checks of
    them that would refuse everything (cmp [address], imm; jne near)."""
    done = {"writes": 0, "checks": 0}
    for address in range(first, last + 1):
        a = struct.pack("<I", address)
        for opcode, size, kind in ((b"\xC7\x05", 10, "writes"), (b"\xC6\x05", 7, "writes"),
                                   (b"\x66\xC7\x05", 9, "writes"), (b"\x81\x3D", 10, "checks"),
                                   (b"\x80\x3D", 7, "checks"), (b"\x83\x3D", 7, "checks")):
            at = tail.find(opcode + a)
            while at >= 0:
                if kind == "writes":
                    # the plain opcodes also match inside the 66-prefixed one
                    if not (opcode == b"\xC7\x05" and tail[at - 1] == 0x66):
                        tail[at:at + size] = NOP * size
                        done[kind] += 1
                elif tail[at + size:at + size + 2] == b"\x0F\x85":
                    tail[at:at + size + 6] = NOP * (size + 6)
                    done[kind] += 1
                at = tail.find(opcode + a, at + 1)
    return done


def trim(tail, va):
    tail = bytearray(tail)
    for why, ranges in OURS:
        for first, last in ranges:
            done = _blank(tail, first, last)
            if not any(done.values()):
                sys.exit(f"{first:#x} ({why}): no such edit in this build, check it by hand")
            print(f"{first:#x}-{last:#x}: {done['writes']} writes, {done['checks']} checks out  ({why})")
    check, no = TOUCH_CHECK
    hits = []
    for at in range(len(tail) - 11):
        if tail[at] == 0xE8 and va + at + 5 + struct.unpack_from("<i", tail, at + 1)[0] == check:
            after = at + 5
            if tail[after] == 0x75 and va + after + 2 + struct.unpack_from("<b", tail, after + 1)[0] == no:
                hits.append(at)
    if len(hits) != 1:
        sys.exit(f"end-of-half touch check: {len(hits)} calls found, expected 1")
    tail[hits[0]:hits[0] + 5] = b"\x83\xCC\x00" + NOP * 2
    return bytes(tail)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("stock")
    ap.add_argument("tactics")
    ap.add_argument("--out", default=ASSETS)
    args = ap.parse_args()
    stock, theirs = (open(p, "rb").read() for p in (args.stock, args.tactics))
    name, va, raw, rsize = list(sections(theirs))[-1]
    if name != SECTION or raw != len(stock) or raw + rsize != len(theirs):
        sys.exit("not a stock exe with a .r08mod section at the end")
    flag = laa_offset(stock)
    edits, i = [], 0
    while i < len(stock):
        if stock[i] != theirs[i] and i != flag:
            j = i
            while j < len(stock) and stock[j] != theirs[j] and j != flag:
                j += 1
            edits.append([i, stock[i:j].hex(), theirs[i:j].hex()])
            i = j
        i += 1
    if (stock[flag] ^ theirs[flag]) & ~LAA:
        sys.exit("unexpected PE characteristics")
    tail = trim(theirs[raw:], va)
    built = bytearray(stock)
    for at, _old, new in edits:
        built[at:at + len(new) // 2] = bytes.fromhex(new)
    built += tail
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "tactics.bin"), "wb") as f:
        f.write(zlib.compress(tail, 9))
    with open(os.path.join(args.out, "tactics.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"source_md5": hashlib.md5(theirs).hexdigest(),
                   "stock_size": len(stock),
                   "stock_md5": md5_without_laa(stock),
                   "built_md5": md5_without_laa(bytes(built)),
                   "edits": edits}, f, indent=1)
        f.write("\n")
    print(f"{len(edits)} exe edits, section {len(tail)} bytes -> {args.out}")


if __name__ == "__main__":
    main()
