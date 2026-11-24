# PowerVR: Orange Pi 4 Pro consumer and first board trial

**Status: offline candidate, not a promoted boot set.** The initial
milestone is one verified compute dispatch on the actual open driver.
Enumeration, a render node, shader compilation, and a software Vulkan
implementation are four different things; none proves this milestone.

## What changed from the Jammy trace

Jammy 1.0.6 established provider-side behavior but yielded no identifiable
PowerVR Services module. The primary consumer evidence here is a different
image: [Armbian Orange Pi 4 Pro vendor XFCE, 26.11.0-trunk.137](https://github.com/armbian/community/releases/tag/26.11.0-trunk.137),
kernel `6.6.98-vendor-sun60iw2`. Compressed image SHA-256
`073f236ae6a937102a7589d776dd4ffaaa8c09f86b8c6f38c1f76f127ac2d499`.
No runtime trace from a board is implied.

- Module SHA-256 `411c67a6c101b3ea86fc799f952e997eb841bf48c0f506bba525db55572f583b`;
  board DTB `84f386f77440a6b7f485b5862fd314faa09530711e310c4d214a8fd49896b245`.
  The GPU node attaches to **GPU_TOP, ID 5** and DCDC4. A separate NSI
  child for GPU traffic also refers to ID 5.
- IDA EAs for the relocatable module: `SysDevInit` calls
  `sunxi_platform_init` at `0x1213c4`. After regulator enable, voltage
  setup and runtime resume it stores zero at **`0x07066020`** and eight
  at **`0x07066000`** (`0x1235e4`, `0x123610`): the configuration and
  policy of **GPU_CORE, bank 6**, not GPU_TOP.
- `sunxi_enable_clks_wrap` (`0x122318`) takes parent and candidate-parent
  references, deasserts the bus reset, enables the bus then functional
  clock, and sets bit 27 at CCU `+0xb20`. The A733 CCU already owns that
  update strobe. The vendor then selects a frequency; the lab candidate
  does not. The bin tables agree on 800000 uV at 400 and 600 MHz, not
  on a universal voltage for 1008 MHz.
- `sunxiPrePowerState` (`0x122960`) can enable clocks, runtime-resume
  and request bank 6 on. A distinct flag-4 path restores the regulator
  and IRQ handler. `sunxiPostPowerState` (`0x122b10`) can request bank 6
  off, runtime-idle, then call `sunxi_disable_clks_wrap`; the flag-2
  path can also stop the IRQ handler and disable the regulator. The
  disable wrapper gates bus then core, drops 200/300/400/600/800 MHz
  and parent references, and **asserts reset last** (`0x1217dc`).
  Do not assume either the startup or shutdown is exactly reversed.
- The matching kernel Image (`ff7433237b040d46503c8509bc8d184e08db126dce9693b0a808fa36ead82252`)
  has two **critical** GPU fabric gates, verified against its embedded
  BTF and `System.map`: AHB at `+0x5c0` bit 7, MBUS at `+0x5e0`
  bit 16. Neither is the bus gate at `+0xb24` bit 0. The port models
  these as ordinary consumer-voted clocks.
- The Services path can defer firmware initialization until device open:
  `pvr_drm_open` -> `PVRSRVDeviceServicesOpen` -> `PVRSRVCommonDeviceInitialise`
  -> `RGXInit`; `InitFirmware` calls `RGXLoadAndGetFWData`. This is
  **not** how the open 7.2.9 KMD probes: it gets PM, reads BVNC, loads
  firmware and waits for `firmware_started` before registering DRM.

Local large inputs and saved IDA database are under workspace
`artifacts/re/pvr-armbian-26.11-trunk.137/`. The `powervr` research repo
checkpoint `34f2254` includes input hashes, clock-descriptor decoding,
and `debugfs` reproduction at partition byte offset 33554432.

## What the WIP does not implement

The [standalone patch](../../patches/wip/powervr-a733-7.2.9.patch)
is for integration base `a476c017e705`, not vanilla 7.2.9 or the active
boot DT. It is deliberately specific: no generic-compatible fallback,
no global clock flags, no register writes to the PCK from DRM, no
`dma-coherent` claim, no frequency/voltage requests, and no DVFS.
Only the first interrupt is used for rendering. The lab's reset/clock
shutdown is **not a literal reproduction** of the Services callback.
The rail is held for the driver's lifetime in the lab design; it is not
a tested suspend policy. Regulator boot/always-on constraints in the
*lab* DT can have an effect even with the GPU node disabled.

7.2.9's PCK provider configures timing registers and calls
`pm_genpd_init(..., false)`; GPU_CORE is `GENPD_FLAG_ALWAYS_ON`. This
is **not readback of power status**. The equivalent of bank 6 being
on is a hardware precondition, not an offline result. Similarly the
CCF-reported clock rate is not a frequency measurement. `gpuid` is not
a way to work around an unreadable core. Do not change handoff voltages
or rate to satisfy a software check.

## Bench gates, in order

1. **Recovery first.** Verify card root UUID
   `6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf`, retain the exact current
   normal Image/DTB, modules and metadata, separately retain the proven
   fallback, arrange a supervised reset, keep one persistent UART reader
   and inhibit automatic promotion. Follow [the testing guide](../guides/testing.md).
   An exact recorded host1 fallback is `7.2.9-a733-usb-host-20261009T081554-00004-g4eb9482db71a`,
   Image `d475da9d899f8425836bf15ac3256b7dde7e260cda65a8d61cbee600e0ae0d60`,
   DTB `a73c4d8cb517ec0b0b1a09210c391b268f4dcb3e56ded7fc10463fb766fa757c`.
   This is not a reason to overwrite a newer proven pair. See the
   [recovery record](2026-10-09-usb-host-investigation.md).
2. **Disabled DT first.** Verify the trial against its *own* artifact
   manifest. Boot the named lab DTB with `status = "disabled"`; check
   the actual FDT, `uname -r`, Wi-Fi and the rollback path before any
   driver load. With the provider active, collect read-only PCK policy
   and status for banks 5 and 6 (status addresses `0x07065008` and
   `0x07066008`, low nibble `8` = on; bank 5 may legitimately idle).
   Capture the CCU parent/rate, fabric gates, regulator summary and
   plausible GPU temperature from the board. Do not touch GPU MMIO to
   find out whether an unpowered domain is safe to access. If status
   cannot be read safely, bank 6 is off, or DCDC4/rate cannot be
   qualified, **stop here**. Revisit provider sequencing, not raw writes.
3. **Separate opt-in trial.** Only after reviewing those readings, prepare
   a *new copy* of the lab DTB with only GPU `status = "okay"`; record its
   own hash, verify the decoded difference and strict schema, and stage it
   in the one-shot trial slot. Keep module autoload suppressed until
   UART and preconditions are checked. The generic OTA helper uses the
   **canonical board DTB filename** and stages an AIC8800 module pair;
   it is not a GPU bundle installer. Verify which actual bytes occupy
   the trial slot and verify the complete module dependency tree, not
   just the two Wi-Fi modules. Never extract a bundle over `/boot`.
4. **Probe.** With board identity, physical preconditions and firmware
   hash confirmed, manually load `powervr exp_hw_support=1`, **without
   a `gpuid` override**. Save the complete probe output and bound render
   node, IRQ 63 activity (SPI number, not Linux virtual IRQ), clocks,
   power and any errors. Firmware is the unmodified open-driver *ABI*
   file `powervr/rogue_36.56.104.183_v1.fw`, SHA-256
   `1db1c399c17401d1f79d46c880db81c724d748c784d4639433b076aba2f9c0d2`.
   The firmware **code** is binary-only. The expected `FW version v1.1
   (build 6976702 OS)` is header validation, not a completed job.
5. **One compute dispatch.** Use only the included open Mesa ICD,
   `VK_DRIVER_FILES=/opt/a733-pvr/share/vulkan/icd.d/powervr_mesa_icd.aarch64.json`
   and `PVR_I_WANT_A_BROKEN_VULKAN_DRIVER=1` for this process. No
   global Mesa replacement, shim, loader layers or vendor libraries.
   The probe must identify the **open** driver, device `0x36104183`,
   and the same render node/OF compatible before dispatch. Run
   `pvr-smoke --hardware-compute shader.comp.spv` from the staged lab
   directory with a process timeout. Record all 64 values passing,
   the exit status, console log, before/after IRQ counts and boot ID.
   An absent node, fence timeout, device loss or result mismatch is
   a failure even if a renderer name was printed.
6. **Power management and recovery.** Observe idle/autosuspend, resume,
   then repeat the single dispatch. Capture whether the vote and IRQ
   counts return to expected states and whether there were PCK,
   firmware, DMA or thermal errors. Return through the known-good
   rollback slot and confirm the retained hashes and release. The
   guard acts on the **next reset**, not on a hung CPU by itself.
   Do not proceed to Zink presentation, performance tests, higher OPPs
   or promotion on the strength of one passing compute test.

Record Image, module, firmware, ICD, shader, DTB and exact commands with
each capture. Stock Jammy's glibc 2.35 cannot satisfy the Trixie Mesa
ICD's `GLIBC_2.38` requirement. Do not replace system libc; qualify the
private probe runtime or use a compatible userspace. This bundle is not
a general-purpose GPU-enabled distribution.
