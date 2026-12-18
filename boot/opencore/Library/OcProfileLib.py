"""What a dump says about the phone, as one profile: who it is, its chip, its memory and screen, how it boots, and
what a Darwin EFI for it still lacks. Every value says where it came from."""
from __future__ import annotations

import json
import re
import struct
from pathlib import Path

from . import OcAvbLib as avb, OcBootImageLib as bootimg, OcDeviceTreeLib as fdt, OcDarwinLib as darwin_lib, OcLkLib as lk, OcSocLib as socs, OcUsbLib

DEVICES = json.loads((Path(__file__).resolve().parents[1] / 'Include/Devices.json').read_text())
APPLE = {'name': 'iPhone 11', 'model': 'iPhone12,1', 'system': 'iOS'}
BUILDS = {'24B119': '27.2', '23G90': '26.6.2'}
SPLASH_LABELS = ('cont_splash_region', 'splash_region', 'cont_splash_mem', 'disp_rdump_region', 'display reserved',
                 'framebuffer', 'mtkfb', 'fb_reserve')      # (the last three: MediaTek's trees)


def slug(text: str) -> str:
    return re.sub(r'[^a-z0-9-]+', '-', (text or '').lower()).strip('-')


# The codename, where Android or the bootloader says it, the surest first. Some makers build one system or one vendor
# partition for many phones, and it says its own name there (Xiaomi's "mivendor"): that is no phone's, and is passed over.
NAMED = ('ro.product.vendor.device', 'ro.product.odm.device', 'ro.product.device', 'ro.build.product', 'ro.boot.hwname',
         'ro.product.product.device', 'ro.product.system.device')
SHARED = re.compile(r'(mi(vendor|system|product|odm)|missi|mssi|qssi|gsi|generic|vendor|common|twrp)([_-]\w+)*', re.I)


def names_of(props: dict) -> list[str]:
    """Every name of the phone itself its properties have, the surest first."""
    found = [props.get(key, '').strip() for key in NAMED]
    return list(dict.fromkeys(name for name in found if name and not SHARED.fullmatch(name)))


def codename(props: dict) -> str:
    """The phone's codename; where there are only shared ones, the first of those; '' for none."""
    return slug(next(iter(names_of(props) or [props[key] for key in NAMED if props.get(key)]), ''))


def known(name: str) -> dict:
    entry = DEVICES.get(name, {})
    return entry if isinstance(entry, dict) else {}


def number(value):
    return int(value, 0) if isinstance(value, str) else value


# --- the tree --------------------------------------------------------------------------------
def regs_by_path(root: fdt.Node) -> dict[str, list[tuple[int, int]]]:
    """reg of every node, read with its parent's #address-cells and #size-cells."""
    out = {}

    def visit(node, path, cells):
        for child in node.children:
            here = f'{path}/{child.name}' if path != '/' else f'/{child.name}'
            if 'reg' in child.props:
                out[here] = child.regs(*cells)
            own = (child.cell('#address-cells', 2), child.cell('#size-cells', 1))
            visit(child, here, own)
    visit(root, '/', (root.cell('#address-cells', 2), root.cell('#size-cells', 1)))
    return out


def splash(root: fdt.Node, regs) -> tuple[int, int] | None:
    reserved = root.find('/reserved-memory')
    if reserved is None:
        return None
    for child in reserved.children:
        words = (child.name + ' ' + child.string('label')).lower()
        if any(label in words for label in SPLASH_LABELS):
            found = regs.get(f'/reserved-memory/{child.name}')
            if found:
                return found[0]
    return None


def mediatek_screen(root: fdt.Node) -> tuple[int, int] | None:
    """(address, bytes kept) of the screen MediaTek's LK lit, from what it tells its kernel in /chosen: one record as it lay
    in its memory, or, in newer ones, a property each. OpenDuet reads the same on the phone (Swift/Board.swift)."""
    chosen = root.find('/chosen')
    record = chosen.props.get('atag,videolfb', b'') if chosen else b''
    if len(record) >= 20:
        base, _, _, size = struct.unpack_from('<Q3I', record)
    elif chosen:
        base = (chosen.cell('atag,videolfb-fb_base_h', 0) << 32) | chosen.cell('atag,videolfb-fb_base_l', 0)
        size = chosen.cell('atag,videolfb-vramSize', 0)
    else:
        return None
    return (base, size) if base else None


