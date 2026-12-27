# SPDX-License-Identifier: MIT
import struct
import unittest
from collections import Counter

from bake import SIDE, adaptive_indices, material, packed_grid, resample, sunlight, taps
from horizon import direction, horizon_sample


class BakeTests(unittest.TestCase):
    def test_packed_vertex_samples(self):
        field = bytes((x * x + 37*y + x*y) % 256 for y in range(SIDE) for x in range(SIDE))
        grid = packed_grid(field)
        self.assertEqual(len(grid), 129**2 * 4)
        for i, (x, y, height) in enumerate(struct.iter_unpack("<BBH", grid)):
            self.assertEqual((x, y), (i % 129, i // 129))
            # A UNORM16 UV of u16/257 is the texel position (see bake.py).
            u, v = (int(c / 128 * 65535 + .5) / 65535 * 255 for c in (x, y))
            a, b = int(u), int(v)
            frac_x, frac_y = u-a, v-b
            sample = sum(field[min(b+j,255)*256+min(a+k,255)] * wx * wy
                         for j, wy in enumerate((1-frac_y, frac_y))
                         for k, wx in enumerate((1-frac_x, frac_x)))
            self.assertEqual(height % 257, 0)
            # Two rounded lerps and up to half a weight LSB per axis.
            self.assertLessEqual(abs(sample-height/257), 2)
        self.assertEqual(packed_grid(bytes((113,))*SIDE**2)[2::4], bytes((113,))*129**2)

    def test_filter_footprint_and_identity(self):
        for size in (1, 17, 255, 256, 257, 4096):
            for footprint in taps(size):
                self.assertAlmostEqual(sum(w for _, w in footprint), 1)
                self.assertTrue(all(0 <= i < size and w >= 0 for i, w in footprint))
        ramp = bytes((x + y) % 256 for y in range(SIDE) for x in range(SIDE))
        self.assertEqual(resample(ramp, SIDE, SIDE), ramp)
        self.assertEqual(resample(b"\x61", 1, 1), b"\x61" * SIDE**2)

    def test_flat_material(self):
        land = material(b"\xbf" * SIDE**2)
        self.assertEqual(land, land[:4] * SIDE**2)
        self.assertEqual(land[3], 191)
        self.assertEqual(material(bytes(SIDE**2)), bytes((10, 42, 59, 0)) * SIDE**2)

    def test_shadow_direction_and_tide(self):
        h = bytearray(SIDE**2)
        h[90*SIDE+100] = 196
        light = sunlight(h)
        self.assertEqual(light[90*SIDE+100], 1)  # summit
        self.assertEqual(light[89*SIDE+99], 1)  # sunward
        self.assertEqual(light[91*SIDE+101], 0)  # lee
        # A 100-height-unit rise casts to ~53..71 diagonal texels
        # for the three elevations at the viewer's scale.
        self.assertEqual(light[(90+48)*SIDE+100+48], 0)
        self.assertAlmostEqual(light[(90+57)*SIDE+100+57], 1/3)
        self.assertEqual(light[(90+74)*SIDE+100+74], 1)
        h[90*SIDE+100] = 95
        self.assertTrue(all(v == 1 for v in sunlight(h)))

    def test_shared_cube_edges(self):
        edges = Counter()
        for face in range(6):
            for a in (-.75, 0, .75):
                for s, t in ((-1,a), (1,a), (a,-1), (a,1)):
                    edges[direction(face, s, t)] += 1
        self.assertEqual(set(edges.values()), {2})
        for d in edges:
            self.assertEqual(horizon_sample(*d), horizon_sample(*(c*8 for c in d)))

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
