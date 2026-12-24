#!/usr/bin/env python3
"""Build the caihong legacy display archive (GopFramebuffer + board probe + backlight).

Links the original IOMobileFramebufferLegacy lifecycle (GopFramebuffer's
NativeLegacyDisplay.cpp and NativeGOPPresenter.cpp) against the prelinked
original kexts, and adds the caihong probe and the KTZ8866 backlight service.

The original kext symbols are taken from the prelinked kernel this board
already produced (out/<device>/kernel/kernel.macho); every address is
re-proved against the actual original executable bytes before use.

Runs as an archive builder (cwd is the build tree, before the final link).
"""
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'build' / 'native-legacy-display'
OUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT / 'kits/XnuPrelink'))
from native_prelink import macho, backed_offset, exports  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from kernel_target import ARCH, IOS_VERSION, TRIPLE  # noqa: E402

if ARCH != 'arm64' or IOS_VERSION.split('.')[0] != '17':
    raise SystemExit('The legacy display ABI builder only supports arm64 iOS 17.')


def run(cmd, **kw):
    return subprocess.check_output([str(x) for x in cmd], timeout=1800, **kw)


def require(v, why):
    if not v:
        raise SystemExit(why)


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


# The audit and the bindings read build/xnu-prelink/native-owner-mobile-graphics-candidate.macho.
# This port's prelink step emits out/<device>/kernel/kernel.macho; reuse it.
candidate = ROOT / 'build/xnu-prelink/native-owner-mobile-graphics-candidate.macho'
if not candidate.exists():
    prelinked = ROOT.parent / 'kernel' / 'kernel.macho'
    record = ROOT.parent / 'kernel' / 'kernel.json'
    require(prelinked.is_file() and record.is_file(),
            f'No prelinked kernel at {prelinked}; run "unixnu build prelink" first')
    candidate.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(prelinked, candidate)
    shutil.copyfile(record, candidate.with_suffix('.json'))

print('display: audit original IOMobileGraphicsFamily', flush=True)
AUDIT = ROOT / 'build/display-analysis/mobile-graphics-legacy-abi.json'
AUDIT.parent.mkdir(parents=True, exist_ok=True)
FAMILY = 'com.apple.iokit.IOMobileGraphicsFamily'
FAMILY_TEXT_SHA = '2e044ee68c1650397e1435234ca6459206262e4c7ed709cb7131c6f664f9bd9b'
RUNTIME_SHA = '3044c2beff552911605994c0dc7aa73182066cbb5aed0b396999ceeb5a96da2b'
blob = candidate.read_bytes()
plan = json.loads(candidate.with_suffix('.json').read_text())
image = macho(blob)
require(hashlib.sha256(blob).hexdigest() == plan['candidate_sha256'] and
        plan['original_executable_sha256'].get(FAMILY) == FAMILY_TEXT_SHA,
        'Exact previously qualified original-family candidate')
names_all = {n: v for v, group in exports(blob, image).items() for n in group}


def audit_read(va, n):
    at = backed_offset(image['segments'], va, n, len(blob))
    return blob[at:at + n]


text = next(e for e in plan['extents'] if e['module'] == FAMILY and e['segment'] == '__TEXT_EXEC')
require(hashlib.sha256(audit_read(text['va'], text['size'])).hexdigest() ==
        plan['original_executable_sha256'][FAMILY],
        'Complete original executable remains unchanged')


def audit_vptr(pc):
    a, b, c = struct.unpack('<3I', audit_read(pc, 12))
    require(a & 0x9f00001f == 0x90000008 and b & 0xffc003ff == 0x91000108 and c == 0x91004108,
            'Actual constructor ADRP/ADD/vptr header')
    imm = ((a >> 5) & 0x7ffff) * 4 + ((a >> 29) & 3)
    if imm & (1 << 20):
        imm -= 1 << 21
    return (pc & ~4095) + (imm << 12) + ((b >> 10) & 4095) + 16


def audit_branch(pc):
    w = struct.unpack('<I', audit_read(pc, 4))[0]
    require(w & 0xfc000000 == 0x94000000, 'Actual direct constructor call')
    value = w & 0x3ffffff
    return pc + 4 * (value - (1 << 26) if value & (1 << 25) else value)


