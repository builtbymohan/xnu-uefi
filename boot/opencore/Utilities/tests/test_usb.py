"""The USB driver and the screen's address taken from the phone, whichever it is (OcUsbLib). The trees are made up after the
public sources of such phones' kernels; nothing of a phone's is here.

  python3 -m unittest discover -s Utilities/tests          from boot/opencore
"""
from __future__ import annotations

import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from Library import OcBootImageLib as bootimg  # noqa: E402
from Library import OcConfigurationLib as C  # noqa: E402
from Library import OcDeviceTreeLib as fdt  # noqa: E402
from Library import OcDuetLib, OcProfileLib, OcUsbLib  # noqa: E402
from Platform.OpenCore import OpenCore, OpenCoreBoot, OpenCoreBuild  # noqa: E402

SCREEN = 0x7E000000
SAID = ('UDC musb-hdrc STATE configured NODE /sys/firmware/devicetree/base/usb0@11200000\n')


def cells(*values: int) -> bytes:
    return struct.pack(f'>{len(values)}I', *values)


def wide(*values: int) -> bytes:
    return struct.pack(f'>{len(values)}Q', *values)


def phone(chip: str = 'mt6765', port: int = 0x11200000, phy: int = 0x11CC0000) -> fdt.Node:
    """The tree of a phone with that chip, what OpenCore reads of it."""
    root = fdt.Node()
    root.props = {'#address-cells': cells(2), '#size-cells': cells(2), 'model': chip.encode() + b'\0', 'compatible': b'mediatek,' + chip.encode() + b'\0'}

    def node(name: str, **props) -> fdt.Node:
        child = root.child(name, create=True)
        child.props = {key.replace('_', '-'): value for key, value in props.items()}
        return child
    node('memory', device_type=b'memory\0', reg=wide(0x40000000, 0x40000000))
    node('chosen').props = {'atag,videolfb': struct.pack('<Q3I', SCREEN, 1, 6000, 0x1800000) + b'panel\0'}
    node('topckgen@10000000', compatible=b'mediatek,topckgen\0syscon\0', reg=wide(0x10000000, 0x1000), phandle=cells(0x16))
    node('infracfg_ao@10001000', compatible=b'mediatek,infracfg_ao\0syscon\0', reg=wide(0x10001000, 0x1000), phandle=cells(0x17))
    node('pericfg@10003000', compatible=b'mediatek,pericfg\0syscon\0', reg=wide(0x10003000, 0x1000), phandle=cells(0x18))
    node(f'usb0@{port:x}', compatible=b'mediatek,' + chip.encode() + b'-usb20\0', reg=wide(port, 0x10000, phy, 0x10000),
         clocks=cells(0x17, 8, 0x16, 118, 0x16, 32))
    node('disp_ovl0@1400b000', compatible=b'mediatek,disp_ovl0\0', reg=wide(0x1400B000, 0x1000))
    node('disp_ovl0_2l@1400c000', compatible=b'mediatek,disp_ovl0_2l\0', reg=wide(0x1400C000, 0x1000))
    return root


FEMTO = {'compatible': b'qcom,usb-hsphy-snps-femto\0', 'reg-names': b'hsusb_phy_base\0',
         'qcom,param-override-seq': cells(0xe6, 0x6c, 0x8b, 0x70, 0x16, 0x74)}
EUSB2 = {'compatible': b'qcom,usb-snps-eusb2-phy\0', 'reg': cells(0x88e3000, 0x154, 0x88e2000, 4, 0xc276000, 4),
         'reg-names': b'eusb2_phy_base\0eud_enable_reg\0eud_detect_reg\0', 'clocks': cells(0x35, 0, 0x36, 3)}
QUSB_V2 = {'compatible': b'qcom,qusb2phy-v2\0', 'reg-names': b'qusb_phy_base\0efuse_addr\0',
           'qcom,qusb-phy-reg-offset': cells(0x240, 0x1a0, 0x210, 0x230, 0xa8, 0x254, 0x198, 0x27c, 0x280, 0x284, 0x288, 0x28c),
           'qcom,qusb-phy-init-seq': cells(0x23, 0x210, 0x03, 0x04, 0x7c, 0x18c)}
