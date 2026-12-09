#!/usr/bin/env python3
"""Build the sheng PMGR archive the kernel link expects.

sheng-platform-power.patch calls sheng_pmgr_run() from the platform expert, and
the payload gate refuses a native UFS root kernel without that symbol. Upstream
publishes this archive at build/sheng-platform-power/libShengPlatformPower.a;
this board has no Apple PMGR, so the member is the stub in
package/ShengPlatformPower.c.

Runs as an archive builder: cwd is the build tree, before the final link.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path.cwd()
OUT = ROOT / "build" / "sheng-platform-power"
OUT.mkdir(parents=True, exist_ok=True)

candidates = [
    # The device package/ is mapped to kits/<board.kit> inside the tree.
    ROOT / "kits" / "caihong" / "ShengPlatformPower.c",
    ROOT / "package" / "ShengPlatformPower.c",
]
source = next((p for p in candidates if p.is_file()), None)
if source is None:
    source = next(iter(sorted(ROOT.glob("kits/*/ShengPlatformPower.c"))), None)
if source is None:
    raise SystemExit("ShengPlatformPower.c not found under the tree")

arch = os.environ.get("UNIXNU_XNU_ARCH", "arm64")
version = os.environ.get("UNIXNU_IOS_VERSION", "17.0")
target = f"{arch}-apple-ios{version}"
obj = OUT / "ShengPlatformPower.o"
lib = OUT / "libShengPlatformPower.a"

# No kernel headers are needed for this stub, so the SDK alone is enough.
sdk = subprocess.run(["xcrun", "--sdk", "iphoneos", "--show-sdk-path"],
                     capture_output=True, text=True, check=True).stdout.strip()
subprocess.run(["xcrun", "clang", "-target", target, "-isysroot", sdk,
                "-x", "c", "-c", "-O2", str(source), "-o", str(obj)], check=True)
if lib.exists():
    lib.unlink()
subprocess.run(["xcrun", "ar", "rcs", str(lib), str(obj)], check=True)

symbols = subprocess.run(["xcrun", "nm", "-g", "--defined-only", str(lib)],
                         capture_output=True, text=True, check=True).stdout
if "_sheng_pmgr_run" not in symbols:
    raise SystemExit(f"{lib} does not export _sheng_pmgr_run:\n{symbols}")
print(f"sheng platform power: {lib} exports _sheng_pmgr_run")
