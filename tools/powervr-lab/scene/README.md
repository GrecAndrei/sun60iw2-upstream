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

## Compact profile

`--compress both` lowers texture storage while retaining the original
sampler for vertex displacement. For static maps, optionally add
`--baked-grid` to replace that lookup. The AArch64 Zink/lavapipe control
showed silhouette differences with the baked filter, so the compact
delivery uses **sampled geometry by default** and provides the static
variant separately. Neither optimization guarantees faster frames.
Keep the original profile for lossless color.

```bash
python3 -B "$S/bake.py" "$OUT/islands.pgm" "$OUT/compact" \
    --compress both --encoder /path/to/EtcTool
"$OUT/native/terrain3d" window "$OUT/compact" water
python3 -B "$S/compare_textures.py" "$OUT/native/terrain3d" \
    "$OUT/assets" "$OUT/compact" "$OUT/compact-errors.json"
```

Only the baking workstation needs Pillow and the encoder. Tested with
Google `etc2comp` at `39422c1aa2f4889d636db5790af1d0be6ff3a226`,
target `EtcTool`, CMake Release (`-DCMAKE_POLICY_VERSION_MINIMUM=3.5`
with CMake 4). The packer filters each uncompressed face to successive
levels, encodes linear ETC2 RGB8, verifies each KTX header and level size,
then stores only GPU blocks, level-major and cube-face-minor. `--codec
etc1 --encoder /path/to/etc1tool` uses the ETC1-compatible subset of RGB8,
at the same block size but generally lower fidelity. `--compress surface`
and `--compress horizon` can be used independently.

Compressed material RGB is lossy; the shoreline uses a separately
filtered **R8** elevation, never an ETC color channel. The optional
`grid.xyhh` array contains two byte grid coordinates and one normalized
little-endian height per vertex. It takes the place of the original
four-byte UV on the GPU, but adds a 66,564-byte asset to the bundle.
Heights use a specified two-axis rounded bilinear filter at bake time;
hardware texture units need not round the same way. Rebake after changing
the source map. The displacement switch and texture compression switch
are independent. Never mix shaders and data between profiles.

`image-layout.c` is a separate Vulkan fixture diagnostic. Cross-compile
with `aarch64-linux-gnu-gcc -std=c11 -O2 image-layout.c -lvulkan -o image-layout`
and run with the same AArch64 loader, ICD and `.183` no-op shim environment
as the relief pipeline check. It prints **unbound Vulkan image memory
requirements** for the specified formats and mip chains. It neither
allocates backing for those images nor submits commands. Its totals are
not measurements of live GLES residency, bandwidth or frame rate.

## Replay the actual Zink pipelines

GLES `link` does not lower the final graphics pipeline. For a compiler
check, `bash replay-bxm.sh BUNDLE assets PREFIX SHIM_DIR FOSSIL_BUILD
LOADER12_LIBDIR NEW_LOG_DIR` records one actual software frame, then
recreates its two pipeline objects without drawing on the `.183` fixture.
`assets-static` tests the optional packed variant. The final static shader
reads `[x,y,h,h]` as one RGBA8_UNORM vertex attribute; use the matching
viewer, not the earlier experimental two-attribute static format.

Use the existing lab Docker images, AArch64 Fossilize (upstream
`556da9ff7d7616704dda515756219ab1dab693ec`; build `VkLayer_fossilize` and
`fossilize-replay` with tests and replayer SPIR-V validation disabled),
and an extracted Debian bullseye `libvulkan1` 1.2.162.0-1 arm64 library
directory. The signed package SHA-256 is
`303d48229ccab57342ad9cc36174429ee7b8b0cdb6e6e292b87ce3415fe5d65a`.
The old loader and the lab frontend are **software capture only**: Zink
gets fewer lavapipe extensions and emits compatible pipeline state for a
successful readback. The result is a portable Zink path, not a recording
from a board. Nothing alters captured pipeline data or forces additional
features on PowerVR. The replay container has no scene executable.
Fossilize can exit successfully after skipping a pipeline: use the
actual compilation counts, compiler records, device ID and image controls.
