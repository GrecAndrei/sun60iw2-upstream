# SPDX-License-Identifier: MIT
import struct
import unittest
from collections import Counter

from bake import SIDE, adaptive_indices, material, resample, taps


class BakeTests(unittest.TestCase):
    def test_filter_footprint_and_identity(self):
        for size in (1, 17, 255, 256, 257, 4096):
            for footprint in taps(size):
                self.assertAlmostEqual(sum(w for _, w in footprint), 1)
                self.assertTrue(all(0 <= i < size and w >= 0 for i, w in footprint))
        ramp = bytes((x + y) % 256 for y in range(SIDE) for x in range(SIDE))
        self.assertEqual(resample(ramp, SIDE, SIDE), ramp)
        self.assertEqual(resample(b"\x61", 1, 1), b"\x61" * SIDE**2)

    def test_flat_material(self):
        self.assertEqual(material(b"\xbf" * SIDE**2), bytes((128, 128, 255, 191)) * SIDE**2)

    def test_mesh_topology(self):
        # Ocean, land, and a single-texel island straddling patch boundaries.
        small = bytearray(SIDE**2)
        small[16 * SIDE + 16] = 255
        for field, count in ((bytes(SIDE**2), 8192), (b"\xff" * SIDE**2, 32768), (small, None)):
            tris = adaptive_indices(field)
            if count is not None:
                self.assertEqual(len(tris), count * 6)
            else:
                self.assertGreater(len(tris), 8192 * 6)
                self.assertLess(len(tris), 32768 * 6)
            edges, area = Counter(), 0
            for a, b, c in struct.iter_unpack("<3H", tris):
                self.assertLess(max(a, b, c), 129**2)
                x, y = a % 129, a // 129
                cross = (c % 129 - x) * (b // 129 - y) - (c // 129 - y) * (b % 129 - x)
                self.assertGreater(cross, 0)
                area += cross
                for edge in ((a, b), (b, c), (c, a)):
                    edges[tuple(sorted(edge))] += 1
            boundary = {tuple(sorted((a, b))) for i in range(128) for a, b in
                        ((i, i+1), (i+128*129, i+128*129+1),
                         (129*i, 129*(i+1)), (129*i+128, 129*(i+1)+128))}
            self.assertEqual({edge for edge, uses in edges.items() if uses == 1}, boundary)
            self.assertEqual(max(edges.values()), 2)
            self.assertEqual(area, 2 * 128**2)


if __name__ == "__main__":
    unittest.main()
