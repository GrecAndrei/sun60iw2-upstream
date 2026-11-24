# Island orbit

A persistent OpenGL ES 3 terrain viewer. The height map, material texture,
programs, vertex buffer and index buffers stay resident while the camera
moves. There is no CPU terrain rebuild, texture upload or frame readback
in the interactive loop. Lighting combines baked surface normals and
ambient occlusion with a depth-colored sea and a filtered shoreline.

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

Left/right orbit, space pauses, `1`/`2`/`3` select 32/64/128 grid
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
frame count and initial yaw in degrees. It reads just the last frame,
not one image per draw. The PPM contains pixels read from the pbuffer.
For timing use `taskset -c 2,3 python3 -B
tools/powervr-lab/scene/measure.py EXE ASSETS NEW.json` on a workstation.
Each timing is a completed 24-frame process, including setup, final
readback and the PPM write, not an isolated GPU timestamp.

## Geometry and evidence

Each vertex needs only four bytes (two normalized 16-bit texture
coordinates). The vertex shader fetches displacement; the fragment shader
uses a separate mipmapped texture for normals, occlusion and bathymetry.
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
