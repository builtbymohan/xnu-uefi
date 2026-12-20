# SPDX-License-Identifier: BSD-2-Clause
# Part of the Darwin kernel project (github.com/cxvccxv/darwin)
"""The phone's USB controller: which one holds adb now, where it is, and what OpenDuet needs to run it (Platform/
OpenDuet/Usb.h, Musb.h, Dwc3.h).

A driver of Android's cannot be taken over: it is compiled for that one kernel. What can be taken from the phone is what
the driver is told: the controller Android's adb runs on (/sys/class/udc), its registers, its PHY's and the clocks' (the
device tree). From these the steps are put together that switch its clock and its PHY on, and they go into the image
(config.plist, UEFI > Usb), as the payload's entry "usb-driver"; the controller's own protocol is OpenDuet's.

A step is a line:
    write ADDRESS VALUE            a 32-bit register, written
    change ADDRESS MASK VALUE      its bits of MASK made VALUE, the others as they were
    until ADDRESS MASK VALUE       waited for: its bits of MASK are VALUE. If they never are, the port is not started
    wait MICROSECONDS
"""
from __future__ import annotations

import re
import struct

from Library import OcDeviceTreeLib as fdt

ENTRY = 'usb-driver'            # the payload's entry (15 characters at most)
MAGIC, VERSION = b'ODUS', 2
MUSB, DWC3 = 'MUSB', 'DWC3'
KINDS = {MUSB: 1, DWC3: 2}      # struct usb_recipe's kind (OpenDuet, Usb.h)
HEAD = struct.Struct('<4sIIIQQII')      # magic, version, kind, steps, the controller's registers, its IOMMU's (or 0), its
                                        # stream there, 0
STEP = struct.Struct('<IIQII')          # what, mask, address, value, 0
WRITE, CHANGE, WAIT, UNTIL = 1, 2, 3, 4
STEPS_MOST = 128
WAIT_MOST = 100_000             # microseconds

# Every MediaTek phone with a MUSB gets a driver: where its controller, its PHY and its clock units are is the tree's. Only
# which bits of a clock unit are the port's is in no tree: here for the chips whose clock drivers in Linux say it, each as
# steps (unit, offset, value) to write. For any other the clocks stay as the bootloader left them: it uses the port itself,
# for its download mode.
MT6765_CLOCKS = (('topckgen', 0x98, 1 << 23), ('topckgen', 0x94, 1 << 16), ('topckgen', 0x04, 1 << 22), ('infracfg', 0x84, 1 << 8))
MT6735_CLOCKS = (('topckgen', 0x68, 1 << 23), ('pericfg', 0x10, 1 << 10))
CLOCKS = {'mt6765': MT6765_CLOCKS, 'mt6762': MT6765_CLOCKS, 'mt6735': MT6735_CLOCKS, 'mt6737': MT6735_CLOCKS}
CLOCK_UNITS = ('infracfg', 'topckgen', 'pericfg')