base_vptr = audit_vptr(0xfffffff00577b324)
service_vptr = audit_vptr(0xfffffff00577b51c)
legacy_vptr = audit_vptr(0xfffffff0057865d8)
require(audit_branch(0xfffffff0057865fc) == 0xfffffff00577b510 and
        audit_branch(0xfffffff00577b540) == 0xfffffff00577b318,
        'Actual protected Legacy -> Service -> Framebuffer constructor chain')
base = struct.unpack('<262Q', audit_read(base_vptr, 262 * 8))
service = struct.unpack('<262Q', audit_read(service_vptr, 262 * 8))
require([i for i, (a, b) in enumerate(zip(base, service)) if a != b] == [0, 1, 7],
        'Service adds no generic operational overrides')
legacy = struct.unpack('<358Q', audit_read(legacy_vptr, 358 * 8))
require(all(legacy) and audit_read(legacy_vptr + 358 * 8, 24) == bytes(24),
        'Exact nonnull method extent and next aligned vtable boundary')
pure_slots = [i for i, va in enumerate(legacy) if va == names_all['___cxa_pure_virtual']]
require(pure_slots == [211, 213, 245, 246, 306, 307, 337, 338, 345], 'Actual remaining abstract slots')
changed = [i for i, (a, b) in enumerate(zip(base, legacy)) if a != b]
require(len(changed) == 103 and [i for i in changed if i < 168] ==
        [0, 1, 7, 14, 21, 44, 79, 85, 86, 87, 111, 141, 155],
        'Actual original generic implementation overrides')
require(names_all['__ZN9IOService13newUserClientEP4taskPvjPP12IOUserClient'] == base[141],
        'Actual newUserClient override occupies the native four-argument ABI slot')
for i, va in enumerate(legacy):
    if i >= 168 and i not in pure_slots:
        require(text['va'] <= va < text['va'] + text['size'],
                'Original family owns inherited generic method')
AUDIT.write_text(json.dumps(dict(
    candidate_sha256=plan['candidate_sha256'], original_sha256=plan['original_sha256'],
    original_family_text_sha256=plan['original_executable_sha256'][FAMILY],
    runtime_metadata_checkpoint_sha256=RUNTIME_SHA,
    base_vptr=hex(base_vptr), service_vptr=hex(service_vptr), legacy_vptr=hex(legacy_vptr),
    legacy_instance_bytes=0x18a0, legacy_virtual_entries=358, abstract_slots=pure_slots,
    inherited_generic_changes=changed, source_service_operation_overrides=0,
    original_new_user_client=hex(legacy[141]), original_init=hex(legacy[21]),
    original_start=hex(legacy[86]),
    new_user_client_abi='IOService::newUserClient(task_t,void*,UInt32,IOUserClient**)',
    original_stop=hex(legacy[87]), original_client_initializer=hex(0xfffffff005776810),
    methods=[dict(slot=i, address=hex(va), abstract=i in pure_slots, prototype_qualified=False)
             for i, va in enumerate(legacy)],
    static_dispatch_audit=True, legacy_runtime_instance_created=False,
    backend_contract_complete=False, original_instructions_modified=False, desktop=False), indent=2) + '\n')
print('PASS: original Legacy has 358 slots with nine abstract leaves', flush=True)
audit = json.loads(AUDIT.read_text())
pure = audit['abstract_slots']
methods = audit['methods']

