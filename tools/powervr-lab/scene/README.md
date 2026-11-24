# Island orbit

A persistent OpenGL ES 3 terrain viewer. The height map, material texture,
programs, vertex buffer and index buffers stay resident while the camera
moves. There is no CPU terrain rebuild, texture upload or frame readback
in the interactive loop. The fixed low sun casts shadows from island peaks
onto the water. Animated swells continue beyond the map, and the same
world-space skyline supplies both the distant ridges and their reflections.

## Workstation

From the project root, with EGL, GLESv2, SDL2 development libraries and
Python 3 available:

```bash
S=tools/powervr-lab/scene
R=tools/powervr-lab/relief
OUT=$(mktemp -d)
SCENE_SDL=1 sh "$S/build.sh" "$OUT/native"
python3 -B "$R/atlas.py" terrain 769 461 "$OUT/islands.pgm"
python3 -B "$S/bake.py" "$OUT/islands.pgm" "$OUT/assets"
"$OUT/native/terrain3d" window "$OUT/assets" water
```

For the lower-cost water mode, bake with `--lean-offshore` into a different
directory and pass that directory to the same executable. Only the distant
sea changes: it uses two bands of swells and an approximate sun reflection,
blending into the full water shader at the chart edge. Land and mapped
water are drawn by the identical terrain program. Neither choice assumes
that workstation timing predicts which one the physical GPU will prefer.

Left/right orbit, space freezes both orbit and waves, `1`/`2`/`3` select 32/64/128 grid
subdivisions, `4` selects the water-optimized mesh. Escape quits. The
window follows drawable size and attempts VSync. Use a binary P5 height
map of your own instead of the synthetic islands. The baker box-filters
large inputs or bilinearly enlarges small ones to 256x256. The displayed
domain has a fixed 4:2.5 aspect; it does not preserve arbitrary
geographic coordinates. For a software-only readback (new output file):

```bash
LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe "$OUT/native/terrain3d" \
    software "$OUT/assets" water "$OUT/islands.ppm" 1 -44
```

The software command renders 960x600 with an explicit grid, a bounded
frame count and initial yaw in degrees. Append optional `START_SECONDS`
(0..600) to set the initial wave phase. A headless frame advances yaw by
0.75 degrees and time by 1/24 s; these are deterministic animation steps,
not a wall-clock FPS claim. It reads just the last frame,
not one image per draw. The PPM contains pixels read from the pbuffer.
For timing use `taskset -c 2,3 python3 -B
tools/powervr-lab/scene/measure.py EXE ASSETS NEW.json` on a workstation.
Each timing is a completed 24-frame process, including setup, final
readback and the PPM write, not an isolated GPU timestamp.

## Geometry and evidence

Each vertex needs only four bytes (two normalized 16-bit texture
coordinates). The vertex shader fetches displacement; the fragment shader
reads prelit land or water color from RGB and elevation from alpha. Three
diagonal horizon sweeps in the baker estimate fixed-sun visibility at
20, 23 and 26 degrees. The sun direction follows the world-space map
diagonal; shore heights are clamped to sea level for shadow casting.
Changing the sun requires a rebake, not an extra per-frame shadow pass.
The eight assets include a 128x128-per-face RGB cube: two angular ridge
heights and cloud opacity. The shader reconstructs the silhouettes after
filtering to avoid blocky distant ridgelines. Its 288 KiB base level and
mipmap chain are uploaded once. The baked shaders are self-contained;
the baker inlines `ocean.glsl`. Keep these assets and their viewer together:
the earlier release has a different material encoding.

Terrain writes depth first. A far-depth triangle then shades the sky and
open sea where there is no terrain. Both water paths use the same projected
wave phase and filter wavelengths that are too small to resolve.
This keeps surface detail independent of mesh density. Where an entire
8x8 patch and its filtering margin are below the waterline, the `water`
index buffer replaces its 128 triangles with a 32-triangle fan. Every
edge vertex is retained. Land retains the full-resolution indices, and
both land and water use a single indexed draw. Depth is discarded at the
end of each frame, after visibility is resolved.

`compare.py FULL.ppm CANDIDATE.ppm SKY.ppm` reports RGB error on the
union of the two terrain silhouettes, not over a mostly empty background.
Capture `SKY.ppm` with the same camera and a disposable vertex shader
which clips all terrain. Keep raw images alongside the figures. A different
mesh can produce slightly different derivatives or edge rasterization
even over coplanar water. Do not infer identical pixels from geometry alone.

The headless arm64 build uses `CC=aarch64-linux-gnu-gcc` and
`SCENE_PREFIX=/opt/a733-pvr` inside the existing `powervr-lab:trixie` build
image; mount the staged prefix and this tools directory read-only and
give `build.sh` a new scratch output. It has no window or physical-board
submission mode. `link ASSETS` checks just GLES compilation/linking on the
explicit `.183` Zink test fixture: it does not draw or prove that a Vulkan
pipeline executed. `software` accepts llvmpipe only. See the companion
[results](../RESULTS.md) and [passive handoff](../README.md#passive-handoff-capture)
before any proposed hardware work. No clock or voltage setting is part
of this viewer.
