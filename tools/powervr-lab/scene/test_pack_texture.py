# SPDX-License-Identifier: MIT
import struct
import unittest

from pack_texture import ktx_payload, payload


class BlockContainers(unittest.TestCase):
    def test_tiny_mip_is_a_whole_block(self):
        block = bytes.fromhex("b74e75e9fafabbba")
        for side in (1, 2, 4):
            pkm = b"PKM 10" + struct.pack(">5H", 0, 4, 4, side, side) + block
            ktx = b"\xabKTX 11\xbb\r\n\x1a\n" + struct.pack(
                "<14I", 0x04030201, 0, 1, 0, 0x9274, 0x1907, side, side, 0, 0, 1, 1, 0, 8) + block
            for parse, data in ((payload, pkm), (ktx_payload, ktx)):
                self.assertEqual(parse(data, side), block)
                for bad in (data[:-1], data + b"\0"):
                    with self.assertRaises(ValueError):
                        parse(bad, side)
                with self.assertRaises(ValueError):
                    parse(data, 8)

    def test_wrong_format_or_face_count(self):
        header = [0x04030201, 0, 1, 0, 0x9274, 0x1907, 4, 4, 0, 0, 1, 1, 0, 8]
        for field, value in ((4, 0x9275), (10, 6), (11, 2), (12, 4), (13, 7)):
            words = header.copy()
            words[field] = value
            with self.assertRaises(ValueError):
                ktx_payload(b"\xabKTX 11\xbb\r\n\x1a\n" + struct.pack("<14I", *words) + bytes(8), 4)
