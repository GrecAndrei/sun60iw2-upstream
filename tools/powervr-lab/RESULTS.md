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
