#!/usr/bin/env python3
"""Adjust two UniXNU sources for a CI build.

1. `scripts/prepare-xnu-source.py` lists Apple headers through api.github.com
   without authentication. GitHub allows 60 anonymous requests per hour per
   address and the shared runner addresses are past that, so the kernel build
   dies with HTTP 403 before compiling. Rewrite it to send GITHUB_TOKEN.

2. `patches/xnu/offline-component-load-probes.patch` calls
   native_legacy_display_probe() without a config guard. The matching archive is
   device specific and this port has no panel backend, so replace the call with
   a comment. The line count stays the same, so the diff headers remain valid.

Usage: python3 patch-xnu-source.py <path-to-unixnu-checkout>
"""
import pathlib
import re
import sys
import difflib
import subprocess


XNU_COMMIT = "d8b80295118ef25ac3a784134bcf95cd8e88109f"


def xnu_checkout(root):
    """The pinned XNU worktree: the legacy refer/xnu, else the out/feeds cache.

    UniXNU keeps git references in out/feeds/<name>-<hash> after `unixnu fetch`;
    the hashed directory name is not stable, so match it by its HEAD commit.
    """
    candidates = [root / "refer" / "xnu"]
    feeds = root / "out" / "feeds"
    if feeds.is_dir():
        candidates += sorted(path for path in feeds.glob("xnu-*") if path.is_dir())
    for candidate in candidates:
        if not (candidate / ".git").exists():
            continue
        try:
            revision = subprocess.check_output(
                ["git", "-C", str(candidate), "rev-parse", "HEAD"], text=True).strip()
        except subprocess.CalledProcessError:
            continue
        if revision == XNU_COMMIT:
            return candidate
    raise SystemExit(f"no XNU {XNU_COMMIT} checkout under {root}/refer/xnu or {root}/out/feeds")


def patch_usb(root):
    """Generate a board-only XNU patch, present in bootstrap and final builds."""
    xnu = xnu_checkout(root)
    device_scripts = pathlib.Path(__file__).resolve().parents[2] / "scripts"
    chunks = []

    def add_diff(name, before, after):
        chunks.extend(difflib.unified_diff(
            before.splitlines(keepends=True), after.splitlines(keepends=True),
            fromfile="a/" + name if before else "/dev/null", tofile="b/" + name))

    for source in ("caihong-usb.c", "caihong-log.c"):
        add_diff("bsd/dev/" + source, "", (device_scripts / source).read_text())
    for name, marker, replacement in (
        ("bsd/conf/files.arm64", "bsd/dev/arm64/conf.c\t\tstandard\n",
         "bsd/dev/arm64/conf.c\t\tstandard\n"
         "bsd/dev/caihong-usb.c\t\tstandard\n"
         "bsd/dev/caihong-log.c\t\tstandard\n"),
        ("bsd/kern/bsd_init.c", "\tnet_init_run();\n",
         "\tnet_init_run();\n"
         "\t/* caihong USB logging: networking is ready, root mount is next. */\n"
         "\textern void sweet_usb_probe(void);\n"
         "\tsweet_usb_probe();\n"),
    ):
        before = subprocess.check_output(
            ["git", "-C", str(xnu), "show", f"{XNU_COMMIT}:{name}"], text=True)
        if before.count(marker) != 1:
            raise SystemExit(f"USB integration anchor changed: {name}")
        add_diff(name, before, before.replace(marker, replacement, 1))
    target = root / "patches" / "xnu" / "zz-caihong-usb-log.patch"
    target.write_text("".join(chunks), newline="\n")
    print(f"generated {target}")

TOKEN_PATCH = '''import urllib.request

_TOKEN = os.environ.get("GITHUB_TOKEN")
_OPEN = urllib.request.urlopen


def urlopen(url, *args, **kwargs):
    request = urllib.request.Request(url) if isinstance(url, str) else url
    if _TOKEN and getattr(request, "full_url", "").startswith("https://api.github.com/"):
        request.add_header("Authorization", "Bearer " + _TOKEN)
        request.add_header("Accept", "application/vnd.github+json")
    return _OPEN(request, *args, **kwargs)


urllib.request.urlopen = urlopen
'''

UNGUARDED = "+\t\tnative_legacy_display_probe();\n"
REPLACED = "+\t\t/* native_legacy_display_probe() disabled for this port */\n"


