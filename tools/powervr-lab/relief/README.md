# Tidal relief

A headless renderer for a real input format: give it an 8-bit grayscale
height map and it produces a color relief print with hillshade, contours,
bathymetry and a highlighted coastline. No window, HDMI or compositor.
`terrain` generates a fictional island chain so no external DEM is needed.

## Render a print

From the porting project root on an x86-64 Linux workstation, with a C
compiler, Python 3, Vulkan headers/loader, `glslangValidator`, `spirv-val`
and Mesa lavapipe installed:

```bash
R=tools/powervr-lab/relief
WORK=$(mktemp -d)
sh "$R/build.sh" "$WORK/native"
python3 "$R/atlas.py" terrain 769 461 "$WORK/islands.pgm"
python3 "$R/atlas.py" render software "$WORK/native" tiled \
    "$WORK/islands.pgm" "$WORK/print.ppm"
```

Open the PPM directly or `magick "$WORK/print.ppm" "$WORK/print.png"`.
Use your own single-image binary PGM (`P5`, `maxval=255`, up to 1024
pixels per side) instead of `islands.pgm`. Image row zero stays at the top.
Set `VK_DRIVER_FILES` to an installed lavapipe ICD manifest if necessary.
Software mode selects only the Mesa llvmpipe CPU device; it does not submit
to a discrete GPU if lavapipe is missing. `render` compares **all four
channels of every pixel** against a separate scalar computation before
publishing a new PPM. It refuses to overwrite an existing file.

For a fast CPU export without Vulkan or the Python per-pixel oracle:

```bash
python3 "$R/atlas.py" cpu "$WORK/native" "$WORK/islands.pgm" "$WORK/cpu.ppm"
cmp "$WORK/print.ppm" "$WORK/cpu.ppm"
```

The CPU filter can also be built by itself, without Vulkan tools, headers
or a GPU driver:

```bash
mkdir "$WORK/cpu-only"
cc -std=c11 -O2 "$R/cpu.c" -o "$WORK/cpu-only/relief-cpu"
python3 "$R/atlas.py" palette "$WORK/cpu-only/palette.rgba"
```

Use that directory in place of `"$WORK/native"` for `atlas.py cpu`.
The underlying `relief-cpu PALETTE.rgba WIDTH HEIGHT` streams raw height
bytes from stdin and writes P6 to stdout. It retains three height rows and
one output row, not a full intermediate image. AArch64 uses NEON to shade
eight interior pixels at once; borders and the last partial vector are
scalar. It is single-threaded and opens no DRM device. `atlas.py reference`
is the independent, slower Python implementation. None of these modes falls
back silently to another.

## What the GPU path does

- Upload the 1 KiB palette followed by four heights per 32-bit word, with
  zero padding on the last word. A height is one upload byte, not a float
  or a widened 32-bit sample.
- A compute invocation calculates the Sobel slope, illumination and contour
  class. `direct` fetches the nine neighbors individually; `tiled` stages a
  10x10 patch for 8x8 outputs in 400 bytes of workgroup memory. Even the
  out-of-bounds lanes in a partial group participate in the barrier. For a
  full tile this is 100 input sample fetches instead of 576; those are
  **shader algorithm counts**, not measured DRAM transactions.
- A compute-to-fragment barrier makes the packed field visible. One
  full-screen triangle shades an `R8G8B8A8_UINT` attachment. It looks up
  the elevation tint rather than interpolating multiple ramps per fragment.
  The image stays on the device between compute and draw.
- One transfer reads back the result. There is one command-buffer submission,
  one bounded fence wait and no presentation or timing loop.

## Offline regression and target build

```bash
python3 -B "$R/check.py" "$WORK/native"
```

For the AArch64 add-on, reuse the offline `powervr-lab:trixie` build
image from the [parent lab](../README.md); its exact digest is recorded
in [RESULTS](../RESULTS.md). `$T` is the absolute `tools/powervr-lab`
directory and `$WORK` is an absolute, scratch output directory:

```bash
T=$(realpath tools/powervr-lab)
docker run --rm --network none --user "$(id -u):$(id -g)" \
    -v "$T:/tools:ro" -v "$WORK:/out" \
    -e CC=aarch64-linux-gnu-gcc -e STATIC_CPU=1 \
    powervr-lab:trixie sh /tools/relief/build.sh /out/arm64
python3 -B "$R/check.py" "$WORK/native" --arm64-cpu-build "$WORK/arm64"
```

With the **already staged** target libraries and separate test-only arm64
shim, compile both actual PowerVR pipelines on x86-64 under `qemu-aarch64`:

```bash
bash "$R/check-bxm.sh" "$WORK/arm64" "$A733_PVR_PREFIX" "$ARM64_NOOP_SHIM" "$WORK/bxm-logs"
```

`A733_PVR_PREFIX` ends in `stage/opt/a733-pvr`, not the Mesa source
directory. The script makes a private ICD manifest for those libraries,
uses the target private loader, and calls **only** `--pipeline-only`. It
checks the `.183` device and rejects `.796`. Logs include PCO compiler
statistics. No job is submitted to the shim. Do not put the shim in a
board package.

## Board boundary

This is a **userspace add-on**, not a new boot set, a general Mesa
optimization or authorization to enable the GPU. Leave the GPU disabled
for the [passive handoff](../README.md#passive-handoff-capture). A
GPU_CORE policy/status disagreement means stop. Before any render trial,
review the same-boot rail/domain/clock capture under UART, verify rollback,
then independently qualify driver binding, firmware boot, IRQs and the
small hardware compute smoke. Do not run a render loop or adjust DVFS.

Only **after** those gates, `atlas.py render board BUILD direct SMALL.pgm
NEW.ppm --private-runtime /opt/a733-pvr` is a single bounded draw. Use a
small asymmetric input first (e.g. 17x13); board mode limits **each side**
to 257. Run the exact arm64 add-on build, verified against its file hashes.
Record UART, boot-set hashes, input/output hashes and software device
identity. The sealed kernel's disabled DT, OTA policy and rollback do not
change. Neither a software print nor compiler statistics establish
hardware frame rate, power use, rendering, display output or conformance.