# The same for Qualcomm's chips, whose USB 3 controller is Synopsys's DWC3: offsets in the global clock controller (GCC) of
# what belongs to the phone's main port, after Linux's gcc-*.c. A row: the power domain's register (the controller's reset is
# the one before it), the bus's branches, the controller's, its sleep clock's, the UTMI's, the HS PHY's reset, the UTMI's own
# source. The controller's source is right behind the UTMI's branch, on every one of them.
QCOM_NEW = (0xf004, (0xf07c, 0xf080), 0xf010, 0xf018, 0xf01c, 0x12000, 0xf038)
QCOM_6115 = (0x1a004, (0x1a084, 0x1a080, 0x1d008), 0x1a010, 0x1a014, 0x1a018, 0x1c000, 0x1a034)
QCOM_7150 = (0xf004, (0x502c, 0x8201c, 0x6a004), 0xf010, 0xf014, 0xf018, 0x26000, 0xf034)
QCOM_845 = (0xf004, (0x502c, 0x8201c, 0x6a004), 0xf00c, 0xf010, 0xf014, 0x12000, 0xf030)
QCOM_CLOCKS = {
    'kona': QCOM_NEW, 'sm8250': QCOM_NEW, 'lahaina': QCOM_NEW, 'sm8350': QCOM_NEW, 'yupik': QCOM_NEW, 'sm7325': QCOM_NEW,
    'sc7280': QCOM_NEW,
    'kalama': (0x39004, (0x39088, 0x3908c), 0x39018, 0x39024, 0x39028, 0x12000, 0x39044),
    'waipio': (0x49004, (0x49084, 0x49088), 0x49018, 0x49020, 0x49024, 0x22000, 0x49040),
    'sm8150': (0xf004, (0xf078, 0xf07c), 0xf010, 0xf014, 0xf018, 0x12000, 0xf034),
    'sm6150': (0xf004, (0xf078, 0xf07c, 0x6a004), 0xf010, 0xf014, 0xf018, 0xd000, 0xf034),
    'sdmmagpie': QCOM_7150, 'sm7150': QCOM_7150, 'atoll': QCOM_7150, 'sm7125': QCOM_7150, 'sc7180': QCOM_7150,
    'lagoon': (0x1a004, (0x1101c, 0x3e010), 0x1a00c, 0x1a014, 0x1a018, 0x1d000, 0x1a034),
    'trinket': (0x1a004, (0x1a084, 0x1d008), 0x1a010, 0x1a014, 0x1a018, 0x1c000, 0x1a034),
    'bengal': QCOM_6115, 'sm6115': QCOM_6115,
    'blair': (0x1a004, (0x1a084, 0x1d008), 0x1a010, 0x1a014, 0x1a018, 0x1c000, 0x1a034),
    'sdm845': QCOM_845, 'sdm670': QCOM_845, 'sdm710': QCOM_845,
    'sdm660': (0xf004, (0x5018, 0xf03c, 0x6a004), 0xf008, 0xf00c, 0xf010, 0x12000, 0xf028),
    'msm8998': (0xf004, (0x5018, 0x82024, 0x6a004), 0xf008, 0xf00c, 0xf010, 0x12000, 0xf028),
}
QCOM_CLOCKS.update({'sm8550': QCOM_CLOCKS['kalama'], 'sm8450': QCOM_CLOCKS['waipio'], 'sm6350': QCOM_CLOCKS['lagoon'], 'sm6125': QCOM_CLOCKS['trinket'],
                    'sm6375': QCOM_CLOCKS['blair'], 'sdm636': QCOM_CLOCKS['sdm660'], 'sdm630': QCOM_CLOCKS['sdm660'],
                    # cliffs (SM8635, the 8s Gen 3): gcc-cliffs.c has the USB block at kalama's offsets, register for register
                    'cliffs': QCOM_CLOCKS['kalama'], 'sm8635': QCOM_CLOCKS['kalama']})
# the switch of the eUSB2 PHY's reference clock, in the unit its tree calls tcsrcc
# (cliffs: chenfeng's own tcsrcc-pineapple.ko puts tcsr_usb2_clkref_en at 0xb1118 from 0x1f40000,
# i.e. 0x1ff1118 -- the same physical register as upstream sm8650's 0x1fc0000 + 0x31118. Reading
# 0x1f40000 + 0x31118 = 0x1f71118 was 0x80000 too low and hung the phone; skipping it left cold
# boot from boot_a without eUSB2 ref_clk so DCTL_CSFTRST stayed stuck at 0x40f00000.)
EUSB2_REFERENCE = {'kalama': 0x15118, 'sm8550': 0x15118, 'cliffs': 0xb1118, 'sm8635': 0xb1118}
GPLL0_FIFTH = 0x109             # a source's settings: GPLL0 (600 MHz on all of them) / 5
QSCRATCH = 0xf8800              # Qualcomm's own registers around the controller
SNPS, QUSB, QUSB_V2 = 'qcom,usb-hsphy-snps-femto', 'qcom,qusb2phy', 'qcom,qusb2phy-v2'
EUSB2 = 'qcom,usb-snps-eusb2-phy'
PHY_AT = 0x800                  # the USB 2 port's registers in its PHY's block


class UsbError(RuntimeError):
    pass