def cpus(root: fdt.Node) -> dict:
    node = root.find('/cpus')
    if node is None:
        return {}
    cores = [c for c in node.children if c.string('device_type') == 'cpu' or c.name.startswith('cpu@')]
    if not cores:
        return {}
    # in the order of their MPIDR, which is the cores' numbering (/proc/device-tree gives them in any order)
    cores.sort(key=lambda c: c.cells('reg') or [0])
    capacities = [c.cell('capacity-dmips-mhz', 0) for c in cores]
    lowest = min(capacities) if any(capacities) else 0
    small = sum(1 << i for i, cap in enumerate(capacities) if cap and cap == lowest and cap != max(capacities))
    ids = [c.cells('reg')[-1] if c.cells('reg') else 0 for c in cores]
    shift = 8 if any(i & 0xff00 for i in ids) and not any(i & 0xff for i in ids) else 0
    out = {'cores': len(cores), 'core_shift': shift}
    if small:
        out['small_cores'] = small
    # (the psci node is at the top in Linux's trees and under /soc or elsewhere in some vendors')
    method = next((n.string('method') for _, n in root.walk() if n.name.split('@')[0] == 'psci' and n.string('method')), '')
    if method:
        out['psci'] = method
    return out


def first_compatible(root: fdt.Node, regs, patterns) -> tuple[str, list] | None:
    """The first node switched on whose compatible matches, else the first at all (a tree may leave the block off
    that the bootloader turns on, and its address is the same)."""
    hits = [(path, node) for path, node in root.walk() if path in regs and
            any(any(re.fullmatch(p, c) for p in patterns) for c in node.compatible())]
    for path, node in sorted(hits, key=lambda hit: not hit[1].enabled()):
        return path, regs[path]
    return None


def reserved(root: fdt.Node, regs) -> list[tuple[str, int, int]]:
    """The reserved-memory carve-outs Android's tree has: (label or name, base, size)."""
    out = []
    node = root.find('/reserved-memory')
    for child in node.children if node else []:
        for base, size in regs.get(f'/reserved-memory/{child.name}', [])[:1]:
            if size:
                out.append((child.string('label') or child.name.split('@', 1)[0], base, size))
    # (Qualcomm's trees from before /reserved-memory, the LK phones' of Linux 3.10: pairs of cells in a node of any name,
    # and the memory node's children. OpenDuet.c, read_tree, reads the same)
    for path, node in root.walk():
        for prop in ('qcom,memblock-remove', 'qcom,memblock-reserve'):
            cells = node.cells(prop)
            out += [(node.name.split('@', 1)[0], base, size) for base, size in zip(cells[::2], cells[1::2]) if size]
        if path.count('/') == 2 and path.startswith('/memory'):
            out += [(node.string('label') or node.name.split('@', 1)[0], base, size)
                    for base, size in regs.get(path, []) if base and size]
    return sorted(out, key=lambda r: r[1])


def ram(root: fdt.Node, regs) -> list[tuple[int, int]]:
    """The RAM the tree says there is, as (base, end), ranges that meet made one. Empty for a tree the bootloader has not
    filled in (a stock image's)."""
    found = sorted((base, base + size) for path, pairs in regs.items()
                   if path.count('/') == 1 and path.startswith('/memory') for base, size in pairs if size)
    out: list[tuple[int, int]] = []
    for base, end in found:
        if out and base <= out[-1][1]:
            out[-1] = (out[-1][0], max(end, out[-1][1]))
        else:
            out.append((base, end))
    return out


def payload_room(root: fdt.Node, regs, base: int = 0xF0000000, size: int = 0x04000000) -> str:
    """Why the payload cannot go to BASE on the phone of this tree, or ''."""
    there = ram(root, regs)
    if there and not any(b <= base and base + size <= e for b, e in there):
        return 'the phone has no RAM there (it has ' + ', '.join(f'{b:#x} to {e:#x}' for b, e in there) + ')'
    for name, b, s in reserved(root, regs):
        if b < base + size and b + s > base:
            return f'the phone reserves it ({name})'
    return ''