header = '''// SPDX-License-Identifier: BSD-2-Clause-Patent
// Opaque ABI storage for the exact original class, not source-level access
// to its private fields. The actual original metadata supplies its full
// Framebuffer/Service/IOService ancestry. Only qualified base prototypes may
// be called from source; opaque entries are original dispatch targets only.
#pragma once
#include <IOKit/IOService.h>
#include <libkern/libkern.h>
struct OriginalLegacySwapRequest;
// Original state request (skip/requested and skip/powered word pairs, then the changed flag) taken by the state setter.
struct OriginalLegacyStateRequest {uint32_t skipRequested,requested,skipPowered,powered;uint8_t changed;uint8_t pad[11];};
// Original field offsets: vsync client queue in the display; rectangles, layer masks (updated, disabled, background),
// options, dimensions and surfaces in a swap request.
static constexpr unsigned kLegacyVsyncClients=5592;
static constexpr unsigned kRequestRect0=17,kRequestRect1=81,kRequestMasks=792,kRequestOptions=804,kRequestDims=816,kRequestSurfaces=2624;
// Backend leaves: pure original slots the owned backend implements only as guards.
#define NATIVE_LEGACY_LEAVES(LEAF) LEAF(211) LEAF(245) LEAF(246) LEAF(306) LEAF(307) LEAF(338) LEAF(345)
class IOMobileFramebufferLegacy : public IOService {
 OSDeclareAbstractStructors(IOMobileFramebufferLegacy)
 unsigned char originalPrivate[0x18a0-sizeof(IOService)];
public:
 // Both fields are qualified by the complete original slot-249 getter.
 // This modifies this object's own mode state, never a vtable or executable.
 void installBootDimensions(uint32_t width,uint32_t height) {
  *reinterpret_cast<uint32_t *>(reinterpret_cast<unsigned char *>(this)+5808)=width;
  *reinterpret_cast<uint32_t *>(reinterpret_cast<unsigned char *>(this)+5812)=height;
 }
 const OriginalLegacySwapRequest *pendingSwapRequest() const {
  const OriginalLegacySwapRequest *request=nullptr;
  memcpy(&request,reinterpret_cast<const unsigned char *>(this)+5480,sizeof(request));return request;
 }
 const OriginalLegacySwapRequest *queuedAfter(const OriginalLegacySwapRequest *request) const {
  const OriginalLegacySwapRequest *next=nullptr;
  if(!request)return nullptr;
  memcpy(&next,reinterpret_cast<const unsigned char *>(request)+2960,sizeof(next));return next;
 }
 // The real normal scanout backend removes its pending head before calling
 // slot 295. Slot 312 is a discard path (terminal state 8), not presentation.
 // The queue is a tail queue (head at +5480, tail pointer at +5488, each request's next at +2960 and previous-link at +2968): taking the head
 // moves the next request, if a client already queued one behind it (int-132: swap 3 arrived during swap 2's GPU copy and the old
 // single-entry form refused to retire swap 2, so every wait on it stayed busy), up to the head. The original queue's reference
 // moves to the current-swap slot for the original completion body.
 bool activateOnlyPendingSwap(const OriginalLegacySwapRequest *request) {
  auto self=reinterpret_cast<unsigned char *>(this);
  auto bytes=reinterpret_cast<const unsigned char *>(request);
  const void *current=nullptr,*head=nullptr,*tail=nullptr,*next=nullptr,*previous=nullptr;
  memcpy(&current,self+5472,8);memcpy(&head,self+5480,8);memcpy(&tail,self+5488,8);
  if(!request || current || head!=request)return false;
  memcpy(&next,bytes+2960,8);memcpy(&previous,bytes+2968,8);
  if(previous!=self+5480)return false;
  if(next) {
   const void *link=self+5480;
   memcpy(const_cast<unsigned char *>(reinterpret_cast<const unsigned char *>(next))+2968,&link,8);
  } else if(tail!=bytes+2960)return false;
  memcpy(self+5472,&request,8);
  if(next) {memcpy(self+5480,&next,8);}
  else {const void *empty=nullptr,*emptyTail=self+5480;memcpy(self+5480,&empty,8);memcpy(self+5488,&emptyTail,8);}
  return true;
 }
 void free() override;
 bool init(OSDictionary *properties=nullptr) override;
 IOReturn setProperties(OSObject *) override;
 void systemWillShutdown(IOOptionBits) override;
 IOService *probe(IOService *,SInt32 *) override;
 bool start(IOService *) override;
 void stop(IOService *) override;
 IOWorkLoop *getWorkLoop() const override;
 IOReturn newUserClient(task_t,void *,UInt32,IOUserClient **) override;
 IOReturn setPowerState(unsigned long,IOService *) override;
'''
for i in range(168, 358):
    if i == 184:
        header += ' virtual bool isMainDisplay();\n'
    elif i == 188:
        header += ' virtual IOReturn getDotPitch(uint32_t *);\n'
    elif i == 213:
        header += ' virtual IOReturn supportedFrameInfo(uint32_t,uint32_t *,char *,uint32_t *)=0;\n'
    elif i == 249:
        header += ' virtual void getDisplayDimensions(uint32_t *,uint32_t *);\n'
    elif i == 290:
        header += ' virtual void kickSwapQueue();\n'
    elif i == 296:
        header += ' virtual bool validateSwap(const OriginalLegacySwapRequest *);\n'
    elif i == 295:
        header += ' virtual void completeCurrentSwap();\n'
    elif i == 337:
        header += ' virtual IOReturn collectCompletionReports(uint32_t,void *,uint32_t *,uint32_t)=0;\n'
    elif i == 288:
        header += ' virtual bool startHardware();\n'
    elif i == 354:
        header += ' virtual int applyStateRequest(OriginalLegacyStateRequest *,bool);\n'
    elif i == 301:
        header += ' virtual bool getRefreshAttributes(uint64_t *,bool);\n'
    elif i in pure:
        header += f' virtual __attribute__((noreturn)) void opaque{i}()=0;\n'
    else:
        header += f' virtual __attribute__((deprecated("Unclassified ABI: never call from source"))) void opaque{i}();\n'