# --- the steps ------------------------------------------------------------------------------------------------------
def phy_steps(phy: int) -> list[str]:
    """MediaTek's USB 2 PHY (its first version) out of the state the bootloader or Android left it in, as a device that has
    the cable in. The session and VBUS are forced on: there is nobody to ask for them without Android's charger driver."""
    def change(at: int, mask: int, value: int = 0) -> str:
        return f'change {phy + at:#x} {mask:#x} {value:#x}'
    return ['wait 50',
            change(0x1c, 1 << 12),
            change(0x68, 1 << 26), change(0x6c, 1 << 16), change(0x20, 3 << 8),         # (the pins: USB's, not the UART's)
            change(0x68, 1 << 18),                                                      # (out of its sleep)
            change(0x68, 0x00ba3cf4),                                                   # (nothing of the line forced)
            change(0x18, 1 << 23), change(0x18, 1 << 20, 1 << 20), change(0x18, 0xff << 24, 0x40 << 24),
            'wait 800',
            change(0x6c, 0x3f3f, 0x3f2f),                                               # (a session, VBUS there, a device)
            change(0x18, 0xf << 4, 0xf << 4)]


def clock_steps(chip: str, units: dict[str, int]) -> list[str]:
    out = [f'write {units[unit] + at:#x} {value:#x}' for unit, at, value in CLOCKS.get(chip, ()) if unit in units]
    return out + ['wait 100'] if out else []


def qcom_clock_steps(gcc: int, row: tuple, gdsc: int) -> list[str]:
    """The controller's power, its reset, its clocks. The power and the two clocks its registers need are waited for: a
    register with none may never answer, and the UEFI would hang there."""
    _, bus, master, sleep, utmi, _, utmi_source = row
    out = power_steps(gdsc) + [f'change {gdsc - 4:#x} 0x1 0x1', 'wait 200', f'change {gdsc - 4:#x} 0x1 0x0', 'wait 200']
    for source, setting in ((utmi + 4, GPLL0_FIFTH), (utmi_source, 1)):
        at = gcc + source
        out += [f'change {at + 4:#x} 0x10371f {setting:#x}', f'change {at:#x} 0x1 0x1', f'until {at:#x} 0x1 0x0']
    out += [f'change {gcc + branch:#x} 0x1 0x1' for branch in (*bus, master, sleep, utmi)]
    return out + [f'until {gcc + branch:#x} 0x80000000 0x0' for branch in (master, utmi)]


def power_steps(gdsc: int) -> list[str]:
    return [f'change {gdsc:#x} 0x1 0x0', f'until {gdsc:#x} 0x80000000 0x80000000']


def pairs(node: fdt.Node, name: str) -> list[tuple[int, int]]:
    """A PHY's settings as Qualcomm's trees have them: VALUE OFFSET, VALUE OFFSET; as (offset, value)."""
    cells = node.cells(name)
    if len(cells) % 2 or any(at % 4 or at >= 0x400 for at in cells[1::2]):
        raise UsbError(f'{name} is not pairs of a value and a register')
    return list(zip(cells[1::2], cells[::2]))


def snps_steps(phy: int, node: fdt.Node) -> list[str]:
    """Synopsys's femto PHY (7 nm and newer), in the order Linux's phy-qcom-snps-femto-v2.c has, with the phone's own
    settings."""
    def change(at: int, mask: int, value: int = 0) -> str:
        return f'change {phy + at:#x} {mask:#x} {value:#x}'
    return [change(0x94, 2, 2), change(0x50, 2, 2), change(0x54, 0x70), change(0x58, 0x20, 0x20), change(0xa0, 3, 2),
            change(0x58, 0x10, 0x10), change(0x60, 1, 1),
            *(f'write {phy + at:#x} {value:#x}' for at, value in pairs(node, 'qcom,param-override-seq')),
            change(0x5c, 1, 1), change(0x64, 0xc, 0xc), change(0x3c, 1, 1), change(0x54, 4), change(0x50, 2),
            change(0x64, 8), change(0x94, 2), 'wait 100']