def atomics(cpuinfo: str) -> bool | None:
    """Whether every core has ARMv8.1's atomic instructions, which the kernel is built with. None: not told (an empty
    file, or a 32-bit Android's, which lists the features of 32-bit programs)."""
    features = [line.split(':', 1)[1].split() for line in cpuinfo.splitlines()
                if line.startswith('Features') and ':' in line]
    if not features or not all('asimd' in f for f in features):
        return None
    return all('atomics' in f for f in features)


# --- the profile -----------------------------------------------------------------------------
class ProfileError(ValueError):
    """The folder is not a dump OpenCore can read."""


def profile(dump: Path) -> dict:
    try:
        props = json.loads((dump / 'props.json').read_text())
    except FileNotFoundError:
        raise ProfileError(f'{dump}: not a dump (no props.json); opencore dump makes one') from None
    except ValueError as error:
        raise ProfileError(f'{dump / "props.json"}: not readable JSON ({error})') from None
    try:
        manifest = json.loads((dump / 'manifest.json').read_text()) if (dump / 'manifest.json').is_file() else {}
    except ValueError:
        manifest = {}
    try:
        root = fdt.parse_dtb((dump / 'dtb/android.dtb').read_bytes()) if (dump / 'dtb/android.dtb').is_file() else None
    except fdt.TreeError:
        root = None                         # (a damaged tree: read as none, and the report asks for a dump again)
    regs = regs_by_path(root) if root else {}
    compatible = root.compatible() if root else []
    msm = root.cell('qcom,msm-id') if root else None
    name = codename(props)
    soc, soc_from = socs.identify(props, compatible, msm)
    p = {
        'codename': name,
        'maker': props.get('ro.product.manufacturer', ''),
        'model': props.get('ro.product.model', ''),
        'marketname': props.get('ro.product.marketname', '') or props.get('ro.product.vendor.marketname', ''),
        'android': props.get('ro.build.version.release', ''),
        'first_api': int(props.get('ro.product.first_api_level', '0') or 0),
        'fingerprint': props.get('ro.build.fingerprint', ''),
        'qualcomm': socs.is_qualcomm(props, compatible),
        'vendor': socs.vendor(props, compatible),
        'soc': soc, 'soc_from': soc_from,
        'soc_name': socs.NAMES.get(soc or '', '') or (props.get('ro.soc.model', '') if soc and socs.vendor(props, compatible) in socs.TESTED else ''),
        'msm_id': msm,
        'root_dump': bool(manifest.get('root')),
        'boot': {'slot': props.get('ro.boot.slot_suffix', ''), 'ab': props.get('ro.build.ab_update') == 'true',
                 'unlocked': {'0': True, '1': False}.get(props.get('ro.boot.flash.locked', '')),
                 'verified_boot': props.get('ro.boot.verifiedbootstate', ''),
                 'dynamic_partitions': props.get('ro.boot.dynamic_partitions') == 'true'},
        'display': {}, 'memory': {}, 'cpus': cpus(root) if root else {}, 'blocks': {}, 'files': {},
    }
    # What the bootloader itself told the kernel (/chosen/bootargs, set by ABL) outweighs Android's properties, which
    # ROMs and root modules rewrite to pass integrity checks: orange means unlocked, whatever getprop says.
    chosen = (root.child('chosen') or fdt.Node()).string('bootargs') if root else ''
    state = re.search(r'androidboot\.verifiedbootstate=(\w+)', chosen)
    device_state = re.search(r'androidboot\.vbmeta\.device_state=(\w+)', chosen)
    if device_state or state:
        unlocked = (device_state.group(1) == 'unlocked') if device_state else state.group(1) == 'orange'
        if unlocked != p['boot']['unlocked']:
            p['boot']['android_says'] = {True: 'unlocked', False: 'locked', None: 'nothing'}[p['boot']['unlocked']]
        p['boot']['unlocked'] = unlocked
        p['boot']['unlocked_from'] = 'the bootloader (/chosen/bootargs)'
        if state:
            p['boot']['verified_boot'] = state.group(1)
    header = dump / 'boot/header.bin'
    # the os_version a boot image is to carry: the phone's own boot image's, else its Android and security patch
    p['boot']['os_version'] = bootimg.os_version_of(props.get('ro.build.version.release', ''),
                                                    props.get('ro.build.version.security_patch', ''))
    # the AVB footer a boot image is to carry: the phone's own boot image's properties (a Pixel's bootloader reads the
    # OS version there), else none
    # (DUMP/boot/boot.img: the stock boot image, put there by hand, for a dump made without root)
    stock = dump / 'boot/boot.img'
    if (dump / 'boot/avb.json').is_file():
        p['boot']['avb'] = json.loads((dump / 'boot/avb.json').read_text())
    elif stock.is_file():
        try:
            p['boot']['avb'] = avb.read_footer(stock.read_bytes())
        except avb.AvbError:
            pass
    if not header.is_file() and stock.is_file():
        header = stock
    if header.is_file():
        p['boot']['header_version'] = bootimg.header_version(header.read_bytes())
        p['boot']['page'] = bootimg.stock_page(header.read_bytes())
        p['boot']['os_version'] = bootimg.stock_os_version(header.read_bytes()) or p['boot']['os_version']
    with_header(p, header.read_bytes() if header.is_file() else b'', partition_names(dump))
    if (dump / 'display.json').is_file():
        p['display'].update(json.loads((dump / 'display.json').read_text()))
    if root:
        found, found_in = mediatek_screen(root), 'what LK told the kernel (/chosen, atag,videolfb)'
        if found is None:
            found, found_in = splash(root, regs), 'the device tree\'s splash region'
        if found:
            p['display']['framebuffer'] = found[0]
            p['display']['framebuffer_size'] = found[1]
            p['display']['framebuffer_from'] = found_in
        if p['vendor'] == socs.MEDIATEK and p['display'].get('width'):
            p['display']['stride'] = lk.mtk_line(p['display']['width'])
        for key, patterns in (('gic', [r'arm,gic-v3']),
                              ('gic_v2', [r'arm,gic-400', r'arm,cortex-a\d+-gic', r'qcom,msm-qgic2']),
                              ('ufs', [r'qcom,ufshc', r'qcom,.*-ufshc', r'mediatek,ufshci', r'mediatek,.*-ufshci']),
                              ('dsi0', [r'qcom,dsi-ctrl-hw-v.*', r'qcom,mdss-dsi-ctrl.*'])):
            hit = first_compatible(root, regs, patterns)
            if hit:
                p['blocks'][key] = [r[0] for r in hit[1][:2]]
        p['model_tree'] = root.string('model')
        held = json.loads((dump / 'usb.json').read_text()) if (dump / 'usb.json').is_file() else []
        p['usb'] = OcUsbLib.driver(root, regs, held)
        if p['vendor'] == socs.MEDIATEK:
            p['display']['layers'] = OcUsbLib.layers(root, regs)
        soc_node = root.find('/soc')
        spans = [(a, s) for path, rs in regs.items() if path.startswith('/soc/') and path.count('/') == 2
                 for a, s in rs if 0 < a < 0x40000000 and s]
        if spans:
            lo = min(a for a, _ in spans) & ~0xFFFFF
            hi = (max(a + s for a, s in spans) + 0xFFFFF) & ~0xFFFFF
            p['io_span'] = [max(lo, 0x100000), min(hi, 0x40000000)]
        del soc_node
    cpuinfo = (dump / 'proc/cpuinfo').read_text() if (dump / 'proc/cpuinfo').is_file() else ''
    p['cpus']['atomics'] = atomics(cpuinfo)
    cmdline = (dump / 'proc/cmdline').read_text() if (dump / 'proc/cmdline').is_file() else ''
    match = re.search(r'msm_drm\.dsi_display0=([^\s:]+)', cmdline)
    if match:
        p['display']['panel'] = match.group(1)
    meminfo = (dump / 'proc/meminfo').read_text() if (dump / 'proc/meminfo').is_file() else ''
    match = re.search(r'MemTotal:\s+(\d+) kB', meminfo)
    if match:
        p['memory']['total'] = int(match.group(1)) * 1024
    entry = dict(known(name))
    manifest_dev = darwin_lib.device_manifest(darwin_lib.find(None), name)
    if manifest_dev:
        for k in ('title', 'vendor', 'soc', 'framebuffer', 'cpus', 'display', 'bootargs', 'boot', 'apple'):
            if k in manifest_dev and (k not in entry or k in ('bootargs', 'display', 'boot')):
                entry[k] = manifest_dev[k]
    if entry.get('framebuffer') and 'framebuffer' not in p['display']:
        p['display']['framebuffer'] = number(entry['framebuffer'])
        p['display']['framebuffer_from'] = 'device product manifest' if manifest_dev.get('framebuffer') else 'Include/Devices.json'
    if isinstance(entry.get('display'), dict):
        for dk in ('width', 'height'):
            if dk in entry['display'] and dk not in p['display']:
                p['display'][dk] = entry['display'][dk]
    p['soc_family'] = socs.family(p['soc'])
    p['known'] = entry
    p['portable_bootargs'] = portable_bootargs(p['soc'], p['cpus'], entry)
    p['apple'] = entry.get('apple', APPLE)
    firmware = dump / 'firmware'
    p['files']['firmware'] = sum(1 for f in firmware.rglob('*') if f.is_file()) if firmware.is_dir() else 0
    p['files']['stock_dtb'] = (dump / 'dtb/stock.dtb').is_file()
    # where Darwin's loader looks for its payload: free RAM on the phone? (the tree's reserved regions)
    p['payload_free'] = None
    if root:
        p['payload_taken'] = payload_room(root, regs)
        p['payload_free'] = not p['payload_taken']
    p['files']['stock_lk'] = sorted(f.name for f in (dump / 'bootloader').glob('*.img')) if (dump / 'bootloader').is_dir() else []
    return p