header += '};\nstatic_assert(sizeof(IOMobileFramebufferLegacy)==0x18a0,"Actual original instance extent");\n'
(OUT / 'OriginalLegacyFramebufferABI.h').write_text(header)

print(run(['python3', ROOT / 'scripts/build-arm-driver.py', 'NativeLegacyDisplay'], text=True), end='')
obj = OUT / 'NativeLegacyDisplay.o'
raw = obj.read_bytes()
image = macho(raw)
st = next(p for c, p, _ in image['commands'] if c == 2)
sy, count, strings, _ = struct.unpack_from('<4I', raw, st + 8)
symbols = []
for i in range(count):
    ix, kind, section, _, va = struct.unpack_from('<IBBHQ', raw, sy + i * 16)
    symbols.append((raw[strings + ix:raw.index(b'\0', strings + ix)].decode(), va, kind))
vtable = next(va for name, va, _ in symbols if name == '__ZTV19NativeLegacyDisplay')
relocations = {}
for segment in image['segments']:
    for sec in segment['sections']:
        if sec['va'] <= vtable < sec['va'] + sec['size']:
            ro, rc = struct.unpack_from('<2I', raw, sec['command_offset'] + 56)
            for i in range(rc):
                offset, bits = struct.unpack_from('<2I', raw, ro + i * 8)
                if bits >> 27 & 1 and bits >> 28 == 0 and bits >> 25 & 3 == 3:
                    relocations[sec['va'] + offset] = symbols[bits & 0xffffff][0]
compiled = [relocations.get(vtable + 16 + i * 8) for i in range(358)]
require(all(compiled) and vtable + 16 + 358 * 8 not in relocations, 'Exact owned 358-entry vtable')

old = candidate.read_bytes()
old_image = macho(old)
names = {n: v for v, group in exports(old, old_image).items() for n in group}


def read(va, n):
    at = backed_offset(old_image['segments'], va, n, len(old))
    return old[at:at + n]


bindings = {'__ZN25IOMobileFramebufferLegacyC2EPK11OSMetaClass': 0xfffffff0057865cc,
            '__ZN25IOMobileFramebufferLegacyD2Ev': 0xfffffff005786618,
            '__ZN25IOMobileFramebufferLegacy10gMetaClassE': 0xfffffff006b35940,
            '__ZTV25IOMobileFramebufferLegacy': int(audit['legacy_vptr'], 16) - 16}
owned = []
native = []
for i, name in enumerate(compiled):
    expected = int(methods[i]['address'], 16)
    if name.startswith(('__ZN19NativeLegacyDisplay', '__ZNK19NativeLegacyDisplay')):
        owned.append(i)
        require(i in (0, 1, 7, 14, 84, 86, 87, 141, 155, 184, 188, 288, 290, 296, 301) or i in pure,
                'Only qualified own methods and guarded leaves override')
    elif '25IOMobileFramebufferLegacy' in name:
        require(i not in pure, 'No unresolved original abstract backend target')
        bindings[name] = expected
    else:
        require(i < 168 and names.get(name) == expected, 'Actual inherited native base symbol ' + str(i))
        native.append(i)
require(owned == sorted([0, 1, 7, 14, 84, 86, 87, 141, 155, 184, 188, 288, 290, 296, 301] + pure),
        'Exact owned method set')
undefined = {n for n, _, k in symbols if k == 1 and 'IOMobileFramebufferLegacy' in n}
require(undefined == set(bindings), 'All and only actual original-class imports qualified')

