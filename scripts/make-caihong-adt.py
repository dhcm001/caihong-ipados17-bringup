#!/usr/bin/env python3
"""SM8650 ADT for XNU on the OnePlus Pad Pro (caihong).

Derived from the giulia (OnePlus Ace 5) generator, because both boards are
SM8650 / pineapple. Board-specific values were re-read from the caihong device
tree shipped with the UEFI port (D:\\uefi\\Resources\\DTBs\\caihong.dtb):

  root compatible : qcom,pineapple-mtp / qcom,pineapple / qcom,pineapplep
  GIC             : arm,gic-v3 @ 0x17100000 (dist, 0x10000)
                                @ 0x17180000 (redist, 0x200000)
  GICR stride     : 0x40000 per CPU frame (8 frames cover 0x200000)
  timebase        : 19200000 Hz
  DRAM base       : 0x80000000
  CPUs            : cpu0-1 arm,cortex-a520 (E), cpu2-6 arm,cortex-a720 (P),
                    cpu7 arm,cortex-x4 (P); reg is the MPIDR Aff1 value
  PSCI            : /psci compatible arm,psci-1.0, method smc

The `ranges` property of arm-io maps the GIC offsets below into the SoC window
0x17000000..0x1F000000, which is why the reg entries start at 0x100000.

DarwinBoot supplies the real allocated boot window and the framebuffer through
boot_args; dram-size here only describes the probe window.

With --ipad-identity the platform identity follows the official iPadOS
17.7.11 (21H461) profile (iPad7,1 / J120 / J120AP): root model and target-type,
/product attributes, /buttons, /chosen production status and the defaults.
"""
import argparse
from pathlib import Path
import os
import re
import struct
import zlib
import uuid

TIMEBASE_FREQUENCY = 19200000
DRAM_BASE = 0x80000000

# (MPIDR Aff1 value, compatible, cluster type) read from caihong.dtb.
CPUS = [
    (0x000, b'arm,cortex-a520\0', b'E'),
    (0x100, b'arm,cortex-a520\0', b'E'),
    (0x200, b'arm,cortex-a720\0', b'P'),
    (0x300, b'arm,cortex-a720\0', b'P'),
    (0x400, b'arm,cortex-a720\0', b'P'),
    (0x500, b'arm,cortex-a720\0', b'P'),
    (0x600, b'arm,cortex-a720\0', b'P'),
    (0x700, b'arm,cortex-x4\0', b'P'),
]

TEXT_FIXUP = re.compile(
    r'[A-Za-z0-9_.\-]{1,63},[0-9a-fA-F]{1,16},(?:[0-9a-fA-F]{2}){1,16},(?:[0-9a-fA-F]{2}){1,16}')

PRODUCT_ID = bytes.fromhex('e9fefef6e6f9d12a5ba1a2551866cbbd749f0ec3')


def node(name, properties=(), children=()):
    props = [('name', name.encode() + b'\0'), *properties]
    result = struct.pack('<II', len(props), len(children))
    for key, value in props:
        if len(key.encode()) >= 32:
            raise ValueError('ADT property name is too long')
        result += struct.pack('<32sI', key.encode(), len(value))
        result += value + bytes(-len(value) % 4)
    return result + b''.join(children)