def partition_names(dump: Path) -> list[str]:
    try:
        return list(json.loads((dump / 'partitions.json').read_text()))
    except (OSError, ValueError):
        return []


def with_header(p: dict, header: bytes, partitions: list[str]):
    """P with its bootloader, LK or ABL; and, for LK, what its boot images say that LK goes by (OcLkLib)."""
    boot = p['boot']
    boot['bootloader'], boot['bootloader_from'] = lk.bootloader_of(p['vendor'], p['soc'], partitions,
                                                                   lk.dt_size_of(header))
    if boot['bootloader'] != lk.LK or header[:8] != b'ANDROID!':
        return
    boot['addresses'] = lk.addresses_of(header)._asdict()
    page = bootimg.stock_page(header)
    boot['mediatek_header'] = bool(page) and header[page:page + 4] == lk.MTK_MAGIC
    boot['cmdline'] = lk.boot_words(bootimg.header_of(header)['cmdline']) if len(header) >= 1660 else ''


NO_PLATFORM = {
    socs.MEDIATEK: 'Darwin\'s kernel has no MediaTek platform yet: its drivers and boot path are Qualcomm\'s. The UEFI is '
                   'made for it (opencore recovery); this dump, the board draft and the firmware are the start of the rest',
    'samsung': 'Darwin\'s kernel has no Exynos platform yet. This dump and this report are a tester\'s: send REPORT.md',
    'google': 'Darwin\'s kernel has no Tensor platform yet (a Pixel\'s bootloader has `fastboot boot`). This dump and '
              'this report are a tester\'s: send REPORT.md. A Pixel before the 6 has a Snapdragon, and boots as any',
}


