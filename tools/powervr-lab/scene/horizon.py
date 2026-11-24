# SPDX-License-Identifier: MIT
"""Bake two angular skyline heights and a cloud mask per direction, not a sky photograph."""
import math

SIZE = 128


def direction(face, s, t):
    # Inverse of the OpenGL cube-map major-axis projection, t=0 at first row.
    return ((1, -t, -s), (-1, -t, s), (s, 1, t), (s, -1, -t),
            (s, -t, 1), (-s, -t, -1))[face]


def horizon_sample(x, y, z):
    length = math.sqrt(x*x + y*y + z*z)
    x, y, z = x/length, y/length, z/length
    a = math.atan2(z, x)
    # High, wind-stretched cloud decks: direction noise on the sphere,
    # rather than a discontinuous 2D panorama repeated at its azimuth seam.
    wisps = .52 * math.sin(41*y + 3.4*x + 2.3*math.sin(8*z))
    wisps += .28 * math.sin(77*y - 8*x + 2.1*math.sin(15*x + 5*z))
    wisps += .20 * math.sin(171*y - 15*x + 4*z)
    cloud = min(.65, max(0., wisps - .02)) * min(1., max(0., (y-.025)*12))
    heights = []
    for layer in (0, 1):
        phase = a + layer * 2.3
        chain = max(0., math.sin(2*phase-.85)*.64 + math.cos(3*phase)*.29 + .38)
        folded = abs(math.sin(7*phase+.9) + .43*math.sin(17*phase)
                     + .21*math.sin(39*phase-.8) + .09*math.sin(83*phase))
        ridge = (chain * (.015 + .033*folded) - .008) * (1 - .32*layer)
        heights.append(round(255*min(1.,max(0.,ridge/.12))))
    return (*heights, round(255*cloud))


def bake_horizon():
    out = bytearray()
    for face in range(6):
        for j in range(SIZE):
            for i in range(SIZE):
                out.extend(horizon_sample(*direction(face, (2*i+1)/SIZE-1, (2*j+1)/SIZE-1)))
    return out
