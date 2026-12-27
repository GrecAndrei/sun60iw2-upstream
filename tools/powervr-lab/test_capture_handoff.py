#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Unit tests for capture-handoff.py; exercises collect() and real pck_words."""
import hashlib
import importlib.util
import mmap
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SPEC = importlib.util.spec_from_file_location(
    'capture_handoff',
    str(Path(__file__).with_name('capture-handoff.py')))
ch = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ch)

IDENT = {
    'release': ch.RELEASE,
    'root_uuid': ch.UUID,
    'boot_id': 'test-boot',
    'dt_status': 'disabled',
    'pck_bus_votes': 3,
    'kernel_notes_sha256': ch.NOTES_SHA256,
}

CLOCKS = {
    n: {'clk_rate': 400000000, 'clk_enable_count': 1, 'clk_prepare_count': 1}
    for n in ('gpu0', 'bus-gpu0', 'ahb-gpu0', 'mbus-gpu0', 'bus-r-ppu')
}

WORDS_ON = {
    'top': {'pwpr': 8, 'pwsr': 8},
    'core': {'pwpr': 8, 'pwsr': 8},
}

# Observed earlier: GPU_CORE policy ON, status OFF (README.md).
WORDS_HISTORICAL = {
    'top': {'pwpr': 8, 'pwsr': 8},
    'core': {'pwpr': 8, 'pwsr': 0},
}


class CollectTests(unittest.TestCase):
    def _collect(self, read_pck, ident_side=None, words=None):
        ident = mock.Mock(side_effect=ident_side or [IDENT, IDENT, IDENT])
        with mock.patch.object(ch, 'identity', ident), \
             mock.patch.object(ch, 'clocks', return_value=CLOCKS), \
             mock.patch.object(ch, 'one_value',
                               side_effect=[800000, 43000]), \
             mock.patch.object(ch, 'pck_words',
                               return_value=words) as pw:
            row = ch.collect(read_pck)
        return row, pw

    def test_historical_core_off_is_hold(self):
        row, _ = self._collect(True, words=WORDS_HISTORICAL)
        self.assertEqual(row['result'], 'HOLD')
        self.assertIn('GPU_CORE policy/status not both ON', row['reasons'])

    def test_no_flag_holds_without_mmio(self):
        row, pw = self._collect(False)
        self.assertEqual(row['result'], 'HOLD')
        self.assertIn('no hardware PCK readback', row['reasons'])
        pw.assert_not_called()

    def test_identity_failure_raises_no_mmio(self):
        with mock.patch.object(ch, 'identity',
                               side_effect=ValueError('wrong board')), \
             mock.patch.object(ch, 'pck_words') as pw:
            with self.assertRaises(ValueError):
                ch.collect(True)
        pw.assert_not_called()

    def test_changed_presample_id_raises_no_mmio(self):
        other = dict(IDENT, pck_bus_votes=4)
        with mock.patch.object(ch, 'identity',
                               side_effect=[IDENT, other]), \
             mock.patch.object(ch, 'clocks', return_value=CLOCKS), \
             mock.patch.object(ch, 'one_value',
                               side_effect=[800000, 43000]), \
             mock.patch.object(ch, 'pck_words') as pw:
            with self.assertRaises(ValueError):
                ch.collect(True)
        pw.assert_not_called()

    def test_full_on_and_400mhz_observed_only(self):
        row, _ = self._collect(True, words=WORDS_ON)
        self.assertEqual(row['result'], 'OBSERVED_ONLY')
        self.assertEqual(row['reasons'], [])


class PckWordsTests(unittest.TestCase):
    def test_real_pck_words_parses_mock_region(self):
        buf = bytearray(0x2000)
        for off, val in ((0, 0xa0000008), (8, 0xb0000008),
                         (0x1000, 0xdead0008), (0x1008, 0xbeef0008)):
            struct.pack_into('<I', buf, off, val)

        class Region:
            def __enter__(self):
                return buf

            def __exit__(self, *a):
                return False

        with mock.patch.object(ch.os, 'open', return_value=7) as o, \
             mock.patch.object(ch.os, 'close') as c, \
             mock.patch.object(ch.mmap, 'mmap',
                               return_value=Region()) as m:
            got = ch.pck_words()
        o.assert_called_once_with('/dev/mem', ch.os.O_RDONLY | ch.os.O_SYNC
                                  | ch.os.O_CLOEXEC)
        m.assert_called_once_with(7, 0x2000, flags=mmap.MAP_SHARED,
                                  prot=mmap.PROT_READ, offset=0x07065000)
        c.assert_called_once_with(7)
        self.assertEqual(got['top'],
                         {'pwpr': 0xa0000008, 'pwsr': 0xb0000008})
        self.assertEqual(got['core'], {'pwpr': 0xdead0008,
                                       'pwsr': 0xbeef0008})


class KernelNotesTests(unittest.TestCase):
    def test_wrong_notes_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / 'notes'
            p.write_bytes(b'not the sealed notes')
            with self.assertRaises(ValueError):
                ch.kernel_notes(p)

    def test_matching_notes_return_digest(self):
        contents = b'fake sealed notes bytes'
        digest = hashlib.sha256(contents).hexdigest()
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / 'notes'
            p.write_bytes(contents)
            with mock.patch.object(ch, 'NOTES_SHA256', digest):
                self.assertEqual(ch.kernel_notes(p), digest)


class DtStringsTests(unittest.TestCase):
    def test_malformed_dt_property_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / 'compatible'
            p.write_bytes(b'no-nul-terminator')
            with self.assertRaises(ValueError):
                ch.dtstrings(p)


if __name__ == '__main__':
    unittest.main()