def checklist(p: dict, efi: Path | None = None) -> list[tuple[str, str, str]]:
    """(state, what, how): ok, MISSING (no boot without it), NOTE (it boots, with less)."""
    rows = []

    def add(ok, what, how, hard=True):
        rows.append(('ok' if ok else 'MISSING' if hard else 'NOTE', what, '' if ok else how))
    vendor = p.get('vendor')
    add(vendor in socs.SUPPORTED, f'a chip Darwin boots ({vendor or "unknown"})', NO_PLATFORM.get(vendor,
        'Darwin boots Qualcomm Snapdragon phones; MediaTek, Exynos and Tensor are dumped and drafted, other chips are not'))
    add(bool(p['soc']), f'the chip is known ({p["soc"] or "?"})', p['soc_from'])
    if p['maker'].lower() == 'samsung':
        add(False, 'fastboot boot', 'Samsung\'s bootloader has no fastboot (Download mode, Odin): a boot image there is '
            'flashed into the boot partition, which OpenCore never does')
    # (phones from before Android 7 or so have no property for it: not known is not locked)
    add(p['boot']['unlocked'] is True, 'an unlocked bootloader',
        ('Android reports it locked' if p['boot']['unlocked'] is False else 'Android does not say') +
        '. Check in fastboot ("fastboot getvar unlocked", "fastboot oem device-info"); unlocking is done with the '
        'maker\'s tool, erases the phone, and is your decision', hard=p['boot']['unlocked'] is False)
    add(bool(p['cpus'].get('cores')), 'the device tree', 'dump again with root (opencore dump --root)')
    add('framebuffer' in p['display'], 'the framebuffer\'s address (the loader knows the phone by it)',
        'the device tree had no splash region: dump with root, or read it from the loader\'s first line')
    # (what the kernel is built for: an LK phone starts OpenDuet and the loader, and its chip is mostly older than this)
    if p['cpus'].get('atomics') is not None:
        add(p['cpus']['atomics'], 'an ARMv8.2 processor (atomic instructions)',
            'the cores are ARMv8.0: OpenDuet and the loader run on them, Darwin\'s kernel does not')
    if p['blocks'].get('gic') or p['blocks'].get('gic_v2'):
        add(bool(p['blocks'].get('gic')), 'a GICv3 interrupt controller',
            'the phone has a GICv2: Darwin\'s kernel has no driver for it')
    if vendor == socs.MEDIATEK:
        add(bool(p['files'].get('stock_lk')), 'the stock bootloader (lk) read', 'dump with root (opencore dump --root)',
            hard=False)
    add(p['files'].get('stock_dtb'), f'the phone\'s own device trees, from its boot image ({p["boot"].get("bootloader", lk.ABL)} needs them)',
        'dump with root (opencore dump --root); without them the live tree is sent, which the bootloader may refuse',
        hard=False)
    if (p['boot'].get('header_version') or 0) >= 3:
        add(bool(p['boot'].get('avb')), 'the stock boot image\'s AVB footer (a Pixel\'s bootloader reads the OS '
            'version from it)', 'dump with root, or copy the stock boot.img to DUMP/boot/boot.img', hard=False)
    add(p.get('payload_free') is not False, 'free RAM at 0xF0000000 for the payload (where the loader looks)',
        f'{p.get("payload_taken") or "it is taken"}: Darwin\'s loader must be built with another PAYLOAD_BASE')
    add(p['files']['firmware'] > 0, 'the phone\'s firmware (GPU, Wi-Fi, sound)', 'the dump has none', hard=False)
    if efi is not None:
        for path, what, how in (('BOOT/BOOTAA64.EFI', 'the loader', 'Darwin: arch/arm64/boot/build.sh, or --loader FILE'),
                                ('OC/Kernel/kernel', 'the kernel', 'Darwin: kernel/build.sh, or --kernel FILE'),
                                ('OC/UEFI/OpenDuet.bin', 'OpenDuet, the UEFI OpenCore boots it with',
                                 'opencore build makes it: brew install llvm lld / sudo apt install clang lld llvm'),
                                ('OC/UEFI/device-tree.dtb', 'the device tree for the boot image', 'opencore build writes it')):
            add((efi / path).is_file(), what, how)
    return rows


