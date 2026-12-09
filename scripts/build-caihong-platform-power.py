#!/usr/bin/env python3
"""Build the caihong platform-power archive.

ArmCpu::start references arm64_platform_sleep_hook. sheng gets it from a
prelinked platform-power archive; this port has no prelink baseline that carries
it, so the stub in package/CaihongPlatformSleep.c is compiled and archived here.
"""
import os
import subprocess
from pathlib import Path

tree = Path(os.environ.get("UNIXNU_TREE", ".")).resolve()
out = tree / "build" / "caihong-platform-power"
out.mkdir(parents=True, exist_ok=True)

src_candidates = [
    # The device package/ is mapped to kits/<board.kit> inside the assembled tree.
    tree / "kits" / "caihong" / "CaihongPlatformSleep.c",
    tree / "package" / "CaihongPlatformSleep.c",
    tree / "scripts" / "CaihongPlatformSleep.c",
]
src = next((p for p in src_candidates if p.is_file()), None)
if src is None:
    src = next(iter(sorted(tree.glob("kits/*/CaihongPlatformSleep.c"))), None)
if src is None:
    raise SystemExit("CaihongPlatformSleep.c not found under the tree")

obj = out / "CaihongPlatformSleep.o"
lib = out / "libCaihongPlatformPower.a"
arch = os.environ.get("UNIXNU_XNU_ARCH", "arm64")
version = os.environ.get("UNIXNU_IOS_VERSION", "17.0")
target = os.environ.get("UNIXNU_TARGET", f"{arch}-apple-ios{version}")
clang = os.environ.get("UNIXNU_CC", "clang")

subprocess.run([clang, "-target", target, "-x", "c", "-c", "-O2",
                str(src), "-o", str(obj)], check=True)
if lib.exists():
    lib.unlink()
subprocess.run(["ar", "rcs", str(lib), str(obj)], check=True)
print(f"caihong platform power: {lib}")