# Exact original IOSurface getters, independently observed through the real original swap request.
for name, address, field, wide in [
    ('descriptor', 0xfffffff004b9ead0, 48, True), ('width', 0xfffffff004b9ebbc, 88, True),
    ('height', 0xfffffff004b9ebc4, 96, True), ('stride', 0xfffffff004b9ebd4, 104, True),
    ('allocation', 0xfffffff004b9ebfc, 144, True), ('format', 0xfffffff004b9ebac, 128, False),
    ('planes', 0xfffffff004b9ebf4, 152, False)]:
    expected = (0xf9400000 if wide else 0xb9400000) | ((field // (8 if wide else 4)) << 10)
    require(read(address, 8) == struct.pack('<2I', expected, 0xd65f03c0), 'Exact original surface getter ' + name)
    bindings['_native_legacy_surface_' + name] = address

# The original display-refresh notification sender (self, timestamp, continuous host time, frame interval).
require(read(0xfffffff005796720, 16) == bytes.fromhex('ff0302d1fd7b07a9fdc30191a0831ff8') and
        read(0xfffffff005796830, 4) == bytes.fromhex('08ed4af9') and
        read(0xfffffff00579685c, 16) == bytes.fromhex('e2230091c3008052240080521684ff97') and
        read(0xfffffff005795fbc, 4) == bytes.fromhex('0ab182d2'),
        'Original vsync sender, its +5592 queue and six-word drop-allowed async send')
bindings['_native_legacy_vsync_notify'] = 0xfffffff005796720
require(int(methods[301]['address'], 16) == 0xfffffff00579ea5c and
        read(0xfffffff00579ea68, 8) == bytes.fromhex('888888d28888a0f2') and
        read(0xfffffff00579ec54, 4) == bytes.fromhex('08b544f9'),
        'Original slot-301 refresh words with the 1/60 s minimum, called by setDisplayRefreshProperties')
require(read(0xfffffff00579ebb8, 16) == bytes.fromhex('ff0302d1fd7b07a9fdc30191a0031ff8') and
        read(0xfffffff00579ed54, 16) == bytes.fromhex('086540f90173ff90218c0c9100013fd6'),
        'Original setDisplayRefreshProperties publishing IOMFBDisplayRefresh through setProperty')
bindings['_native_legacy_set_refresh_properties'] = 0xfffffff00579ebb8


def branch(pc):
    word = struct.unpack('<I', read(pc, 4))[0]
    require(word & 0xfc000000 == 0x94000000, 'Actual protected base call')
    value = word & 0x3ffffff
    return pc + 4 * (value - (1 << 26) if value & (1 << 25) else value)


require(branch(0xfffffff0057865fc) == 0xfffffff00577b510 and branch(0xfffffff005786630) == 0xfffffff00577b55c,
        'Original protected Legacy C2/D2 really call their original Service bases')
require(read(0xfffffff005787ef8, 16) == bytes.fromhex('080040f9088144f900013fd6e0000037'),
        'Original bool start_hardware() call and result check')
getter = int(methods[249]['address'], 16)
for offset, field in [(0x30, 5808), (0x58, 5812)]:
    require(struct.unpack('<I', read(getter + offset, 4))[0] == 0xb9400000 | ((field // 4) << 10) | (8 << 5) | 8,
            'Actual original width/height getter fields')
require(int(methods[295]['address'], 16) == 0xfffffff005795b88 and
        read(0xfffffff005795b98, 16) == bytes.fromhex('e00740f9280080520101001272d3ff97'),
        'Actual original slot-295 passes true to the normal current completion body')
require(read(0xfffffff00578aa7c, 24) == bytes.fromhex('080040f9084545f9030080d2e20303aa0400805200013fd6'),
        'Original completion calls optional report slot 337 with null outputs and zero limit')
require(read(0xfffffff005777e9c, 16) == bytes.fromhex('080040f908e142f900013fd6c0000036'),
        'Original isMainDisplay dispatch uses only self and tests boolean bit zero')

asm = OUT / 'original-bindings.S'
asm.write_text(''.join(f'.globl {name}\n.set {name}, {va:#x}\n' for name, va in sorted(bindings.items())))
sdk = run(['xcrun', '--sdk', 'iphoneos', '--show-sdk-path'], text=True).strip()
run(['xcrun', 'clang', '-target', TRIPLE, '-isysroot', sdk, '-c', asm, '-o', OUT / 'original-bindings.o'])
def llvm_tool(name):
    # The CI image ships LLVM in the keg-only llvm@20 formula (plain `llvm` has no
    # Intel bottle any more, so it is not installed); its bin directory is on PATH.
    found = shutil.which(name)
    if found:
        return found
    for formula in ('llvm@20', 'llvm'):
        prefix = run(['brew', '--prefix', formula], text=True).strip()
        candidate = Path(prefix) / 'bin' / name
        if candidate.is_file():
            return str(candidate)
    raise SystemExit(f'{name} is required on PATH or in a Homebrew LLVM prefix')


objcopy = llvm_tool('llvm-objcopy')
late = OUT / 'NativeLegacyDisplay.late.o'
run([objcopy, '--remove-section=__DATA,__mod_init_func',
     '--globalize-symbol=__GLOBAL__sub_I_NativeLegacyDisplay.cpp', obj, late])


def code(data, info):
    sec = next(s for g in info['segments'] for s in g['sections'] if s['name'] == '__text')
    return data[sec['fileoff']:sec['fileoff'] + sec['size']]


require(code(raw, image) == code(late.read_bytes(), macho(late.read_bytes())),
        'Only owned initializer section registration changes')

# Compile the board probe and backlight sources with the kernel's own flags.
r = json.loads((ROOT / 'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/iokit/DEVELOPMENT/IOPlatformExpert.cpo.json')
               .read_text().strip().rstrip(','))
cmd = []
args = r['arguments']
i = 0
probe_source = ROOT / 'kits/caihong/LegacyDisplayProbe.cpp'
while i < len(args):
    value = args[i]
    if value == r['file']:
        cmd.append(str(probe_source))
    elif value == '-o':
        cmd += ['-o', str(OUT / 'LegacyDisplayProbe.o')]
        i += 1
    elif value == '-Xclang' and args[i + 1].startswith('-W'):
        i += 1
    elif not value.startswith('-W'):
        cmd.append(value)
    i += 1
cmd += ['-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter', '-Wno-unnecessary-virtual-specifier',
        '-Wno-c99-designator', '-Wno-reorder-init-list', '-Wno-deprecated-enum-enum-conversion',
        '-I', str(ROOT / '.cache/xnu-work/osfmk'), '-I', str(ROOT / 'kits/caihong')]
run(cmd, cwd=r['directory'])


def variant(source, obj_path):
    return [str(source) if arg == str(probe_source) else str(obj_path) if arg == str(OUT / 'LegacyDisplayProbe.o') else arg
            for arg in cmd]


run(variant(ROOT / 'kits/caihong/BacklightProbe.cpp', OUT / 'BacklightProbe.o'), cwd=r['directory'])
backlight_obj = OUT / 'AppleARMBacklight.o'
run(variant(ROOT / 'kits/caihong/AppleARMBacklight.cpp', backlight_obj), cwd=r['directory'])
backlight_late = OUT / 'AppleARMBacklight.late.o'
run([objcopy, '--remove-section=__DATA,__mod_init_func',
     '--globalize-symbol=__GLOBAL__sub_I_AppleARMBacklight.cpp', backlight_obj, backlight_late])
require(code(backlight_obj.read_bytes(), macho(backlight_obj.read_bytes())) ==
        code(backlight_late.read_bytes(), macho(backlight_late.read_bytes())),
        'Owned backlight instructions unchanged by late init staging')

pr = json.loads((ROOT / 'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/osfmk/DEVELOPMENT/startup.o.json')
                .read_text().strip().rstrip(','))
geni_source = ROOT / 'kits/caihong/GeniI2c.c'
geni_obj = OUT / 'GeniI2c.o'
process_cmd = []
pa = pr['arguments']
j = 0
while j < len(pa):
    value = pa[j]
    if value == pr['file']:
        process_cmd.append(str(geni_source))
    elif value in ('-o', '-MF', '-MT', '-MJ'):
        if value == '-o':
            process_cmd += ['-o', str(geni_obj)]
        j += 1
    elif value == '-Xclang' and pa[j + 1].startswith('-W'):
        j += 1
    elif not value.startswith('-W'):
        process_cmd.append(value)
    j += 1
process_cmd += ['-Wall', '-Wextra', '-Werror', '-mgeneral-regs-only',
                '-I', str(ROOT / '.cache/xnu-work/osfmk'), '-I', str(ROOT / 'kits/caihong')]
run(process_cmd, cwd=pr['directory'])

compat_source = ROOT / 'kits/caihong/ShengCompat.c'
compat_obj = OUT / 'ShengCompat.o'
compat_cmd = [str(compat_source) if arg == str(geni_source) else str(compat_obj) if arg == str(geni_obj) else arg
              for arg in process_cmd]
run(compat_cmd, cwd=pr['directory'])

print(run(['python3', ROOT / 'scripts/build-arm-driver.py', 'NativeGOPPresenter'], text=True), end='')
gop = ROOT / 'build/native-gop-presenter'
gop_late = gop / 'NativeGOPPresenter.late.o'
run([objcopy, '--remove-section=__DATA,__mod_init_func',
     '--globalize-symbol=__GLOBAL__sub_I_NativeGOPPresenter.cpp',
     gop / 'NativeGOPPresenter.o', gop_late])
require(code((gop / 'NativeGOPPresenter.o').read_bytes(), macho((gop / 'NativeGOPPresenter.o').read_bytes())) ==
        code(gop_late.read_bytes(), macho(gop_late.read_bytes())),
        'Owned presenter instructions unchanged by late init staging')

archive = OUT / 'libNativeLegacyDisplay.late.a'
archive.unlink(missing_ok=True)
run(['xcrun', 'ar', 'rcs', archive, late, OUT / 'original-bindings.o', OUT / 'LegacyDisplayProbe.o',
     geni_obj, compat_obj, OUT / 'BacklightProbe.o', backlight_late, gop_late])

sources = [
    ROOT / 'drivers/GopFramebuffer/NativeLegacyDisplay.cpp',
    ROOT / 'drivers/GopFramebuffer/NativeLegacyRequest.h',
    ROOT / 'drivers/GopFramebuffer/NativeGOPWire.h',
    ROOT / 'drivers/GopFramebuffer/NativeGpuTrace.h',
    ROOT / 'drivers/GopFramebuffer/NativeHalfCodes.h',
    ROOT / 'drivers/GopFramebuffer/NativeLatchSchedule.h',
    ROOT / 'drivers/GopFramebuffer/NativeScanReturn.h',
    ROOT / 'drivers/GopFramebuffer/NativeSnapshotPin.h',
    ROOT / 'drivers/GopFramebuffer/NativeTimedPresent.h',
    ROOT / 'drivers/GopFramebuffer/NativeDpuBackend.h',
    ROOT / 'drivers/GopFramebuffer/NativeGOPPresenter.cpp',
    ROOT / 'kits/caihong/LegacyDisplayProbe.cpp',
    ROOT / 'kits/caihong/LidClamshell.h',
    ROOT / 'kits/caihong/AppleARMBacklight.cpp',
    ROOT / 'kits/caihong/BacklightProbe.cpp',
    ROOT / 'kits/caihong/GeniI2c.c',
    ROOT / 'kits/caihong/GeniI2c.h',
    ROOT / 'kits/caihong/ShengCompat.c',
    ROOT / 'scripts/build-caihong-legacy-display.py',
]
missing = [str(p.relative_to(ROOT)) for p in sources if not p.is_file()]
require(not missing, 'Display archive source missing: ' + ', '.join(missing))
(OUT / 'build-report.json').write_text(json.dumps(dict(
    source_sha256={str(p.relative_to(ROOT)): sha(p) for p in sources},
    generated_abi_sha256=sha(OUT / 'OriginalLegacyFramebufferABI.h'),
    original_candidate_sha256=sha(candidate),
    original_audit_sha256=sha(ROOT / 'build/display-analysis/mobile-graphics-legacy-abi.json'),
    compiled_object_sha256=sha(obj), late_object_sha256=sha(late),
    archive_sha256=sha(archive),
    bindings={n: hex(v) for n, v in bindings.items()}, virtual_entries=358, owned_entries=owned,
    inherited_native_entries=native,
    original_instructions_modified=False, driver_initialized=False, display_presented=False), indent=2) + '\n')
print(f'legacy display: {archive} {archive.stat().st_size} bytes; '
      f'{len(bindings)} original bindings; display and backlight not yet device-verified')