def eusb2_steps(phy: int, node: fdt.Node, crystal: int) -> list[str]:
    """Synopsys's eUSB2 PHY (8 Gen 2 and newer), in the order Linux's phy-qcom-snps-eusb2.c has. CRYSTAL: the phone's, in Hz;
    the PHY gets half of it. The repeater between this PHY and the socket is a part of the power chip, behind a bus of its
    own: it stays as the bootloader left it."""
    def change(at: int, mask: int, value: int = 0) -> str:
        return f'change {phy + at:#x} {mask:#x} {value:#x}'
    settings = {19_200_000: (0x00, 0x90, 0x01), 38_400_000: (0x40, 0xc8, 0x00)}.get(crystal // 2)
    if settings is None:
        raise UsbError(f'its eUSB2 PHY\'s clock is of {crystal // 2} Hz, and what to set for that is not known')
    select, low, high = settings
    return [change(0x94, 2, 2), change(0x50, 2, 2), 'wait 10', change(0x54, 9, 9), change(0x130, 4, 4), change(0x98, 0x40),
            change(0xb8, 1, 1),
            change(0x54, 0x70, select), change(0x5c, 0xff, low), change(0x60, 0xff, high),      # (its PLL, for that clock)
            change(0x58, 0xfe, 2), change(0x68, 0xff, 0x21), change(0x6c, 0xdf, 0x50), change(0x70, 7),
            change(0x64, 0x10, 0x10),
            change(0x7c, 0x7f, 0x48), change(0x78, 0xf8, 0x18),                                 # (the line's levels)
            *(f'write {phy + at:#x} {value:#x}' for at, value in pairs(node, 'qcom,param-override-seq')),
            change(0x64, 0xc, 0xc), change(0x3c, 1, 1), change(0x54, 2, 2), change(0x54, 4), change(0x50, 2),
            change(0x64, 8), 'wait 100']


def crystal_of(root: fdt.Node) -> int:
    """The phone's crystal, from which all its clocks come: "xo_board" in the tree. 76.8 MHz on every chip with an eUSB2 PHY."""
    for _, node in root.walk():
        if re.fullmatch(r'xo[-_]board(-clk)?', node.name) and node.cell('clock-frequency'):
            return node.cell('clock-frequency')
    return 76_800_000


def eusb2_reference(root: fdt.Node, regs, chip: str, phy: fdt.Node) -> list[str]:
    """The PHY's reference clock let through to it; [] where the switch's place is not known: it stays as it was left."""
    paths, at = phandles(root), EUSB2_REFERENCE.get(chip)
    for cell in phy.cells('clocks'):
        unit = paths.get(cell)
        if at and unit and any('tcsrcc' in c for c in root.find(unit).compatible()) and regs.get(unit):
            base, size = regs[unit][0]
            if at < size:
                return [f'change {base + at:#x} 0x1 0x1', 'wait 10']
    return []


def qusb_steps(phy: int, node: fdt.Node, second: bool, differential: bool) -> list[str]:
    """Qualcomm's own PHY (QUSB2) of the older chips: off, the phone's settings, on, its PLL waited for."""
    settings = pairs(node, 'qcom,qusb-phy-init-seq')
    if not settings:
        raise UsbError('the tree has no settings of its PHY (qcom,qusb-phy-init-seq)')
    written = [f'write {phy + at:#x} {value:#x}' for at, value in settings]
    if second:
        places = node.cells('qcom,qusb-phy-reg-offset')
        power, state = (places[2], places[1]) if len(places) == 12 else (0x210, 0x1a0)
        return [f'change {phy + power:#x} 0x1 0x1', *written, f'change {phy + power:#x} 0x1 0x0', 'wait 150',
                f'until {phy + state:#x} 0x1 0x1']
    return [f'change {phy + 0xb4:#x} 0x23 0x23', *written, f'change {phy + 0xb4:#x} 0x1 0x0', 'wait 150',
            f'change {phy + 4:#x} 0x80 {0 if differential else 0x80:#x}', 'wait 100', f'until {phy + 0x38:#x} 0x20 0x20']


def around_steps(base: int) -> list[str]:
    """Qualcomm's registers around the controller: the USB 3 PHY, which nobody started, is not its clock; the cable is in."""
    at = base + QSCRATCH
    return [f'change {at + 8:#x} 0x100 0x100', 'wait 200', f'change {at + 8:#x} 0x9 0x9', 'wait 200',
            f'change {at + 8:#x} 0x100 0x0', f'change {at + 0x30:#x} 0x1000000 0x1000000',
            f'change {at + 0x10:#x} 0x10100000 0x10100000']


# --- the phone -------------------------------------------------------------------------------------------------------
READ = ('for u in /sys/class/udc/*; do [ -e "$u" ] || continue; d=$(readlink -f "$u/device"); n=; '
        'while [ -n "$d" ] && [ "$d" != /sys ] && [ "$d" != / ]; do '
        'if [ -e "$d/of_node" ]; then n=$(readlink -f "$d/of_node"); break; fi; d=${d%/*}; done; '
        'echo "UDC ${u##*/} STATE $(cat "$u/state" 2>/dev/null | tr " " -) NODE $n"; done')


def seen(text: str) -> list[dict]:
    """What READ, run on the phone, said: each controller that can be a device, with its state and its node in the tree."""
    out = []
    for match in re.finditer(r'^UDC (\S+) STATE ?(\S*) NODE ?(\S*)$', text, re.M):
        node = match.group(3)
        out.append({'name': match.group(1), 'state': match.group(2),
                    'node': '/' + node.split('/base/', 1)[1] if '/base/' in node else ''})
    # (the one the cable is in first)
    return sorted(out, key=lambda each: each['state'] not in ('configured', 'addressed', 'default'))


def phandles(root: fdt.Node) -> dict[int, str]:
    return {node.cell(key): path for path, node in root.walk() for key in ('phandle', 'linux,phandle') if node.cell(key)}


def clock_units(root: fdt.Node, regs, node: fdt.Node) -> dict[str, int]:
    """The registers of the clock units NODE's clocks come from, by their kind; those its clocks do not name, by the tree."""
    paths, found = phandles(root), {}
    named = [paths[cell] for cell in node.cells('clocks') if cell in paths]
    for path in named + sorted(regs):
        unit = root.find(path)
        if unit is None or not regs.get(path):
            continue
        words = ' '.join([unit.name, *unit.compatible()]).lower()
        for key in CLOCK_UNITS:
            if re.search(rf'\b(mt\d+-)?{key}(_ao|-ao)?\b', words):
                found.setdefault(key, regs[path][0][0])
    return found


def what_it_is(node: fdt.Node | None, name: str = '') -> str:
    words = ' '.join([*(node.compatible() if node else []), node.name if node else '', name]).lower()
    if re.search(r'dwc3|qcom,dwc-usb3|qcom,.*ssusb', words):
        return 'DWC3'
    if re.search(r'mtu3|mediatek,\S*(usb3|ssusb)|mediatek,mt\d+-xhci', words):
        return 'MTU3'
    if re.search(r'mediatek,\S*(usb20|usb0)|musb', words):
        return MUSB
    if re.search(r'dwc2|s3c.*otg|exynos\d+-usb2|ci_?hdrc|qcom,hsusb-otg', words):
        return 'USB 2 (not MediaTek\'s)'
    return ''


def driver(root: fdt.Node, regs, held: list[dict]) -> dict:
    """The USB record of the profile: {'controller', 'base', 'node', 'chip', 'steps', ...} for a controller OpenDuet has a
    driver for, or {'why': ...}: what was found, and why there is none. HELD: what READ saw on the phone."""
    names = [(each['node'], each['name'], each['state']) for each in held if each['node'] and root.find(each['node'])]
    if not names:
        # (nothing in /sys, a dump from Android without root, or an older kernel: by the tree alone)
        names = [(path, '', '') for path, node in root.walk() if node.enabled() and regs.get(path) and what_it_is(node) in KINDS]
    if not names:
        kinds = sorted({what_it_is(None, each['name']) or each['name'] for each in held}
                       | {what_it_is(node) for path, node in root.walk() if regs.get(path) and node.enabled()} - {''})
        driven = [kind for kind in kinds if kind in KINDS]
        return {'why': f'its controller is a {driven[0]}, but the phone\'s tree does not say where' if driven
                else f'its controller is a {", ".join(kinds)}, and {DRIVEN}' if kinds
                else 'no USB controller was found in the phone\'s tree'}
    path, name, state = names[0]
    node = root.find(path)
    kind = what_it_is(node, name)
    if kind not in KINDS:
        return {'why': f'its controller ({name or node.name}) is a {kind or "kind not known here"}, and {DRIVEN}'}
    try:
        found = (musb if kind == MUSB else dwc3)(root, regs, path)
    except UsbError as error:
        return {'why': f'{path}: {error}'}
    return {'controller': kind, 'state': state, **found}


DRIVEN = 'OpenDuet drives MediaTek\'s MUSB and Qualcomm\'s DWC3'


def musb(root: fdt.Node, regs, path: str) -> dict:
    node, places = root.find(path), regs.get(path) or []
    if len(places) < 2:
        raise UsbError('no registers of a PHY beside its own')
    words = ' '.join([*node.compatible(), *root.compatible()]).lower()
    chip = next(iter(re.findall(r'mediatek,(mt\d{4})', words)), '')
    if not chip:
        raise UsbError(f'a MUSB, but not MediaTek\'s ({", ".join(node.compatible())}): its PHY is another')
    clocks = clock_steps(chip, clock_units(root, regs, node))
    return {'base': places[0][0], 'node': path, 'chip': chip, 'clocks': bool(clocks),
            'steps': clocks + phy_steps(places[1][0] + PHY_AT)}


def dwc3(root: fdt.Node, regs, path: str) -> dict:
    """Qualcomm's: the node with its clocks and power ("ssusb") and, in it, Synopsys's, which names the PHYs."""
    outer = path
    while outer and not any(c.startswith('qcom,dwc-usb3') for c in root.find(outer).compatible()):
        outer = outer.rpartition('/')[0]
    if not outer or not regs.get(outer):
        raise UsbError('a DWC3, but not in Qualcomm\'s block: its clocks and its PHY are others')
    node, paths, base = root.find(outer), phandles(root), regs[outer][0][0]

    def named(cells: list[int]) -> list[str]:
        return [paths[cell] for cell in cells if cell in paths]
    # the PHY of USB 2
    inner = [child for child in node.children if child.cells('usb-phy')] + [node]
    kinds, phy = [], None
    for each in named(inner[0].cells('usb-phy')):
        kind = next((k for k in (SNPS, EUSB2, QUSB_V2, QUSB) if k in root.find(each).compatible()), None)
        kinds += root.find(each).compatible()
        if kind and regs.get(each) and phy is None:
            names, phy = root.find(each).strings('reg-names'), each
            which = next((i for i, n in enumerate(names) if n in ('hsusb_phy_base', 'eusb2_phy_base', 'qusb_phy_base')), 0)
            phy_base, phy_kind = regs[each][min(which, len(regs[each]) - 1)][0], kind
    if phy is None:
        raise UsbError(f'its USB 2 PHY is none known here ({", ".join(kinds) or "the tree names none"})')
    # its power, and the clock controller
    supply = [each for each in named(node.cells('USB3_GDSC-supply')) if regs.get(each)]
    gcc = next((regs[each][0][0] for each in named(node.cells('resets')[:1] + node.cells('clocks')[:1]) if regs.get(each)), 0)
    words = ' '.join([*root.compatible(), *(c for each in named(node.cells('resets')[:1]) for c in root.find(each).compatible())])
    chip = next((c for c in QCOM_CLOCKS if re.search(rf'(?<![a-z0-9]){c}(?![0-9])', words.lower())), '')
    row = QCOM_CLOCKS.get(chip)
    gdsc = regs[supply[0]][0][0] if supply else gcc + row[0] if gcc and row else 0
    known = bool(row and gcc and gdsc == gcc + row[0])          # (the phone's main port, not its second one)
    steps = qcom_clock_steps(gcc, row, gdsc) if known else power_steps(gdsc) if gdsc else []
    if phy_kind == EUSB2:
        steps += eusb2_reference(root, regs, chip, root.find(phy))
    if known:
        steps += [f'change {gcc + row[5]:#x} 0x1 0x1', 'wait 150', f'change {gcc + row[5]:#x} 0x1 0x0', 'wait 100']
    if phy_kind == SNPS:
        steps += snps_steps(phy_base, root.find(phy))
    elif phy_kind == EUSB2:
        steps += eusb2_steps(phy_base, root.find(phy), crystal_of(root))
    else:
        scheme = root.find(phy).string('qcom,phy-clk-scheme')
        steps += qusb_steps(phy_base, root.find(phy), phy_kind == QUSB_V2,
                            scheme == 'cml' if scheme else chip in ('sdm660', 'sdm636', 'sdm630'))
    streams = node.cells('iommus') or inner[0].cells('iommus')
    iommu = [each for each in named(streams[:1]) if regs.get(each)]
    if not chip:
        chip = next((c.split(',', 1)[1] for c in root.compatible() if c.startswith('qcom,')), 'this chip')
    return {'base': base, 'node': outer, 'chip': chip, 'clocks': known, 'steps': steps + around_steps(base),
            **({'iommu': regs[iommu[0]][0][0], 'stream': streams[1]} if iommu and len(streams) > 1 else {})}


# --- the screen's layers ----------------------------------------------------------------------------------------------
def layers(root: fdt.Node, regs) -> list[int]:
    """MediaTek's display: the registers of the units that lay the pictures over each other (OVL), the main screen's. They
    say where the picture that is on the screen lies, whatever the tree says."""
    found = []
    for path, node in root.walk():
        words = [node.name.split('@', 1)[0], *(c.split(',', 1)[-1] for c in node.compatible())]
        for word in words:
            match = re.fullmatch(r'(?:mt\d+[-_])?disp[-_]ovl0?([-_]2l|0[-_]2l)?', word.lower())
            if match and regs.get(path) and node.enabled():
                found.append((bool(match.group(1)), regs[path][0][0]))
                break
    # (the one with four layers before the one with two)
    return [base for _, base in sorted(set(found))][:4]


# --- the payload's entry ------------------------------------------------------------------------------------------------
def step_of(line: str) -> tuple[int, int, int, int]:
    """A step's line as (what, mask, address, value). UsbError for one that is none."""
    words = line.split()
    try:
        numbers = [int(word, 0) for word in words[1:]]
    except ValueError:
        raise UsbError(f'"{line}": not a number') from None
    if words[:1] == ['wait'] and len(numbers) == 1 and 0 <= numbers[0] <= WAIT_MOST:
        return WAIT, 0, 0, numbers[0]
    if words[:1] == ['write'] and len(numbers) == 2:
        what, (address, value), mask = WRITE, numbers, 0xffffffff
    elif words[:1] in (['change'], ['until']) and len(numbers) == 3:
        what, (address, mask, value) = CHANGE if words[0] == 'change' else UNTIL, numbers
    else:
        raise UsbError(f'"{line}": a step is "write ADDRESS VALUE", "change ADDRESS MASK VALUE", '
                       '"until ADDRESS MASK VALUE" or "wait MICROSECONDS" '
                       f'(to {WAIT_MOST})')
    if not 0x1000 <= address < 1 << 40 or address % 4:
        raise UsbError(f'"{line}": {address:#x} is not a register\'s address')
    if not 0 <= value < 1 << 32 or not 0 <= mask < 1 << 32 or value & ~mask:
        raise UsbError(f'"{line}": the value has bits outside the mask, or more than 32')
    return what, mask, address, value


def entry(usb: dict) -> bytes:
    """config.plist's UEFI > Usb as the payload's entry; b'' where there is no driver. UsbError for what it cannot be."""
    if not usb or not usb.get('Controller'):
        return b''
    if usb['Controller'] not in KINDS:
        raise UsbError(f'Controller: {usb["Controller"]}; there is {", ".join(KINDS)}')
    base, steps = usb.get('Base', 0), usb.get('Steps', [])
    if not 0x1000 <= base < 1 << 40 or base % 0x1000:
        raise UsbError(f'Base: {base:#x} is not a controller\'s address')
    if len(steps) > STEPS_MOST:
        raise UsbError(f'Steps: {len(steps)}; {STEPS_MOST} at most')
    iommu, stream = usb.get('Iommu', 0), usb.get('Stream', 0)
    if iommu and not 0x1000 <= iommu < 1 << 40 or iommu % 0x1000 or not 0 <= stream < 1 << 16:
        raise UsbError(f'Iommu, Stream: {iommu:#x}, {stream:#x} are not an IOMMU\'s address and a stream of 16 bits')
    out = HEAD.pack(MAGIC, VERSION, KINDS[usb['Controller']], len(steps), base, iommu, stream, 0)
    for line in steps:
        what, mask, address, value = step_of(line)
        out += STEP.pack(what, mask, address, value, 0)
    return out
