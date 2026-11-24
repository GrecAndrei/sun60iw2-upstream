# Sealed PowerVR lab set, 2026-11-24

**Host checks only.** Nothing in this set has been booted on an Orange Pi.
The GPU is disabled in the only DTB supplied in the archive.

Workspace artifact:
`artifacts/builds/a733-pvr-offline-seal-20261124/a733-pvr-offline-lab.tar.zst`
(18273937 bytes). Its outer SHA-256 is
`95e6fc35c43bc60730719b89e3ded397370bf8f24615c3c0c197ac020696d68e`.
The payload includes `SHA256SUMS`, `SYMLINKS`, `info/ota-view.json`, the
source patch, module load plan, firmware license and bench gates. To check
the original archive, run `sha256sum -c ARCHIVE.sha256` in its directory.
Extract to a **new scratch directory**, not a root filesystem. The seal
step did this and checked every file and link.

## Offline handoff

This checkpoint targets the Orange Pi 4 Pro's BXM-4-64 MC1, BVNC
`36.56.104.183`. The Linux DRM driver and Mesa Vulkan/Zink stack are open
source; the matching firmware is binary-only. **No A733 GPU job has run
in these tests.** Use `git show <commit>` on `wip/a733-powervr-offline` to
inspect each step:

- **Board trial:** `50c8089`, `1151270`, `1aaa027` cover the standalone 7.2.9
  trial patch, shipped-image evidence and sealed disabled-GPU bundle.
  `270a2e4` and `bd9f800` add the rollback guard, passive handoff checks and
  QEMU probe controls. The guest tests exercise rejection paths, not power-up.
- **Processing:** `50cd0ce` and `436666e` add pixel-checked relief, an ARM64
  NEON fallback and fused export. The 4K export took 160 ms vs 320 ms for the
  split tiled path on workstation lavapipe with identical pixels. `9f88f4d`
  and `4f5c09d` add exact tone tables and bounded submission timing. The
  table cuts BXM export shader groups from 303 to 240 but costs more memory;
  it is not an unconditional default.
- **Graphics:** `15218c1` and `90b358e` add persistent terrain, water-only mesh
  simplification, baked sunlight and a reflected horizon. `dc5057b` adds ETC2
  assets: 204 vs 936 KiB for three images in the BXM layout query, **not**
  measured bandwidth. Color is lossy; the raw control remains available.
- **Target compiler:** `009b837` captures software Zink draws and fixes the
  skipped static terrain pipeline with one four-byte RGBA8 vertex attribute.
  `6495c01` records two compiled graphics pipelines per tested profile, zero
  spills and the skipped unused descriptor layout. Only software submitted a
  draw; the BXM fixture compiled the pipelines. Sampled geometry is the default.

**Pick a bundle.** Use `a733-pvr-offline-lab.tar.zst` for the disabled boot
trial, `tidal-relief-tones-arm64.tar.zst` for processing, or
`tidelight-replay.tar.zst` for the viewer (compact sampled, optional static
and raw controls). `tidelight-dual.tar.zst` retains the earlier quality/lean
offshore comparison. The [release manifest](releases-2026-11-24.sha256)
locates all eight recorded bundles under the porting workspace. To check the
outer archives from the porting source repository root:

```sh
manifest="$PWD/tools/powervr-lab/releases-2026-11-24.sha256"
(cd ../../artifacts/builds && sha256sum --strict -c "$manifest")
```

Extract a chosen bundle into a new ordinary directory, not over a system
prefix or boot partition. For example, from the extracted viewer directory
run `sha256sum -c SHA256SUMS`, then `./terrain3d-x86_64 window assets water`.

