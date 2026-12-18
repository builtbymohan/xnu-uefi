"""tools/devicetree.py: a compiled tree read as its source, and what it says of a phone's radio and panel."""
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'tools'))
from devicetree import cells, dts_of, from_dts, parse_dts, strings     # noqa: E402


def blob(tree):
    """(name, {property: bytes}, [children]) as a flattened device tree."""
    names, body = bytearray(), bytearray()

    def node(name, props, children):
        body.extend(struct.pack('>I', 1) + name.encode() + b'\0')
        body.extend(b'\0' * (-len(body) % 4))
        for key, value in props.items():
            body.extend(struct.pack('>III', 3, len(value), len(names)) + value)
            body.extend(b'\0' * (-len(body) % 4))
            names.extend(key.encode() + b'\0')
        for child in children:
            node(*child)
        body.extend(struct.pack('>I', 2))

    node(*tree)
    body.extend(struct.pack('>I', 9))
    head = 40 + 16
    return struct.pack('>10I', 0xd00dfeed, head + len(body) + len(names), head, head + len(body), 40, 17, 16, 0,
                       len(names), len(body)) + bytes(16) + bytes(body) + bytes(names)


def u32(*numbers):
    return struct.pack(f'>{len(numbers)}I', *numbers)


def panel(name, low, high, **more):
    return (name, {'qcom,mdss-dsi-panel-name': name.encode() + b'\0', 'qcom,mdss-dsi-panel-type': b'dsi_video_mode\0',
                   'qcom,mdss-dsi-bl-pmic-control-type': b'bl_ctrl_dcs\0', 'qcom,mdss-dsi-bl-min-level': u32(low),
                   'qcom,mdss-dsi-bl-max-level': u32(high), **more}, [])


def rail(handle, resource):
    return ('rpmh-regulator-' + resource, {'qcom,resource-name': resource.encode() + b'\0'},
            [('regulator-' + resource, {'phandle': u32(handle)}, [])])


PHONE = ('', {}, [
    ('chosen', {'bootargs': b'a=1 msm_drm.dsi_display0=qcom,mdss_dsi_two:config0 b\0'}, []),
    ('reserved-memory', {}, [('wlan@9ae00000', {'reg': u32(0, 0x9ae00000, 0, 0x1900000), 'phandle': u32(0xb0)}, [])]),
    ('soc', {}, [
        rail(1, 'smpb7'), rail(2, 'smpb1'), rail(3, 'smpb8'),
        ('pinctrl@f000000', {'compatible': b'qcom,yupik-pinctrl\0', 'reg': u32(0xf000000, 0x1000000), 'gpio-controller': b''}, []),
        ('lpi_pinctrl@33c0000', {'compatible': b'qcom,lpi-pinctrl\0', 'reg': u32(0x33c0000, 0), 'gpio-controller': b''}, []),
        ('qcom,wcn6750', {'compatible': b'qcom,wcn6750\0', 'iommus': u32(0x1a, 0x1c00, 1), 'vdd-cx-mx-supply': u32(1),
                          'vdd-1.8-xo-supply': u32(2), 'vdd-1.3-rfa-supply': u32(3)}, []),
        ('apps-smmu@15000000', {'compatible': b'qcom,qsmmu-v500\0', 'reg': u32(0x15000000, 0x100000)}, []),
        ('qcom,wpss@8a00000', {'qcom,firmware-name': b'wpss\0', 'memory-region': u32(0xb0)}, []),
        panel('qcom,mdss_dsi_one', 1, 255),
        panel('qcom,mdss_dsi_two', 3, 4095, **{'qcom,mdss-dsi-factory-bl-max-level': u32(2047)}),
    ]),
])


class CompiledTree(unittest.TestCase):
    def test_values(self):
        tree = parse_dts(dts_of(blob(('', {'s': b'one\0two\0', 'n': u32(1, 0xffffffff), 'b': b'\1\2\3', 'e': b''}, []))))
        props = tree.children[0].props
        self.assertEqual(strings(props['s']), ['one', 'two'])
        self.assertEqual(cells(props['n']), [1, 0xffffffff])
        self.assertEqual(props['e'], '')
        self.assertIn('b', props)

    def test_not_a_tree(self):
        with self.assertRaises(ValueError):
            dts_of(b'/dts-v1/;')


class OfAPhone(unittest.TestCase):
    def setUp(self):
        self.soc, self.board, _ = from_dts(dts_of(blob(PHONE)))

    def test_radio(self):
        radio = self.board['wifi']
        self.assertEqual((radio['dsp_memory'], radio['dsp_memory_size']), (0x9ae00000, 0x1900000))
        self.assertEqual(radio['supplies'], ['smpb7', 'smpb1', 'smpb8'])
        self.assertEqual(self.soc['smmu']['wifi_stream'], [0x1c00, 1])

    def test_pins_are_the_chips_not_the_audio_blocks(self):
        self.assertEqual(self.soc['pins']['tlmm'], 0xf100000)

    def test_the_panel_in_use_and_its_everyday_range(self):
        light = self.board['backlight']
        self.assertEqual(light['panel'], 'qcom,mdss_dsi_two')
        self.assertEqual((light['min'], light['max'], light['bytes']), (3, 2047, 2))


if __name__ == '__main__':
    unittest.main()