def nvram_proxy():
    def header(name, size):
        raw = bytearray(struct.pack('<BBH12s', 0x70, 0, size // 16, name))
        checksum = sum(raw)
        while checksum > 255:
            checksum = (checksum & 255) + (checksum >> 8)
        raw[1] = checksum
        return raw

    image = bytearray(8192)
    image[:16] = header(b'nvram', 32)
    image[32:48] = header(b'common', 2064)
    image[2096:2112] = header(b'free', len(image) - 2096)
    struct.pack_into('<I', image, 16, zlib.adler32(image[20:]))
    return [('nvram-bank-size', struct.pack('<I', len(image))),
            ('nvram-bank-count', struct.pack('<I', 1)),
            ('nvram-current-bank', struct.pack('<I', 0)),
            ('nvram-proxy-data', bytes(image))]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--dram-size', type=lambda s: int(s, 0), required=True)
    p.add_argument('--owned-memory-size', type=lambda s: int(s, 0), default=0x10000000)
    p.add_argument('--cpu-regs', choices=['0', '8'], default='8',
                   help='0: single boot CPU; 8: all eight CPUs with E/P cluster types')
    p.add_argument('--psci-method', choices=['smc'], default='smc')
    p.add_argument('--trust-cache', action='store_true')
    p.add_argument('--root-match-volume-uuid', type=uuid.UUID,
                   help='Match a published IOMedia volume UUID after UFS qualification')
    p.add_argument('--data-ramdisk', action='store_true',
                   help='Hand a dense APFS Data seed to the standard XNU RAMDisk path')
    p.add_argument('--unique-chip-id', type=lambda v: int(v, 0), default=None,
                   help='/chosen/unique-chip-id (8 bytes) and --chip-id (4 bytes) seed XNU IOPlatformUUID')
    p.add_argument('--chip-id', type=lambda v: int(v, 0), default=None)
    p.add_argument('--ipad-identity', action='store_true',
                   help='Present the iPad7,1 / J120 platform identity from the official profile')
    p.add_argument('--text-fixup', action='append', default=[],
                   help='Signed-text fixup <name>,<offset>,<original>,<replacement>; repeatable')
    args = p.parse_args()

    if (args.unique_chip_id is None) != (args.chip_id is None):
        p.error('--unique-chip-id and --chip-id must be supplied together')
    if args.unique_chip_id is not None and not (0 < args.unique_chip_id < 1 << 64 and 0 < args.chip_id < 1 << 32):
        p.error('--unique-chip-id must fit 8 bytes and --chip-id 4 bytes, both nonzero')

    if args.dram_size < 0x10000000 or args.owned_memory_size < 0x10000000:
        p.error('The handoff window must be at least 256 MiB')

    for fixup in args.text_fixup:
        if not TEXT_FIXUP.fullmatch(fixup) or len(fixup) >= 160:
            p.error(f'malformed --text-fixup: {fixup!r}')

    u32 = lambda x: struct.pack('<I', x)
    u64 = lambda x: struct.pack('<Q', x)

    if args.cpu_regs == '8':
        cpu_nodes = [
            node(f'cpu{index}', [
                ('state', b'running\0' if index == 0 else b'waiting\0'),
                ('reg', u32(reg)),
                ('device_type', b'cpu\0'),
                ('compatible', compatible),
                ('timebase-frequency', u32(TIMEBASE_FREQUENCY)),
                ('cluster-type', u32(cluster[0])),
            ])
            for index, (reg, compatible, cluster) in enumerate(CPUS)
        ]
    else:
        reg, compatible, _ = CPUS[0]
        cpu_nodes = [node('cpu0', [
            ('state', b'running\0'), ('reg', u32(reg)),
            ('device_type', b'cpu\0'), ('compatible', compatible),
            ('timebase-frequency', u32(TIMEBASE_FREQUENCY)),
        ])]

    children = [
        # The UFS controller sits at the same address as the reference board; the
        # driver matches on this node so the block class can publish userdata.
        node('ufshc', [
            ('compatible', b'qcom,sm8650-ufshc\0qcom,ufshc\0jedec,ufs-2.0\0'),
            ('reg', u32(0) + u32(0x1d84000) + u32(0) + u32(0x3000)),
            ('#address-cells', u32(2)), ('#size-cells', u32(2)),
        ], [
            node('ufsphy', [
                ('compatible', b'qcom,sm8650-qmp-ufs-phy\0qcom,sm8550-qmp-ufs-phy\0'),
                ('reg', u32(0) + u32(0x1d87000) + u32(0) + u32(0x1000)),
            ]),
        ]),
        node('chosen', [
            ('random-seed', os.urandom(64)),
            ('osenvironment', b'main\0'),
            *([('ephemeral-storage', u32(1))] if args.data_ramdisk else []),
            ('dram-base', u64(DRAM_BASE)), ('dram-size', u64(args.dram_size)),
            ('darwinboot-memory-size', u64(args.owned_memory_size)),
            ('crypto-hash-method', b'sha2-384\0'),
            *([('certificate-production-status', u32(0)),
               ('effective-production-status-ap', u32(0)),
               ('certificate-security-mode', u32(1)),
               ('effective-security-mode-sep', u32(1))] if args.ipad_identity else []),
            *([('unique-chip-id', u64(args.unique_chip_id)),
               ('chip-id', u32(args.chip_id))] if args.unique_chip_id is not None else []),
            *([('root-matching', ('<dict><key>IOProviderClass</key><string>IOMedia</string>'
               '<key>IOPropertyMatch</key><dict><key>UUID</key><string>' +
               str(args.root_match_volume_uuid).upper() + '</string></dict></dict>\0').encode())]
              if args.root_match_volume_uuid else []),
            ('amfi-only-platform-code', u32(1)),
            *([('text-fixups', b''.join(fixup.encode() + b'\0' for fixup in args.text_fixup))]
              if args.text_fixup else []),
            *nvram_proxy()],
            [node('memory-map', ([('RAMDisk', bytes(16))] if args.data_ramdisk else []) +
                                 ([('TrustCache', bytes(16))] if args.trust_cache else [])),
             node('manifest-properties')]),
        node('cpus', children=cpu_nodes),
        *([node('psci', [('compatible', b'arm,psci-1.0\0'),
                         ('method', args.psci_method.encode() + b'\0')])]
          if args.cpu_regs == '8' else []),
        node('defaults', [('sleep-disabled', u32(1)), ('kern.maxvnodes', u32(66560))]),
        node('options'),
        node('buttons', [
            ('compatible', b'buttons\0'),
            ('device_type', b'buttons\0'),
            ('button-names', b'hold\0voldown\0volup\0'),
            ('home-button-type', u32(2)),
        ]),
        node('product', [
            ('product-name', b'iPad Pro (12.9-inch) (2nd generation)\0' if args.ipad_identity else b'OnePlus Pad Pro\0'),
            ('model', b'iPad7,1\0' if args.ipad_identity else b'OPD2404\0'),
            *([('target-type', b'J120\0'),
               ('product-description', b'iPad Pro (12.9-inch) (2nd generation)\0'),
               ('artwork-device-idiom', b'pad\0'),
               ('artwork-display-gamut', b'P3\0'),
               ('compatible-device-fallback', b'iPad6,7\0'),
               ('artwork-device-subtype', u32(2732)),
               ('artwork-scale-factor', u32(2)),
               ('thin-bezel', u32(1)),
               ('product-id', PRODUCT_ID)] if args.ipad_identity else [])],
            [node('audio', [('wireless-splitter', u32(1))])] if args.ipad_identity else []),
        node('arm-io', [('device_type', b'arm-io\0'), ('#address-cells', u32(2)),
                       ('#size-cells', u32(2)),
                       ('ranges', struct.pack('<QQQ', 0, 0x17000000, 0x08000000))],
             [node('intc', [('compatible', b'arm,gic-v3\0'),
                ('reg', struct.pack('<4Q', 0x100000, 0x10000, 0x180000, 0x200000)),
                ('redistributor-stride', u64(0x40000))])]),
    ]

    root_properties = [
        ('model', b'iPad7,1\0' if args.ipad_identity else b'OnePlus-Pad-Pro\0'),
        *([('target-type', b'J120\0')] if args.ipad_identity else []),
        ('compatible', (b'J120AP\0' if args.ipad_identity else b'') +
                       b'qcom,pineapple-mtp\0qcom,pineapple\0qcom,pineapplep\0'),
        ('#address-cells', u32(2)), ('#size-cells', u32(2)),
    ]
    tree = node('device-tree', root_properties, children)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(tree)
    print(f'caihong ADT: {len(tree)} bytes; {len(cpu_nodes)} CPU(s); '
          f'{len(args.text_fixup)} text fixup(s); ipad_identity={args.ipad_identity}')


if __name__ == '__main__':
    main()