def portable_bootargs(soc: str | None, cpus_info: dict, entry: dict) -> list[str]:
    """Derive portable Snapdragon boot-args when no explicit device profile overrides them."""
    if entry.get('bootargs'):
        return list(entry['bootargs'])
    args = ['-v', 'console_screen=1', 'console_scale=2', 'launchd_unsecure_cache=1']
    fam = socs.family(soc)
    cores = entry.get('cpus') or cpus_info.get('cores') or 1
    if cores > 1 and fam in ('sm8xxx', 'sm7xxx', 'sm6xxx', 'sdm8xx'):
        args.append(f'cpus={cores}')
    else:
        args.append('cpus=1')
    small = cpus_info.get('small_cores') or 0
    if small and cores > 4:
        # Pick the first performance core past the efficiency cluster mask cleanly.
        for idx in range(cores):
            if not (small & (1 << idx)):
                if idx > 0:
                    args.append(f'bootcpu={idx}')
                break
    args.append('thermal=0')
    return args


def profile_from_product(codename: str, darwin: Path | None = None, soc_override: str | None = None) -> dict:
    """Synthesize a portable OpenCore profile from device/*/<codename>/product.json, Devices.json, or an explicit SoC."""
    name = slug(codename)
    darwin = darwin_lib.find(darwin)
    entry = dict(known(name))
    manifest_dev = darwin_lib.device_manifest(darwin, name)
    for k in ('title', 'vendor', 'soc', 'framebuffer', 'cpus', 'display', 'bootargs', 'boot', 'apple'):
        if k in manifest_dev:
            entry[k] = manifest_dev[k]
    if not entry and soc_override:
        soc_id = socs.from_text(soc_override) or soc_override.strip().lower()
        entry = {'title': f'Snapdragon {name}', 'vendor': 'qcom', 'soc': soc_id, 'cpus': 8}
    elif soc_override:
        entry['soc'] = socs.from_text(soc_override) or soc_override.strip().lower()
    soc = entry.get('soc') or None
    if not name:
        raise ProfileError('missing device codename')
    if not entry:
        raise ProfileError(f'unknown device {name}: add device/*/{name}/product.json, pass --soc, or dump with opencore dump')
    display = dict(entry.get('display', {}))
    if entry.get('framebuffer') and 'framebuffer' not in display:
        display['framebuffer'] = number(entry['framebuffer'])
        display['framebuffer_from'] = 'device product manifest' if manifest_dev else 'Include/Devices.json'
    boot_meta = dict(entry.get('boot', {}))
    boot = {
        'slot': boot_meta.get('slot', ''),
        'ab': bool(boot_meta.get('ab', True)),
        'unlocked': True,
        'verified_boot': 'orange',
        'dynamic_partitions': bool(boot_meta.get('dynamic_partitions', True)),
        'header_version': boot_meta.get('header_version', 1),
        'page': boot_meta.get('page', 4096),
        'os_version': boot_meta.get('os_version', 0),
        'avb': boot_meta.get('avb'),
    }
    if boot_meta.get('bootloader'):
        boot['bootloader'], boot['bootloader_from'] = boot_meta['bootloader'], 'device product manifest'
    else:
        boot['bootloader'], boot['bootloader_from'] = lk.bootloader_of(socs.QUALCOMM, soc)
    if boot['bootloader'] == lk.LK and 'header_version' not in boot_meta:
        boot['header_version'] = 0
    cores = entry.get('cpus') or 8
    cpus_info = {'cores': cores, 'core_shift': 0, 'psci': 'smc'}
    return {
        'codename': name,
        'maker': entry.get('vendor', 'Qualcomm').capitalize(),
        'model': entry.get('title', name),
        'marketname': entry.get('title', name),
        'android': boot_meta.get('android', '14'),
        'first_api': boot_meta.get('first_api', 33),
        'fingerprint': '',
        'qualcomm': True,
        'vendor': socs.QUALCOMM,
        'soc': soc,
        'soc_from': 'device product manifest' if manifest_dev else 'Include/Devices.json',
        'soc_family': socs.family(soc),
        'soc_name': socs.NAMES.get(soc or '', 'Snapdragon'),
        'msm_id': None,
        'root_dump': False,
        'boot': boot,
        'display': display,
        'memory': {},
        'cpus': cpus_info,
        'blocks': {},
        'files': {'firmware': 0, 'stock_dtb': False, 'stock_lk': []},
        'known': entry,
        'portable_bootargs': portable_bootargs(soc, cpus_info, entry),
        'apple': entry.get('apple', APPLE),
        'payload_free': None,
    }