def legacy_display_enabled():
    """Whether this board's defconfig builds the GopFramebuffer legacy backend."""
    defconfig = pathlib.Path(__file__).resolve().parents[2] / "configs" / "caihong_defconfig"
    if not defconfig.is_file():
        return False
    for line in defconfig.read_text().splitlines():
        if line.strip() == "CONFIG_XNU_NATIVE_LEGACY_DISPLAY=y":
            return True
    return False


def patch_amp(root):
    """Install the board's E/P scheduler patch (MAX_CPU_CLUSTERS=2, __ARM_AMP__)."""
    source = pathlib.Path(__file__).resolve().parents[2] / "patches" / "caihong-amp.patch"
    if not source.is_file():
        raise SystemExit(f"{source} not found")
    target = root / "patches" / "xnu" / "zz-caihong-amp.patch"
    target.write_bytes(source.read_bytes().replace(b"\r\n", b"\n"))
    print(f"generated {target}")


def patch_source(root):
    target = root / "scripts" / "prepare-xnu-source.py"
    if not target.is_file():
        raise SystemExit(f"{target} not found")
    source = target.read_text()
    if "_OPEN = urllib.request.urlopen" in source:
        print(f"{target} already patched")
        return
    marker = "import urllib.request\n"
    if marker not in source:
        raise SystemExit(f"{target} does not import urllib.request")
    target.write_text(source.replace(marker, TOKEN_PATCH, 1))
    print(f"patched {target}")


def patch_probe(root):
    target = root / "patches" / "xnu" / "offline-component-load-probes.patch"
    if not target.is_file():
        raise SystemExit(f"{target} not found")
    source = target.read_text()
    if legacy_display_enabled():
        if REPLACED not in source:
            print(f"{target}: legacy display probe already enabled")
            return
        target.write_text(source.replace(REPLACED, UNGUARDED, 1), newline="\n")
        print(f"patched {target}: enabled native_legacy_display_probe()")
        return
    if UNGUARDED not in source:
        print(f"{target} already patched or changed upstream")
        return
    target.write_text(source.replace(UNGUARDED, REPLACED, 1), newline="\n")
    print(f"patched {target}")


PERSONALITY_BLOCK = """#if defined(XNU_CAIHONG_PMGR_NUB) && XNU_CAIHONG_PMGR_NUB
    "   ,{"
    "     'IOClass'         = CaihongPMGRN;"
    "     'IOProviderClass' = IOResources;"
    "     'IOResourceMatch' = IOBSD;"
    "     'IOProbeScore'    = 1000:32;"
    "   }"
#endif
"""


def patch_personality(root):
    """Give the caihong PMGR stand-in a personality so IOKit starts it.

    The personality table is added by native-aes-personality.patch, so the block
    has to be a valid diff: every added line needs a "+" prefix and the hunk
    header's new-side count has to grow by the same number of lines.
    """
    target = root / "patches" / "xnu" / "native-aes-personality.patch"
    source = target.read_text()
    if "CaihongPMGRN" in source:
        print(f"{target} already patched")
        return
    lines = [
        "+#if defined(XNU_CAIHONG_PMGR_NUB) && XNU_CAIHONG_PMGR_NUB",
        "+    \"   ,{\"",
        "+    \"     'IOClass'         = CaihongPMGRN;\"",
        "+    \"     'IOProviderClass' = IOPlatformExpertDevice;\"",
        "+    \"     'IOProbeScore'    = 5000:32;\"",
        "+    \"   }\"",
        "+#endif",
    ]
    block = "\n".join(lines) + "\n"
    marker = '     ")";'
    if marker not in source:
        raise SystemExit(f"{target}: personality table end not found")
    source = source.replace(marker, block + marker, 1)

    headers = list(re.finditer(r"^@@ -(\d+),(\d+) \+(\d+),(\d+) @@", source, re.M))
    if not headers:
        raise SystemExit(f"{target}: no hunk header")
    last = headers[-1]
    fixed = "@@ -%s,%s +%s,%d @@" % (
        last.group(1), last.group(2), last.group(3), int(last.group(4)) + len(lines))
    source = source[:last.start()] + fixed + source[last.end():]
    target.write_text(source, newline="\n")
    print(f"patched {target} (+{len(lines)} lines)")