QUSB = {'compatible': b'qcom,qusb2phy\0', 'reg-names': b'qusb_phy_base\0', 'qcom,qusb-phy-init-seq': cells(0xf8, 0x80, 0xb3, 0x84)}
SAID_QCOM = 'UDC a600000.dwc3 STATE configured NODE /sys/firmware/devicetree/base/soc/ssusb@a600000/dwc3@a600000\n'


def snapdragon(chip: str = 'yupik', phy: dict = FEMTO, port: int = 0xA600000, gcc: int = 0x100000, gdsc: int = 0xF004,
               stream: int = 0xE0) -> fdt.Node:
    """The same of a Snapdragon: its controller in Qualcomm's block, the clock controller, the power domain, the PHY, the
    IOMMU, each named by the others."""
    root = fdt.Node()
    root.props = {'#address-cells': cells(2), '#size-cells': cells(2), 'model': chip.encode() + b'\0',
                  'compatible': b'qcom,' + chip.encode() + b'-mtp\0qcom,' + chip.encode() + b'\0'}
    root.child('memory', create=True).props = {'device_type': b'memory\0', 'reg': wide(0x80000000, 0x40000000)}
    soc = root.child('soc', create=True)
    soc.props = {'#address-cells': cells(1), '#size-cells': cells(1), 'ranges': b''}

    def node(parent: fdt.Node, name: str, props: dict) -> fdt.Node:
        child = parent.child(name, create=True)
        child.props = dict(props)
        return child
    node(soc, f'clock-controller@{gcc:x}', {'compatible': b'qcom,' + chip.encode() + b'-gcc\0', 'reg': cells(gcc, 0x1f0000),
                                            'phandle': cells(0x30)})
    node(soc, f'qcom,gdsc@{gcc + gdsc:x}', {'compatible': b'qcom,gdsc\0', 'reg': cells(gcc + gdsc, 4), 'phandle': cells(0x31)})
    node(soc, 'apps-smmu@15000000', {'compatible': b'qcom,qsmmu-v500\0', 'reg': cells(0x15000000, 0x100000, 0x150e2000, 0x20),
                                     'phandle': cells(0x32)})
    node(soc, 'hsphy@88e3000', {'reg': cells(0x88e3000, 0x400, 0x780000, 4), 'phandle': cells(0x33), **phy})
    block = node(soc, f'ssusb@{port:x}', {'compatible': b'qcom,dwc-usb3-msm\0', 'reg': cells(port, 0x100000), 'ranges': b'',
                                          '#address-cells': cells(1), '#size-cells': cells(1), 'resets': cells(0x30, 20),
                                          'clocks': cells(0x30, 5, 0x30, 6), 'USB3_GDSC-supply': cells(0x31),
                                          'iommus': cells(0x32, stream, 0)})
    node(block, f'dwc3@{port:x}', {'compatible': b'snps,dwc3\0', 'reg': cells(port, 0xe000), 'usb-phy': cells(0x33, 0x34)})
    return root


def dump(folder: Path, root: fdt.Node, said: str = SAID) -> dict:
    (folder / 'dtb').mkdir()
    (folder / 'dtb/android.dtb').write_bytes(fdt.to_dtb(root))
    (folder / 'display.json').write_text(json.dumps({'width': 720, 'height': 1600}))
    (folder / 'usb.json').write_text(json.dumps(OcUsbLib.seen(said)))
    (folder / 'partitions.json').write_text(json.dumps({'lk': {}, 'boot': {}, 'recovery': {}}))
    (folder / 'props.json').write_text(json.dumps({'ro.product.device': 'phone', 'ro.board.platform': 'mt6765',
                                                   'ro.hardware': 'mt6765', 'ro.product.manufacturer': 'Xiaomi'}))
    return OcProfileLib.profile(folder)


def config_of(p: dict) -> dict:
    return OpenCoreBuild.make_config(p, [], 'the live tree', [])