**First board gate:** retain rollback and UART, identify the exact disabled
trial Image/DTB and collect GPU_TOP and GPU_CORE status, the regulator and
clock handoff. An earlier boot requested GPU_CORE on but reported it off;
policy alone is not evidence of power. If status or rail/rate is unqualified,
leave the driver unloaded. Firmware boot, IRQs, checked dispatch, resume,
sustained frame time and thermals still need board evidence. See the
[passive collector](README.md#passive-handoff-capture) and the detailed tests below.

## Identities

```text
70396e7711958f5236a76e0a4fdf67904d0eead189444a98a9b34ac406d8127b  trial Image
8f32e25539fb292d30ed59004ffd60f370549598863bf17efd17cc24c778c20a  disabled lab DTB
0d9d706a253a956f5e8b4d056b5db21f34e23708635bcec9b128054c47a36d6d  powervr.ko
1db1c399c17401d1f79d46c880db81c724d748c784d4639433b076aba2f9c0d2  rogue_36.56.104.183_v1.fw
8c020a768906262a9298d9c9b4d180a9589da15cfa993d704cea3ed54f8360a4  AArch64 Mesa ICD library
6bac2227dcbf22277fd967e34a20b5a242f2b8d69bd189ddff1359b7775d6967  AArch64 pvr-smoke
7754f7bcbba78544517dc0fce1c2ee5990d250fc694bcfbc2c67f7e619743745  shader.comp.spv
6b52995c82f9085c97d50d19adbc8e78fbe23554f39bf91bd7e7d955c0907b13  standalone kernel patch
```

- Source base `a476c017e70526441daf34f4446f6803d77286a8`; exact diff
  retained in the scratch candidate clone at
  `c4af145d19b2e82d79d246ccc147abc280481ec6`. The build used this diff
  **before** committing; identify the actual binaries by hash.
- Release `7.2.9-a733-pvr-trial+`, full vermagic
  `7.2.9-a733-pvr-trial+ SMP preempt mod_unload aarch64`. The normal
  board DTB still has no GPU. The control kernel is a separate build,
  not a known-good rollback. No change to the integration source or
  maintained WIP export is required to reproduce the trial.
- Unpatched Mesa `d31140da86c68e665afb20119f9248beab56c65b`, DRM
  backend, Wayland, Zink, EGL and GBM; no Services ICD. The community
  apercel 26.3.0-rc2 patch does not apply cleanly to this revision and
  is not part of this stack. Its reported desktop results are not ours.

## Gates exercised

- Built the stock DRM-enabled control and the patched kernel, modules
  and named trial DTB. Module metadata advertises the correct firmware
  path. `modprobe --show-depends` resolves `powervr` from the staged
  release, including its DRM scheduler and memory-management dependencies.
  The existing boot-set validator passes against `ota-view`, including
  both Wi-Fi modules and the Image's embedded config.
- Validated the new binding and actual DTB. The installed `dt-validate`
  ignores missing required properties on **disabled** nodes. Therefore
  also tested a *disposable* copy with `status = "okay"`: no GPU-binding
  diagnostics. Deleting `clocks` from that enabled copy produces
  **`'clocks' is a required property`**. Neither copy is in the archive;
  this is targeted GPU schema validation, not full-board validation.
- Built and validated the SPIR-V and smoke binaries. Native synthetic
  enumeration sees the open Mesa BXM `.183`. Switching the shim to the
  default BXS `.796` yields `no matching open Mesa BXM .183`. Hardware
  mode on the wrong board is rejected before Vulkan initialization.
- Under `qemu-aarch64`, loaded the **staged AArch64** ICD with the private
  loader and a separate, AArch64 no-op DRM shim. The target binary reported
  `PowerVR B-Series BXM-4-64 MC1`, device `0x36104183`, followed by
  `PIPELINE CREATED (no submission; not a hardware result)`. With no
  shim or DRM device, the packaged loader finds the ICD but the probe
  reports no Vulkan device. The archive contains **no shim**.
- A separate, **CPU-only** llvmpipe control exercised the dispatch,
  fence, mapped-memory barrier and 64-value readback. The sealed shader
  passed; changing its expression to `2*i+2` produced `mismatch at 0: 2`
  and exit 1. This control cannot print the hardware-success marker and
  is not shipped. Its diff and output are in
  `artifacts/builds/a733-pvr-sw-oracle-cm1NOk/`.

Raw local results: `artifacts/builds/a733-pvr-lab-20261124/` (kernel
logs and `dt-check-yJHlqE/`); `artifacts/builds/a733-pvr-mesa-20261124/`
(`logs/arm64-icd-smoke.log` and `host/smoke/results/`). The latter's
`dl/` contains both source archives, and its `env-lock/` has the actual
build container (`mesa-build-image.tar.zst`, SHA-256
`b941e3b465c38b2569a33bfba27ec5c25ec07156bce9e1ec0f16c8630c7f5efa`),
Debian package inventory and matching extra arm64 `libstdc++6` package.
The extra package was used for the private runtime, not for compiling Mesa.
See the
[bench gates and rollback procedure](../../docs/archive/2026-11-24-powervr-offline.md).
The next discriminating evidence is the **live GPU_CORE status and
rail/clock handoff**, then actual IRQ, firmware start, memory traffic and
compute completion. No conformance, presentation or performance claim.

## Firmware and userspace contract

The private compute probe used `PVR_SHIM_ENHANCEMENTS=35421`. That value
can now be reproduced from the **published driver metadata layout**, rather
than inferred from a passing pipeline:

```bash
python3 tools/powervr-lab/firmware-contract.py "$KERNEL_SRC" "$SEALED_FIRMWARE"
```

This host-only check (Python 3.10+) first checks the exact firmware and
kernel feature-map hashes. It reads only the documented metadata after
the original firmware program to interpret capabilities; it does not
decode instructions, emulate or boot the firmware. Against the sealed file:

- Header: BVNC `36.56.104.183`, version `1.1`, build `6976702`. The
  firmware processor is **MIPS**, with a 36-bit physical bus and BRN63553.
  This selects the MIPS wrapper and remap-5 workaround in the 7.2.9
  KMD. It is not the A733 companion RISC-V core.
- The metadata has 29 parameter values. It advertises compute, one
  cluster, 16x16 tiles and a 512-bit SLC cache line. These are declared
  properties, not a measured workload.
- KMD-internal quirks `44079` and `63553` are **not** in either list
  that 7.2.9 exports to Mesa. Its projected userspace queries are:
  no must-have quirks, no other quirks, one enhancement `35421`.
  The simulated pipeline used those lists; a real ioctl trace on the
  board remains a separate check.
- The only changes from 7.2.9's `include/uapi/drm/pvr_drm.h` to this
  Mesa snapshot's `include/drm-uapi/pvr_drm.h` append a firmware-version
  query and its response struct. Both the 7.2.9 KMD and shim advertise
  DRM driver version **1.0**. Mesa's `pvr_drm_get_fw_info()` only issues
  that query on DRM **1.1+**; otherwise it assumes firmware **1.0**.
  That explains the synthetic GS RTA warning despite a **1.1** blob.
  Replacing the blob or bumping the DRM minor without implementing the
  interface is not a fix. This fallback is conservative, not evidence
  that compute failed.

## Additional offline coverage

- **Zink/EGL:** the sealed AArch64 `libEGL`, `libGLESv2`, Gallium and ICD
  created a surfaceless ES context using the test-only `.183` shim in
  the Trixie guest environment. It reported EGL 1.5, OpenGL ES 3.1 and
  `zink Vulkan 1.2(PowerVR B-Series BXM-4-64 MC1 (IMAGINATION_OPEN_SOURCE_MESA))`.
  The same process without the shim failed `eglInitialize` with `0x3001`.
  No draw, readback, swap or compositor was tested. This is not a GL
  conformance result or a board rendering result. Scratch probe source,
  library list and both logs: `artifacts/builds/a733-pvr-zink-oracle-yeZgjO/`.
- **Kernel probe:** an AArch64 QEMU `virt` kernel built from the same
  candidate source passed `pvr_tests.decode_gpuid_string`. The enabled
  synthetic node with only `core` reached the A733-specific check and
  failed with `-EINVAL: missing GPU fabric clocks`. Adding `mem` and
  `sys` but not `ahb` yielded `-ENOENT: failed to get AHB clock`. With
  the node disabled, there was no probe and KUnit still passed. No
  hardware register model was needed to exercise those paths.
  Guest Image `7cf43ef2d110e9f98ed52698abecbb90289efb6506453dcbf935e56e3bf22bdb`
  is **not** the trial Image. Build, DTs and consoles are in
  `artifacts/builds/a733-pvr-kunit-cgtnYz/`.

## Relief renderer and processing add-on (offline, 2026-11-24)

The [renderer, CPU filter and replay procedure](relief/README.md) are
separate from the original boot archive. Source checkpoint `50cd0ce`.
The local evidence directory is `artifacts/builds/a733-pvr-relief-aFZIuj/`.
No kernel, DT, firmware, Mesa source or power policy changed for this work.

**Image correctness.** Host Mesa 26.2.5 lavapipe (LLVM 22.1.8) ran a
compute dispatch, fragment draw, transfer and fence. The entire 769x461
RGBA readback matched the independent scalar oracle; direct arithmetic
before optimization and the final tiled renderer produced the same PPM.
`tidal-relief.png` is a lossless preview from that **software Vulkan**
frame, not a screenshot from an Orange Pi. Exact inputs and output:

```text
595681fe6699eea5b587f54d1d57bc2943a47240a5127c3fca4ed534ca152813  chain.pgm
ac96b5569fa0719a433cfee19044931e21d3ec25c8b85c8fb228fae82d37283f  delivery.ppm
3aae488bcf8d89cd7560eb258ec04b0acb016ed52f5addbffb49536027f0094a  tidal-relief.png
```

Both Vulkan kernels passed eight fixtures, including single-axis images,
all height levels, a coastline on a tile boundary, unaligned packed words
and partial workgroups on both axes. The regression rejected a corrupt
alpha byte, wrong row order, truncated readback and malformed PGM. Changing
an actual uploaded palette entry made the checked export report the first
bad channel and leave **no output image**. The Khronos validation layer
1.4.309 was loaded on the workstation with synchronization validation
requested; no validation errors or hazards appeared (`delivery.log`,
`delivery-cases.log`). This is not Vulkan conformance testing.

**Processing without DRM.** The shipped static ARM64 CPU filter, executed
under QEMU, matched the small fixtures, the packaged 65x41 PPM and the full
769x461 print exactly. It exercised NEON interior lanes and scalar tails.
The native host CPU filter also matched. These are pixel checks, **not
measurements of Cortex-A55/A76 throughput**.

**Shipped ARM64 Vulkan submit path.** Independently of the no-op BXM
shim, the actual add-on `relief` executable and SPIR-V also ran under
`qemu-aarch64` against **arm64 lavapipe**. Both variants submitted,
drew and read back all 10,660 RGBA bytes of the bundled 65x41 input;
both matched the expected PPM expanded with alpha 255. RGBA SHA-256:
`aee5aa80e4e2e435a22b83813da98c7ef344cabd63526905e64b32394e6d464c`.
The device was `llvmpipe (LLVM 19.1.7, 128 bits)`, vendor `0x10005`,
not PowerVR. See `software-arm64-run/test.log` for the selected driver.

The local oracle image `powervr-lab:a733-relief-lavapipe-arm64`
(`sha256:df3ddfd16621167665ccd70dc0111a17f0b10dcfe9f35932ec674c127fb7fde6`)
adds Debian `mesa-vulkan-drivers:arm64` `25.0.7-2+deb13u1` to the
build image. `libvulkan1:arm64` is `1.4.309.0-1`. Replay with the
add-on mounted read-only at `/pack`, an empty scratch `/out` and **no**
GPU/shim or network. Inside that container:

```bash
cd /out
# For this exact, manifest-verified single-image P5 only.
tail -c $((65*41)) /pack/islands-small.pgm > heights.u8
export HOME=/tmp LP_NUM_THREADS=1 MESA_SHADER_CACHE_DISABLE=true
for mode in direct tiled; do
    timeout 90 qemu-aarch64 -E VK_DRIVER_FILES=/usr/share/vulkan/icd.d/lvp_icd.json \
        /lib/ld-linux-aarch64.so.1 --inhibit-cache --library-path /usr/lib/aarch64-linux-gnu \
        /pack/relief --software /pack "$mode" 65 41 heights.u8 "$mode.rgba"
    echo "aee5aa80e4e2e435a22b83813da98c7ef344cabd63526905e64b32394e6d464c  $mode.rgba" | sha256sum -c -
done
```

**What changed for the BXM compiler.** Using the staged AArch64 Mesa ICD,
the `.183` no-op DRM shim and `PCO_DEBUG_PRINT=cs,vs,fs,stats`, we created
both the compute and graphics pipelines under QEMU without submitting.
The `.796` control was rejected; without the shim there was no Vulkan
device. The compiler, not a timer, reported:

- Initial arithmetic fragment palette: **373 instruction groups**, 4,688
  bytes of code, 33 temporaries, zero scratch. An attempted inline GLSL
  constant table made it worse: 1,662 groups and 1,024 scratch bytes.
- Shipped palette in a read-only GPU buffer: **135 instruction groups**,
  1,768 bytes of code, 14 temporaries, zero scratch or spills. This is a
  64% reduction in static fragment instruction groups for **this shader**;
  it is not a frame-rate or power claim.
- The final direct/tiled compute shaders use 236/248 groups respectively
  (initially 228/299), with zero scratch or spills. The tiled variant has
  fewer input fetches per complete workgroup but needs shared memory and
  a barrier. Neither variant is designated fastest on hardware.

Pre-change shaders are in `experiment/{color.frag,relief.comp}`, with
first-pass stats in `bxm-before/`. The rejected table and its compiler logs
are in `experiment/lut.frag` and `bxm-experiment/`. Final device selection,
compile logs, per-stage statistics and no-device control: `bxm-delivery/`.
`check-bxm.sh` reproduces the final pipeline check without a physical GPU.

**Artifact.** `tidal-relief-arm64.tar.zst`, 335,142 bytes,
SHA-256 `35aeed7718a6490ac603ddf30144ed2013ace3354232be5e869e38cef68de8c8`.
All 12 payload entries passed SHA-256 verification after fresh extraction.
Extract into a **new ordinary directory**, not over a system prefix.
The add-on contains two executables, four SPIR-V modules, palette, Python
front end, small input and expected PPM, documentation and attribution.
It contains no ICD, shim, firmware, kernel, service, installer or boot
files. Only its GPU path needs the matching trial Vulkan runtime. No
switch to an enabled DT or timing experiment follows from these results.

## Single-pass 4K rendering and verified export (offline, 2026-11-24)

Source `436666e`; evidence `artifacts/builds/a733-pvr-fast-MohEsV/`.
`raster` shades directly into the attachment, with no compute pass.
`export` dispatches directly into the host-visible output, with no draw,
attachment or image copy. At 3840x2160 the latter eliminates 63.28 MiB of
logical full-frame resources relative to the split pipeline (field plus
color attachment). Input goes straight into the mapped upload allocation.

**Measured on the workstation, not the A733.** Intel i7-8665U, Mesa
26.2.5 lavapipe (`llvmpipe`, LLVM 22.1.8), two worker threads, CPU
affinity 2,3, no validation layers during timing. Each figure is the
median of eight timed one-shot processes per path, interleaved after
one warm-up each. Every output was compared to a separate reference
outside the timer. Times include process startup, and are not GPU timestamps.

- Raw 3840x2160 render to RGBA file: split `direct` 241.91 ms, split
  `tiled` 319.87 ms, fused `raster` 184.86 ms, fused `export` 159.60 ms.
  This halves the time vs tiled; no claim about physical BXM bandwidth.
  Full samples and binary/shader hashes: `raw-4k.json`.
- Verified 769x461 PGM-to-PPM: previous released CLI and matching native
  build (`tiled`, Python reference) 882.37 ms, new `tiled` 131.01 ms,
  `raster` 93.53 ms, `export` 96.06 ms. That is **9.19x** for the
  complete checked `export` workflow, not the shader alone. All four
  wrote the same PPM. `shipped-vs-v1.json` pins the old and new builds.
- Isolating the checker at 4K, same fused `export` shader: buffering and
  comparing in Python took 670.26 ms end to end; comparing the readback
  scanline by scanline inside the native CPU filter took **411.21 ms**.
  `stream-vs-buffered-4k.json` records both. The shipped path still checks
  every channel, including alpha, using an independently supplied palette.

Replay with [the timing recipe](relief/README.md#reproduce-the-timings).
For the previous-release case, pass `--baseline-cli` pointing at the old
add-on's `atlas.py` and `--baseline-build` at its `native-final` directory.
For the checker-only comparison use `buffered-checker/atlas.py`, this
evidence directory's `native-final` and `--baseline-variant export`.
The final native and arm64 products are `native-stream/` and `arm64-stream/`.

**Correctness.** Both new paths matched the independent Python reference
for the entire 4K frame. `verified-4k.ppm` SHA-256:
`af50118a7623df25a4e6f70fe31d71e3e6cbe07db3abc0c6a1e0c70400242f2e`.
The PNG `tidal-relief-4k.png` is from **the raster draw** on lavapipe,
not the CPU oracle or a board screenshot. All four Vulkan modes passed
nine edge/boundary cases, including 4095-wide rows. Native and QEMU-arm64
CPU checkers rejected a late bad alpha and a truncated RGBA file. Both
the Python and native checked-export modes rejected an actually altered
palette without publishing a print. Khronos validation and synchronization
validation produced no errors in the workstation checks (`stream-check.log`,
`raster-4k.log`, `export-4k.log`).

The shipped ARM64 Vulkan executable also **submitted** both new paths
against arm64 lavapipe under QEMU. Both produced the same 65x41 RGBA
hash as the preceding add-on (`arm64-sw/`). With the staged **PowerVR**
ICD and test shim, all four paths **compiled only**; fused raster's
fragment shader used 315 instruction groups and fused export's compute
shader 309, both with zero scratch and zero spills (`bxm/`).
The 257-per-side board limit and real-device gates still apply.

**Add-on:** `tidal-relief-fast-arm64.tar.zst`, 339,440 bytes,
SHA-256 `dbca221b5a010d9b46f607d65ed7ca749d9f5f3a8807a989bec6a433b953825d`.
All 14 entries listed in `SHA256SUMS` verified after fresh extraction.
The original add-on remains unchanged; neither package installs boot files.

## Island Orbit: persistent 3D scene (offline, 2026-11-24)

Source `15218c1`. Reproduce using the [scene guide](scene/README.md).
Evidence root: `artifacts/builds/a733-pvr-scene-53P6If/`. Two GLES draws
per frame (background and indexed terrain); no per-frame texture upload,
mesh rebuild, or window-mode readback.

- **Geometry vs image:** On this island asset, simplifying flat seabed
  patches reduced 32,768 terrain triangles to **22,400** (-31.64%). Against
  the dense mesh at three camera angles (-44, 28, 117 degrees), the 99th
  percentile foreground pixel error was **zero in every view**; the largest
  channel difference was 2/255. Uniform 64-grid decimation instead yielded
  99th-percentile errors of 83, 105 and 102. These are image comparisons
  over the terrain silhouette union, excluding shared background (`quality.log`).
- **Animation:** A 17-frame orbit produced the same final PPM as a fresh
  single draw at the same angle. The SDL path also drew and swapped three
  frames on SDL's offscreen driver without opening a desktop window.
- **Timing:** Native x86-64 llvmpipe LLVM 23.1.4, two workers pinned to
  CPUs 2,3, eight interleaved 24-frame sessions per mesh. Median elapsed
  time was 2,204 ms for the dense mesh and 2,005 ms for `water` (~9% lower).
  Samples were noisy and overlap: 1,589-3,240 vs 1,680-2,368 ms. This
  includes setup and final readback, and does **not** establish on-board FPS.
  Full samples, executable/asset hashes and controls: `scene-timing.json`.
- **AArch64:** The packaged executable drew full and water-optimized frames
  under QEMU using the staged AArch64 Zink runtime **over arm64 lavapipe**;
  the water PPM hash is
  `f02909a4fce7cb46a6d3a6c4dea1e1a631e161ecba720ae8eb1679a7c15ed7f9`.
  Separately, the BXM `.183` shim and staged PowerVR ICD linked both ES
  programs (`link-final.log`); no draw or pipeline execution was claimed.
- **Package:** `island-orbit.tar.zst`, SHA-256
  `6bea494cd7cc1009240da35d5e8ffcfad10d2b55a254aef7ef9ff50de4558e22`.
  The x86 workstation viewer and headless arm64 binary ship with the
  baked scene. Eleven manifest entries passed fresh-extract verification.
  `island-orbit.png` is an unretouched native llvmpipe readback.

## BXM color arithmetic vs memory (offline, 2026-11-24)

Sources `9f88f4d` and `4f5c09d`. Evidence in
`artifacts/builds/a733-pvr-alu-NibVyn/`. The six-path lab adds an
explicit tradeoff, not a change to the default or an A733 speed claim:

- **Target compiler:** In the final AArch64 PowerVR build on the `.183`
  fixture, `raster`/`raster-table` produced **315/252 fragment instruction
  groups**; `export`/`export-table` produced **303/240 compute groups**.
  All four used 15 temporary registers, zero scratch and zero spills
  (`target-final/`). Clamped row/column reuse also reduced the direct
  compute path from 231 to 225 groups. A floating-point color experiment
  grew the code and was not shipped.
- **Tradeoff:** The table variants upload **400,512 bytes instead of
  1,024** before the same packed heights. The table stores 149 light
  levels with normal, contour and coast colors. Exhausting *all*
  **9,764,864** height / lowest neighbor / light combinations against
  the independent `cpu.c` arithmetic found no difference, including
  alpha (`verify-table.c`, `domain.log`). An intentionally wrong table
  failed readback verification; a truncated table produced no output.
- **Execution:** All six modes matched the scalar on nine test scenes.
  The two new modes also produced the known 65x41 bytes on arm64 lavapipe
  under QEMU. At 4K the interleaved x86 lavapipe raw-export medians were
  **201.69 ms arithmetic vs 176.45 ms table**, and raw draw+readback
  **224.68 vs 213.39 ms**, eight samples per path, two workers. At
  769x461, table raster was **slower** (53.86 vs 48.77 ms). All outputs
  were compared byte for byte with the pre-existing PPM; no validation
  layers in the timing run. Samples overlap and the larger table changes
  cache behavior. Neither compiler counts nor host timing pick an A733
  winner. See `tones-4k.json`, `tones-poster.json`, `cases.log`.
- **First usable hardware timing:** `render ... --sample` measures the
  *existing* submit call and fence wait with the host monotonic clock;
  no repeated submissions, GPU timestamps or DVFS changes. The staged
  PowerVR queue sets `timestampValidBits = 0` (`pvr_physical_device.c`);
  the two lavapipe controls reported 64. Checked the single-sample count,
  exact interval sum, matching pixels and absence of samples in normal
  mode. Board refusal and pipeline-only refusal still apply. Hardware
  interpretation needs exact boot artifacts, UART, qualified rails and a
  proven dispatch; a single noisy sample is not sustained performance.
- **Final processing add-on:** `tidal-relief-tones-arm64.tar.zst`,
  534,947 bytes, SHA-256
  `6a65b90d38997ef5a887f389bd7aa13a61a571857f9d3b63efccec317bc2bc4c`.
  Seventeen manifest entries passed fresh-extract verification. No boot
  files, Mesa source changes or shim are part of the add-on.

## Tidelight: cast shadows and open water (offline, 2026-11-24)

Source `90b358e`; artifacts `artifacts/builds/a733-pvr-light-mrMRjz/`.
The terrain is still one indexed draw (22,400 triangles on this map).
Screen-filling sea and sky are the second draw, at far depth. A low,
fixed sun is baked with three diagonal horizon sweeps. A static 288 KiB
cube-map base level supplies angular ridge heights and cloud opacity for
the sky and reflected water. No per-frame shadow pass or geometry upload.

- **See the change:** `before-after.png` compares the previous and new
  release at the same yaw with their respective camera elevations. The
  960x600 `tidelight.mp4` contains 144 rendered orbit frames over six
  seconds of playback, not a capture of measured real-time performance.
- **Controls:** The optimized and dense meshes differed by at most 1/255
  per channel at the default view (`lod.json`). At yaw -44, both offshore
  profiles matched at all 117,488 pixels distinguishable from the
  background-only control. A 25-frame run matched a single draw at the
  same final yaw and wave phase. With yaw fixed, changing only time
  changed the water. Ridge-shadow direction, penumbra, tide level and
  cube seams have independent bake tests.
- **Cost, not a blanket speedup:** Native x86 llvmpipe, affinity 2,3,
  two workers, same 24-frame orbit, one warmup then eight alternating
  timed sessions per profile, including setup and final file output.
  In `paired-session.json`, previous viewer 341 ms vs quality 628 ms.
  In a separate paired run (`offshore-pair.json`), quality 800 ms vs
  lean 656 ms (18% less time). Do not combine the medians across runs
  or extrapolate either software result to the A733.
- **Processing:** For a 4096x4096 8-bit input, two fresh processes per
  implementation, median peak **total process** RSS dropped from 79.3
  to 37.7 MiB (`filter.jsonl`). The streaming filter keeps only adjacent
  vertical footprints rather than 4,096 rows of floating-point intermediates.
  Output hashes matched; rebaking the shipping PGM also reproduced all
  eight assets byte-for-byte after the streaming change.
- **Target boundary:** Both profiles drew with the AArch64 executable,
  staged Zink and ARM64 lavapipe under QEMU. On the BXM `.183` no-op
  fixture both linked their ES programs without submitting work. No
  presentation, frame rate, power or thermal claim on silicon follows.
- **Bundle:** `tidelight-dual.tar.zst` (394,962 bytes), SHA-256
  `fc49b4e1e4a4c81b65f569990e8a840d45261abaeca890e8876becba4888bee6`.
  Both complete asset profiles, workstation viewer, headless ARM64 tool
  and instructions passed fresh-extract verification (20 manifest entries).

## Tidelight texture storage and static geometry

Source `dc5057b`; evidence `artifacts/builds/a733-pvr-rate-SlEdUj/`. The new
release defaults to compressed color with the **original sampled geometry**.

- **Footprint:** Logical texel/block payload, including all requested mip
  levels of all three textures, drops from 808,270 to 196,701 bytes
  (75.7%). `scene/image-layout.c` independently queried the packaged
  AArch64 PowerVR `.183` ICD on the no-op fixture. Native Vulkan RGB8
  optimal sampled cube images were unsupported. With an RGBA8 sky as the
  raw Vulkan comparator, the driver reports **936 KiB vs 204 KiB** for
  three unbound images, including alignment and the compact R8 mip chain.
  No pixel jobs or image backing allocations in that query; this is not
  a measurement of Zink residency or DRAM traffic (`layout.log`).
- **Build:** Pinned Google EtcTool RGB8, numeric error, effort 100, one
  job, full independently encoded mip chains. Hashes of `surface.etc2`
  and `horizon.etc2` respectively start `4c190d45763d253c` and
  `760885de360822f1`; lengths 43,704 and 65,616 bytes. A separate build
  reproduced both bitstreams. Debian `etc1tool` 34.0.5-12 also produced
  valid compatible blocks, but had higher full-frame error at all three
  views and was not used for the release.
- **Quality:** At yaw -44, 28 and 117, `compare_textures.py` reported
  whole-frame RGB8 RMSE 2.129, 1.521, 1.897, respectively, versus raw.
  Worst single channel errors 97, 51, 72; the color is **not lossless**.
  A separate diagnostic storing filtered elevation, land/water blend and
  foam mask as RGB8 matched every byte across the three workstation views
  and the tested AArch64 Zink/lavapipe view. `material-comparison.png`
  shows the same crop, raw / compact / absolute difference amplified 6x.
- **Geometry:** Optional four-byte packed static vertices remove the
  terrain vertex shader's texture lookup without increasing VBO size.
  The 22,400-triangle mesh references 11,457 distinct vertex indices;
  that is not a count of cache misses. At fixed compressed textures,
  rounding each filter axis to eight bits (rather than retaining ideal
  bilinear precision) kept native llvmpipe deviations to at most 1/255.
  The AArch64 Zink/lavapipe result still differed on silhouettes (p99
  maximum-channel error 9, worst 186 at -44). Static geometry therefore
  remains an option, **not** the default. Incorrect packed coordinate
  order, bad mip length and ambiguous raw+compressed inputs were rejected.
- **Timing:** Eight alternating 24-frame software sessions after warmup.
  Default compact vs raw: 3.64 vs 3.45 s medians (`timings.json`, loaded
  workstation); separately static-compact vs raw: 747 vs 718 ms
  (`ship-timing.json`). These include initialization, final readback and
  output. They do not show a speed win or establish A733 frame rate.
  A shader experiment skipping underwater sky evaluation matched the
  images but had overlapping timings and was not included.
- **Delivery:** `tidelight-atlas.tar.zst`, 529,821 bytes, SHA-256
  `efd98d481eb8c53e2578df144ca9b46fcab1aafb2c358cd2edf30ec24cf66990`;
  29 manifest entries verified after extraction. Default, static, and raw
  assets included. AArch64 Zink/lavapipe rendered compressed sampled and
  static paths; both linked on the `.183` no-op fixture without drawing.
  No changes to Mesa, boot artifacts or the hardware qualification gate.

## Zink scene: BXM pipeline replay (offline)

`artifacts/builds/a733-pvr-replay-dNOT1S/`; see `scene/replay-bxm.sh`.
The check now goes beyond GLES linking. Capture and replay run in
**different** containers: the first draws the scene on AArch64 lavapipe;
the second has the `.183` PowerVR fixture and a pipeline-creation tool,
not the viewer. Captures are read without changing their API, pipeline
state or SPIR-V after the draw.

- **Failed controls:** The original software Vulkan 1.4 capture replayed
  both pipelines on lavapipe but correctly failed on the BXM's Vulkan
  1.2 device. A new capture using a genuine 1.2 loader still specified
  unsupported dynamic state, and Fossilize **skipped both** pipelines.
  A first experiment filtering capabilities inside the capture layer
  crashed on software before drawing and was discarded.
- **Portable path:** The lab-only loader frontend filters 12 device
  extensions on llvmpipe, before Zink chooses state (141 of 153 exposed);
  the capture uses an unmodified Fossilize layer. Neither the filter
  nor the old Vulkan loader is loaded in target replay. The reduced
  sampled capture reproduced the original software frame byte-for-byte.
  This is a real Zink draw path that the target compiler accepts, **not**
  the full-capability state a physical BXM would necessarily choose.
- **Default:** The terrain and background pipelines both compiled on
  the packaged BXM driver. Terrain vertex/fragment recorded **172/588
  groups**, background **40/712**, no scratch or spills. The capture
  references an unused global descriptor-set layout that Fossilize
  skips; neither pipeline uses it. Require `Playing back 2 graphics
  pipelines`, two VS and two FS compiler records, not merely exit zero
  or the final count of parsed objects.
- **Static fix:** Under the same reduced capture settings the original
  two-attribute static terrain pipeline was skipped (only background
  compiled). Representing `[x,y,h,h]` as a single **RGBA8_UNORM** input
  fixes that path without increasing its four-byte stride. The captured
  terrain vertex shader now compiles to **166 groups and 19 temporaries**,
  versus 172 and 21 for sampled displacement; other stages are unchanged
  and spill-free. At the default view the format change alone differed
  by at most 1/255 on native llvmpipe and AArch64 Zink/lavapipe. This
  does not remove the previously recorded static-vs-sampled differences.
- **Release:** `tidelight-replay.tar.zst`, 529,908 bytes, SHA-256
  `177146db96f2d86b8171c19fdb93d9b4d64129cce2bc386b7caa77d1f1b97b28`.
  All 29 files verified after extraction. The shipped static profile
  passed the complete replay script again (`closure-static/`).
  No target draw, hardware throughput, firmware boot or power-domain
  qualification is claimed; no test loader, shim or boot files shipped.