def patch_personality_cflags(root):
    """Compile the personality only when the board enables it."""
    target = root / "scripts" / "build-xnu-4k-baseline.sh"
    source = target.read_text()
    if "XNU_CAIHONG_PMGR_NUB" in source:
        print(f"{target} already patched")
        return
    marker = 'EXTRA_MAKE_ARGS+=("KernelConfigTables.cpo_CFLAGS_ADD=$PERSONALITY_CFLAGS")'
    if marker not in source:
        raise SystemExit(f"{target}: PERSONALITY_CFLAGS line not found")
    source = source.replace(
        marker,
        'PERSONALITY_CFLAGS="$PERSONALITY_CFLAGS -DXNU_CAIHONG_PMGR_NUB=1"\n' + marker, 1)
    link_marker = '  KERNEL_EXTRA_ARCHIVES="$KERNEL_EXTRA_ARCHIVES ${XNU_EXTRA_LD_ARCHIVES:-}"'
    if link_marker not in source:
        raise SystemExit(f"{target}: KERNEL_EXTRA_ARCHIVES line not found")
    source = source.replace(
        link_marker,
        '  KERNEL_EXTRA_ARCHIVES="$KERNEL_EXTRA_ARCHIVES -Wl,-force_load,$ROOT/build/caihong-pmgr-nub/libCaihongPmgrNub.a"\n' + link_marker, 1)
    target.write_text(source)
    print(f"patched {target}")


def patch_rootauth_message(root):
    """Rewrite the root auth panic inside the owner-root patch itself.

    The OS member in this IPSW is the pre-seal source image, so APFS can never
    authenticate it and the bring-up would stop at bsd_init. Editing the patch
    that owns this line keeps the series self-consistent: the build guards each
    patch with a reverse check, so a second patch touching the same line would
    make the first one fail. This is a bring-up aid and must not ship.
    """
    target = root / "patches" / "xnu" / "offline-owner-root-binding-audit.patch"
    if not target.is_file():
        raise SystemExit(f"{target} not found")
    source = target.read_text()
    if "rootauth: no sealed root" in source:
        print(f"{target} already patched")
        return
    marker = chr(9) * 4 + 'panic("rootvp not authenticated after mounting");' + chr(10)
    if source.count(" " + marker) != 1:
        raise SystemExit(f"{target}: expected one root auth panic line")
    line = 'printf("rootauth: no sealed root, continuing (autherr=%d)NEWLINE", autherr);'
    line = line.replace("NEWLINE", chr(92) + "n")
    # A context line turned into a -/+ pair keeps both hunk counts unchanged.
    source = source.replace(" " + marker, "-" + marker + "+" + chr(9) * 4 + line + chr(10))
    target.write_text(source, newline=chr(10))
    print(f"patched {target}")

def patch_bootstrap_legacy(root):
    """Compile the bootstrap pass without the legacy display probes.

    Their archive is built from the prelinked kernel, so it only exists after
    this pass; the bootstrap link, which has to leave the kernel binary for
    prelink, would otherwise fail on the unresolved probe symbols.
    """
    target = root / "scripts" / "build-xnu-4k-baseline.sh"
    if not target.is_file():
        raise SystemExit(f"{target} not found")
    source = target.read_text()
    if "caihong bootstrap legacy display" in source:
        print(f"{target} already patched")
        return
    marker = (
        "BOOTSTRAP=${XNU_BOOTSTRAP:-0}\n"
        'if [ "$BOOTSTRAP" != 0 ] && [ "$BOOTSTRAP" != 1 ]; then\n'
        "  echo 'XNU_BOOTSTRAP must be 0 or 1' >&2\n"
        "  exit 1\n"
        "fi\n"
    )
    if source.count(marker) != 1:
        raise SystemExit(f"{target}: bootstrap guard block not found")
    block = marker + (
        "# caihong bootstrap legacy display: the probe archive is linked only after this pass.\n"
        'if [ "$BOOTSTRAP" = 1 ]; then\n'
        "  XNU_NATIVE_LEGACY_DISPLAY=0\n"
        "fi\n"
    )
    target.write_text(source.replace(marker, block, 1), newline="\n")
    print(f"patched {target}: bootstrap pass builds without the legacy display probes")


def main():
    root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "unixnu")
    patch_source(root)
    patch_probe(root)
    patch_personality(root)
    patch_personality_cflags(root)
    patch_rootauth_message(root)
    patch_bootstrap_legacy(root)
    patch_usb(root)
    patch_amp(root)


if __name__ == "__main__":
    main()