class Usb(unittest.TestCase):
    def profile(self, root: fdt.Node, said: str = SAID) -> dict:
        with tempfile.TemporaryDirectory() as work:
            return dump(Path(work), root, said)

    def test_the_driver_is_made_from_the_phone(self):
        p = self.profile(phone())
        usb = p['usb']
        self.assertEqual((usb['controller'], usb['base'], usb['state']), ('MUSB', 0x11200000, 'configured'))
        self.assertIn('write 0x10001084 0x100', usb['steps'])                   # its clock, in the unit the tree names
        self.assertIn('change 0x11cc086c 0x3f3f 0x3f2f', usb['steps'])          # its PHY, at the place the tree names
        self.assertTrue(any('answers adb' in line for line in OpenCore.usb_lines(p)))

    def test_another_address_makes_another_driver(self):
        root = phone()
        root.find('/usb0').props['reg'] = wide(0x11300000, 0x10000, 0x11DD0000, 0x10000)
        root.find('/infracfg_ao').props['reg'] = wide(0x10201000, 0x1000)
        usb = self.profile(root)['usb']
        self.assertEqual(usb['base'], 0x11300000)
        self.assertIn('write 0x10201084 0x100', usb['steps'])
        self.assertIn('change 0x11dd086c 0x3f3f 0x3f2f', usb['steps'])

    def test_every_mediatek_phone_with_a_musb_gets_one(self):
        for chip, port, phy, clock in (('mt6735', 0x11200000, 0x11210000, 'write 0x10003010 0x400'),
                                       ('mt6761', 0x11200000, 0x11CC0000, None), ('mt6768', 0x11200000, 0x11CC0000, None),
                                       ('mt6771', 0x11200000, 0x11F40000, None), ('mt9999', 0x11900000, 0x11910000, None)):
            with self.subTest(chip):
                p = self.profile(phone(chip, port, phy), '')
                usb, text = p['usb'], ' '.join(OpenCore.usb_lines(p))
                self.assertEqual((usb['chip'], usb['base'], usb['clocks']), (chip, port, clock is not None))
                self.assertIn(f'change {phy + 0x86c:#x} 0x3f3f 0x3f2f', usb['steps'])
                self.assertIn(clock, usb['steps'] + [None])
                self.assertEqual('is not known here' in text, clock is None)

    def test_without_sys_it_is_found_in_the_tree(self):
        self.assertEqual(self.profile(phone(), '')['usb']['node'], '/usb0@11200000')

    def test_a_snapdragon_gets_one_too(self):
        for said in (SAID_QCOM, '', 'UDC a600000.dwc3 STATE configured NODE \n'):
            p = self.profile(snapdragon(), said)
            usb = p['usb']
            self.assertEqual((usb['controller'], usb['base'], usb['iommu'], usb['stream'], usb['clocks']),
                             ('DWC3', 0xA600000, 0x15000000, 0xE0, True))
            steps = usb['steps']
            self.assertEqual(steps[:2], ['change 0x10f004 0x1 0x0', 'until 0x10f004 0x80000000 0x80000000'])
            # the tree has VALUE OFFSET
            self.assertIn('write 0x88e306c 0xe6', steps)
            # its registers only once their clocks are said to run
            last_clock = max(i for i, s in enumerate(steps) if s.startswith('until 0x10f0'))
            self.assertLess(last_clock, min(i for i, s in enumerate(steps) if ' 0xa6f88' in s or ' 0x88e3' in s))
            self.assertTrue(any('answers adb' in line for line in OpenCore.usb_lines(p)))
            config = config_of(p)
            self.assertEqual([e for e in C.check_config(config, kernel=False)[0] if 'Usb' in e], [])
            head = OcUsbLib.HEAD.unpack_from(OcUsbLib.entry(config['UEFI']['Usb']))
            self.assertEqual((head[2], *head[4:7]), (2, 0xA600000, 0x15000000, 0xE0))

    def test_every_generation_of_its_phy(self):
        usb = self.profile(snapdragon('sdmmagpie', QUSB_V2, stream=0x540), '')['usb']
        self.assertIn('until 0x88e31a0 0x1 0x1', usb['steps'])
        self.assertLess(usb['steps'].index('change 0x88e3210 0x1 0x1'), usb['steps'].index('write 0x88e318c 0x7c'))
        usb = self.profile(snapdragon('sdm660', QUSB, 0xA800000), '')['usb']
        self.assertIn('until 0x88e3038 0x20 0x20', usb['steps'])
        self.assertIn('change 0x88e3004 0x80 0x0', usb['steps'])
        other = {**FEMTO, 'compatible': b'qcom,usb-m31-eusb2-phy\0'}
        self.assertIn('usb-m31-eusb2-phy', self.profile(snapdragon('sun', other), '')['usb']['why'])
        self.assertIn('init-seq', self.profile(snapdragon('sdm660', {**QUSB, 'qcom,qusb-phy-init-seq': b''}), '')['usb']['why'])

    def kalama(self, crystal: int = 76_800_000, chip: str = 'kalama') -> fdt.Node:
        root = snapdragon(chip, EUSB2, gdsc=0x39004, stream=0x40)
        soc = root.find('/soc')
        soc.child('xo_board', create=True).props = {'compatible': b'fixed-clock\0', 'clock-frequency': cells(crystal)}
        soc.child('clock-controller@1fc0000', create=True).props = {
            'compatible': b'qcom,kalama-tcsrcc\0syscon\0', 'reg': cells(0x1fc0000, 0x30000), 'phandle': cells(0x36)}
        return root

    def test_the_eusb2_phy(self):
        """8 Gen 2 (issue 1, a Xiaomi 13): the PHY's reference clock before its reset, its reset before its settings, its
        settings while it is held, and let go last."""
        p = self.profile(self.kalama(), '')
        usb = p['usb']
        self.assertEqual((usb['controller'], usb['base'], usb['stream'], usb['clocks']), ('DWC3', 0xA600000, 0x40, True))
        steps = usb['steps']
        order = ['until 0x139004 0x80000000 0x80000000', 'until 0x139018 0x80000000 0x0', 'change 0x1fd5118 0x1 0x1',
                 'change 0x112000 0x1 0x1', 'change 0x112000 0x1 0x0', 'change 0x88e3050 0x2 0x2', 'change 0x88e3054 0x70 0x40',
                 'change 0x88e305c 0xff 0xc8', 'change 0x88e3050 0x2 0x0']
        self.assertEqual([steps.index(step) for step in order], sorted(steps.index(step) for step in order))
        self.assertTrue(any('answers adb' in line for line in OpenCore.usb_lines(p)))
        config = config_of(p)
        self.assertEqual([e for e in C.check_config(config, kernel=False)[0] if 'Usb' in e], [])
        self.assertTrue(OcUsbLib.entry(config['UEFI']['Usb']))

    def test_the_eusb2_phy_on_cliffs(self):
        """SM8635 (cliffs, a Xiaomi 14 Civi): kalama's USB clock offsets, and tcsr_usb2_clkref_en at
        0x1f40000 + 0xb1118 = 0x1ff1118 (from chenfeng's tcsrcc-pineapple.ko; same physical address
        as upstream sm8650's 0x1fc0000 + 0x31118). Never 0x1f71118 (0x80000 too low, hangs)."""
        root = self.kalama(chip='cliffs')
        root.find('/soc/clock-controller@1fc0000').props['reg'] = cells(0x1F40000, 0xC0000)
        usb = self.profile(root, '')['usb']
        self.assertEqual((usb['controller'], usb['base'], usb['chip'], usb['clocks']), ('DWC3', 0xA600000, 'cliffs', True))
        steps = usb['steps']
        self.assertFalse([s for s in steps if ' 0x1f7' in s or ' 0x1f5' in s])
        self.assertIn('change 0x1ff1118 0x1 0x1', steps)
        order = ['until 0x139004 0x80000000 0x80000000', 'change 0x1ff1118 0x1 0x1',
                 'change 0x112000 0x1 0x1', 'change 0x112000 0x1 0x0', 'change 0x88e3050 0x2 0x0']
        self.assertEqual([steps.index(step) for step in order], sorted(steps.index(step) for step in order))

    def test_the_eusb2_phys_clock(self):
        steps = self.profile(self.kalama(38_400_000), '')['usb']['steps']       # (half of it: 19.2 MHz)
        self.assertIn('change 0x88e305c 0xff 0x90', steps)
        self.assertIn('change 0x88e3060 0xff 0x1', steps)
        self.assertIn('not known', self.profile(self.kalama(50_000_000), '')['usb']['why'])
        # a chip whose clocks are not known: the PHY all the same, no clock guessed
        usb = self.profile(self.kalama(chip='pineapple'), '')['usb']
        self.assertFalse(usb['clocks'])
        self.assertIn('change 0x88e3050 0x2 0x0', usb['steps'])
        self.assertFalse([s for s in usb['steps'] if ' 0x1fd' in s or ' 0x112' in s])

    def test_clocks_only_where_they_are_known(self):
        # a chip not in the table, and the second port of one that is: the power by the tree, no clock guessed
        for root in (snapdragon('shima'), snapdragon('kona', port=0xA800000, gdsc=0x10004)):
            p = self.profile(root, '')
            self.assertFalse(p['usb']['clocks'])
            gcc = [s for s in p['usb']['steps'] if ' 0x1' in s[:10] and not s.startswith('wait')]
            self.assertEqual(len(gcc), 2)
            self.assertIn('is not known here', ' '.join(OpenCore.usb_lines(p)))

    def test_the_clock_table_is_of_one_kind(self):
        for chip, (gdsc, bus, master, sleep, utmi, reset, source) in OcUsbLib.QCOM_CLOCKS.items():
            with self.subTest(chip):
                self.assertTrue(gdsc < master < sleep < utmi < source)
                self.assertEqual(len({gdsc, *bus, master, sleep, utmi, utmi + 4, reset, source}), 7 + len(bus))

    def test_another_controller_is_refused_by_name(self):
        root = phone()
        root.children.remove(root.find('/usb0'))
        root.child('dwc3@a600000', create=True).props = {'compatible': b'snps,dwc3\0', 'reg': wide(0xA600000, 0x10000)}
        root.child('usb@11200000', create=True).props = {'compatible': b'mediatek,mtu3\0', 'reg': wide(0x11200000, 0x10000)}
        for said, why in (('', 'not in Qualcomm'),
                          ('UDC a600000.dwc3 STATE configured NODE /sys/firmware/devicetree/base/dwc3@a600000\n', 'not in Qualcomm'),
                          ('UDC 11200000.usb STATE configured NODE /sys/firmware/devicetree/base/usb@11200000\n', 'MTU3')):
            p = self.profile(root, said)
            self.assertIn(why, p['usb']['why'])
            self.assertIn('does not answer adb', ' '.join(OpenCore.usb_lines(p)))
            self.assertNotIn('Usb', config_of(p)['UEFI'])
        root.children = [n for n in root.children if not n.name.startswith(('dwc3', 'usb@'))]
        self.assertIn('does not say where', self.profile(root, 'UDC a600000.dwc3 STATE configured NODE \n')['usb']['why'])

    def test_the_one_with_the_cable_is_taken(self):
        said = ('UDC dummy STATE not-attached NODE \n' + SAID)
        self.assertEqual([each['name'] for each in OcUsbLib.seen(said)], ['musb-hdrc', 'dummy'])

    def test_into_the_config_and_the_payload(self):
        config = config_of(self.profile(phone()))
        errors, _ = C.check_config(config, kernel=False)
        self.assertEqual([e for e in errors if 'Usb' in e or 'Layers' in e], [])
        entry = OcUsbLib.entry(config['UEFI']['Usb'])
        magic, version, kind, count, base, iommu, _, _ = OcUsbLib.HEAD.unpack_from(entry)
        self.assertEqual((magic, version, kind, base, iommu), (b'ODUS', 2, 1, 0x11200000, 0))
        self.assertEqual(len(entry), OcUsbLib.HEAD.size + count * OcUsbLib.STEP.size)

    def test_a_bad_step_is_an_error(self):
        for line in ('write 0x1', 'poke 0x10000000 1', 'write 0x10000001 1', 'change 0x10000000 0x1 0x2', 'wait 9999999',
                     'write x 1', 'write 0x10000000 0x100000000'):
            config = config_of(self.profile(phone()))
            config['UEFI']['Usb']['Steps'].append(line)
            self.assertTrue(any('Usb' in e for e in C.check_config(config, kernel=False)[0]), line)

    def test_the_layers(self):
        config = config_of(self.profile(phone()))
        self.assertEqual(config['UEFI']['Output']['Layers'], [0x1400B000, 0x1400C000])
        head = bytearray(4096)
        head[56:60], head[0x40:0x44] = b'ARMd', b'ODCF'
        image = OcDuetLib.behind(bytes(head), bootimg.payload([('loader.efi', b'MZ' + bytes(100))]), OpenCoreBoot.screen_of(config))
        self.assertEqual(OcDuetLib.LAYERS.unpack_from(image, OcDuetLib.CONFIG_AT + OcDuetLib.CONFIG.size),
                         (0x1400B000, 0x1400C000, 0, 0))


if __name__ == '__main__':
    unittest.main()
