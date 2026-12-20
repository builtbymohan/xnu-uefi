"""parts/state/backup/dual from a computer over adb, and the userdata shrink plan.

  python3 -m unittest discover -s Utilities/tests          from boot/opencore
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from Library import OcPartitionLib as parts  # noqa: E402
from Library.OcAdbLib import Device, DeviceError  # noqa: E402
from Library.OcLocalLib import LocalDevice  # noqa: E402
from Platform.OpenCore import OpenCore  # noqa: E402


class Stage(unittest.TestCase):
    def test_adb_pushes_to_phone_tmp(self):
        device = Device()
        with mock.patch.object(device, 'run', return_value=(0, '')) as run:
            self.assertEqual(device.stage(Path('/here/gpt-part.bin'), say=lambda *a: None),
                             '/data/local/tmp/gpt-part.bin')
        self.assertEqual(run.call_args_list[0].args,
                         ('adb', ['push', '/here/gpt-part.bin', '/data/local/tmp/gpt-part.bin'], 180))

    def test_adb_push_failure_is_named(self):
        device = Device()
        with mock.patch.object(device, 'run', return_value=(1, 'no device')), \
                mock.patch('Library.OcAdbLib.time.sleep'):
            with self.assertRaises(DeviceError):
                device.stage(Path('/here/gpt-part.bin'), say=lambda *a: None)

    def test_adb_push_survives_a_disconnect(self):
        # chenfeng install hung silent >8 min in one 1800 s push over a dropping cable
        device = Device()
        answers = [(1, 'adb: error: failed to read copy response: EOF'), (0, ''), (0, ''), (0, '123\n')]
        with mock.patch.object(device, 'run', side_effect=answers) as run, \
                mock.patch.object(Path, 'is_file', return_value=True), \
                mock.patch.object(Path, 'stat', return_value=mock.Mock(st_size=123)), \
                mock.patch('Library.OcAdbLib.time.sleep'):
            said = []
            self.assertEqual(device.stage(Path('/here/install.img'), say=said.append),
                             '/data/local/tmp/install.img')
        self.assertEqual([c.args[1][0] for c in run.call_args_list],
                         ['push', 'wait-for-device', 'push', 'shell'])
        self.assertTrue(any('attempt 1 failed' in line for line in said))

    def test_on_phone_stage_is_identity(self):
        self.assertEqual(LocalDevice(su='/bin/true').stage(Path('/data/x.bin')), '/data/x.bin')


class Transport(unittest.TestCase):
    def test_computer_uses_adb_for_parts_state_backup_dual(self):
        with mock.patch.object(Path, 'exists', return_value=False):
            for command in ('parts', 'state', 'backup', 'dual', 'restore', 'install', 'once'):
                self.assertIsInstance(OpenCore.device_for(command), Device)
                self.assertNotIsInstance(OpenCore.device_for(command), LocalDevice)

    def test_phone_itself_stays_local(self):
        with mock.patch.object(Path, 'exists', return_value=True):
            self.assertIsInstance(OpenCore.device_for('parts'), LocalDevice)

    def test_here_stays_local_even_on_a_computer(self):
        with mock.patch.object(Path, 'exists', return_value=False):
            self.assertIsInstance(OpenCore.device_for('here'), LocalDevice)


class FakeTable:
    disk, sector, last_usable = '/dev/block/sda', 4096, (512 << 30) // 4096 - 34

    def __init__(self, partitions):
        self._partitions = partitions

    def partitions(self):
        return self._partitions


class ShrinkPlan(unittest.TestCase):
    def userdata(self, gib=411):
        first = 1 << 18
        return {'number': 9, 'name': 'userdata', 'first': first,
                'last': first + (gib << 30) // 4096 - 1}

    def test_200_gib_from_tail_aligned(self):
        userdata = self.userdata()
        first, last, kept_last = parts.plan_shrink(FakeTable([userdata]), userdata, 204800)
        self.assertEqual((last - first + 1) * 4096, 200 << 30)
        self.assertEqual(first % 256, 0)                    # 1 MiB aligned at 4096-byte blocks
        self.assertEqual(kept_last, first - 1)
        self.assertGreaterEqual((first - userdata['first']) * 4096, 16 << 30)

    def test_refuses_partition_behind_userdata(self):
        userdata = self.userdata()
        behind = {'number': 10, 'name': 'darwin', 'first': userdata['last'] + 1,
                  'last': userdata['last'] + 256}
        with self.assertRaises(DeviceError):
            parts.plan_shrink(FakeTable([userdata, behind]), userdata, 204800)

    def test_refuses_leaving_under_16_gib(self):
        userdata = self.userdata(gib=100)
        with self.assertRaises(DeviceError):
            parts.plan_shrink(FakeTable([userdata]), userdata, 204800)


if __name__ == '__main__':
    unittest.main()
