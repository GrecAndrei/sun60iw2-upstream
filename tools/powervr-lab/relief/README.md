# Tidal relief

A headless renderer for a real input format: give it an 8-bit grayscale
height map and it produces a color relief print with hillshade, contours,
bathymetry and a highlighted coastline. No window, HDMI or compositor.
`terrain` generates a fictional island chain so no external DEM is needed.

If you already extracted the arm64 add-on into a new ordinary directory,
the included sample needs no driver or build step on AArch64 Linux:

```bash
sha256sum -c SHA256SUMS
python3 atlas.py cpu . islands-small.pgm sample.ppm
cmp sample.ppm expected.ppm
```

## Render a print

From the porting project root on an x86-64 Linux workstation, with a C
compiler, Python 3, Vulkan headers/loader, `glslangValidator`, `spirv-val`
and Mesa lavapipe installed:

```bash
R=tools/powervr-lab/relief
WORK=$(mktemp -d)
sh "$R/build.sh" "$WORK/native"
python3 "$R/atlas.py" terrain 769 461 "$WORK/islands.pgm"
python3 "$R/atlas.py" render software "$WORK/native" export \
    "$WORK/islands.pgm" "$WORK/print.ppm"
```

Open the PPM directly or `magick "$WORK/print.ppm" "$WORK/print.png"`.
Use your own single-image binary PGM (`P5`, `maxval=255`, up to 4096
pixels per side) instead of `islands.pgm`. Image row zero stays at the top.
Set `VK_DRIVER_FILES` to an installed lavapipe ICD manifest if necessary.
Software mode selects only the Mesa llvmpipe CPU device; it does not submit
to a discrete GPU if lavapipe is missing. `render` compares **all four
channels of every pixel** against the independent native CPU filter before
publishing a new PPM. The checker uses its own canonical palette, not
the table the GPU loaded. It checks alpha as well as color while reading
one RGBA scanline at a time; Python never opens or reconstructs the
full readback in native-check mode. `--oracle python` keeps
the original pixel-by-pixel reference available. A missing checker is an
error, never permission to skip validation. Existing files are not overwritten.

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

`relief-cpu PALETTE.rgba WIDTH HEIGHT --match-rgba READBACK` additionally
requires an exact-size RGBA file and checks each row before emitting its
RGB row. Direct stdout may be partial on failure; `atlas.py render` waits
for successful completion before creating the user's PPM.

## Choose the path

- `export` writes packed RGBA directly to a host-visible storage buffer in
  one compute dispatch. Use it for image processing where the next consumer
  wants pixels, not a render target. No fragment shader, framebuffer,
  intermediate field or image-to-buffer copy.
- `raster` shades one full-screen triangle directly from the height map.
  Use it to exercise actual drawing; it produces a color attachment and
  copies it to the readback buffer. No compute pipeline or field buffer.
- `export-table` and `raster-table` do the same jobs, respectively, but
  look up the exact final RGBA value rather than performing the color
  arithmetic per pixel. They trade a 1,024-byte palette for a
  **400,512-byte** table. Both use the same independent pixel checker.
  Keep both options: fewer shader instructions do not establish that the
  larger lookup working set is faster on the BXM.
- `direct` and `tiled` retain the split compute-then-draw path, including
  the compute-to-fragment barrier. They test a different workload. `tiled`
  stages a 10x10 patch for 8x8 outputs in 400 bytes of workgroup memory:
  100 input sample fetches per full tile vs 576 for `direct`, not measured
  DRAM traffic.

All paths read the 1 KiB palette and packed 8-bit heights, use identical
integer shading, and issue one submission with a bounded fence wait. At
3840x2160, `raster` drops one 31.64 MiB full-frame field; `export` also
drops the 31.64 MiB color attachment. These are logical pixel payloads,
not device-specific allocation sizes or measured bandwidth. Workstation
4K support does not raise the board GPU limit.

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
shim, compile the requested PowerVR stages for all six paths on x86-64
under `qemu-aarch64`:

```bash
bash "$R/check-bxm.sh" "$WORK/arm64" "$A733_PVR_PREFIX" "$ARM64_NOOP_SHIM" "$WORK/bxm-logs"
```

`A733_PVR_PREFIX` ends in `stage/opt/a733-pvr`, not the Mesa source
directory. The script makes a private ICD manifest for those libraries,
uses the target private loader, and calls **only** `--pipeline-only`. It
checks the `.183` device and rejects `.796`. Logs include PCO compiler
statistics. No job is submitted to the shim. Do not put the shim in a
board package.

## Reproduce the timings

On the **x86-64 workstation only**, pin a lavapipe manifest using
`VK_DRIVER_FILES`. Use a reference PPM from `atlas.py reference`, not a
new golden made by the variant being measured. For example, with two
physical CPU cores available as 2 and 3:

```bash
python3 "$R/atlas.py" reference "$WORK/islands.pgm" "$WORK/golden.ppm"
for scope in raw checked; do
    taskset -c 2,3 python3 "$R/measure-software.py" "$scope" "$WORK/native" \
        "$WORK/islands.pgm" "$WORK/golden.ppm" "$WORK/$scope.json"
done
```

`raw` times the Vulkan CLI from process start to completed RGBA file,
including initialization and readback. `checked` times the user-facing
PGM-to-verified-PPM CLI, including its oracle. The runner warms each case
once, rotates the run order, fixes lavapipe at two threads, saves each
sample and checks the finished file **after** stopping the timer. Run
validation layers separately. Neither scope measures isolated shader time
or predicts silicon FPS.

`tones` uses the same raw timing boundary to compare `raster`,
`raster-table`, `export` and `export-table`, including each upload.

`atlas.py render ... --sample` additionally reports the **one existing
submission** bracketed by host `CLOCK_MONOTONIC` reads. The interval starts
immediately before queue submission and ends after the existing fence wait
returns; it excludes pipeline creation, host file I/O, mapped-memory
invalidation and the oracle. It includes driver and host scheduling time.
`timestamp_valid_bits` is a queue capability, not a measurement: the staged
PowerVR driver advertises zero. No unsupported GPU timestamps, extra jobs,
clock changes or benchmark loops are requested. Only keep a sample if the
front end exits successfully **and** the expected pixels were verified.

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
