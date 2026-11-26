# PowerVR BXM-4-64 hardware compute validation — 2026-11-26

## Milestone

First mainline-Linux Vulkan compute execution on the Allwinner A733
PowerVR BXM-4-64 MC1 GPU (Orange Pi 4 Pro). 5/5 repeated hardware compute
dispatches passed with zero kernel faults, plus runtime-PM suspend/resume
cycling. GPU idle autosuspend and resume-dispatch both verified.

## Hardware evidence (trial tree, 2026-11-24/26)

Kernel release `7.2.9-a733-pvr-lab-20261124-00024-ga476c017e705-dirty`,
guarded one-shot OTA trial, rollback to `a733-pm-v6-20261124` retained.

- Silicon BVNC read from hardware: `36.56.104.183`
  (`gpu_id=0x240038006800b7` via direct `DRM_IOCTL_PVR_DEV_QUERY` probe)
- Firmware `powervr/rogue_36.56.104.183_v1.fw` booted: FW version v1.1
  build 6976702; sha256 `1db1c399c17401d1f79d46c880db81c7...`
- `/dev/dri/card0` + `/dev/dri/renderD128` created;
  `[drm] Initialized powervr 1.0.0 for 1800000.gpu on minor 0`
- Vulkan device: `PowerVR B-Series BXM-4-64 MC1 driver=Imagination
  open-source Mesa driver vendor=0x1010 device=0x36104183`
- `A733 HARDWARE COMPUTE OK` — repeated 5/5, then 2/2 across a runtime
  suspend/resume cycle (`runtime_status` suspended when idle, active on
  dispatch); temps stable ~45-47 degC
- Direct ioctl probe (`artifacts`-local tool): `DRM_IOCTL_VERSION`=
  powervr 1.0.0, `GPU_INFO_GET`/`RUNTIME_INFO_GET`/quirks size-probe all
  rc=0 — kernel UAPI fully healthy

## Silicon workarounds required (all validated)

1. **gpu0 glitch-free mux deadlock**: `GPU0_CLK_SEL` resets to `PLL_GPU0`,
   which is stopped at boot, so reparenting to `PLL_PERIPH0_400M` never
   latched. Fixed with `CLK_OPS_PARENT_ENABLE` on `gpu0_clk` plus polling
   the `GPU0_UPD` update bit (BIT(27)) to completion in `ccu_mux`/`ccu_gate`
   before the old parent reference is dropped. Kernel commit `53fe5a28b`.
2. **GPU_CORE power domain sequencing**: the PCK-600 `GPU_CORE` bank only
   powers on after the fabric clocks run and the bus reset is deasserted.
   Power-on order: GPU_TOP pd -> ahb -> memif -> reset deassert -> socif
   -> core clk -> GPU_CORE pd; power-off reverses it.
3. **Stale runtime-PM error** from an earlier failed probe blocked reprobe;
   `pm_runtime_set_suspended()` before `devm_pm_runtime_enable()`.
4. Handoff guard: only 400/600 MHz and 800-960 mV passive OPPs accepted;
   no voltage requests are ever made. The driver holds a lifetime enable
   vote on DCDC4 so suspend cycles cannot drop the rail.

## Userspace findings

- Mesa powervr Vulkan driver rejects non-conformant experimental silicon
  unless `PVR_I_WANT_A_BROKEN_VULKAN_DRIVER=1` is set; this was the entire
  "no Vulkan devices" blocker. The ioctl path was always healthy.
- Master `vktest.c` in `tools/powervr-lab` now sets the opt-in itself.
- Correct ICD filename: `powervr_mesa_icd.aarch64.json`.
- Mesa warnings observed (non-fatal): missing FW support for GS RTA
  (feature disabled), core-count fetching unimplemented (set to 1).
- VDD-GPU-SRAM is ELDO3 per schematic, but no ELDO regulator is registered
  by the mainline AXP8191 driver at all; the rail stays boot-firmware
  managed, which is why the GPU operates without driver control of it.
  Runtime control of ELDO3 remains an open item, not a blocker.

## Integration-tree validation (2026-11-26)

Guarded one-shot trial of the integrated `kernels/a733-v7.2.9` tree
(driver + binding + DT node merged back, debug `pvr-step` instrumentation
stripped). Kernel release `7.2.9-00031-g53fe5a28bab6-dirty`, integration
commits `6004f2344` (driver) + `1428959b2` (binding) + `cd00f5318` (DTS).

- trial Image sha256 `049e2d5ef1a8c12ac0bc8e3e1853aa2d21d9ebbb...`
- trial DTB sha256 `4ea402b0b21c85747cf678124233f02c0fba9ce8...`
  (pvr-lab variant staged under the standard boot name per OTA design)
- modprobe powervr exp_hw_support=1 rc=0, firmware booted,
  `[drm] Initialized powervr 1.0.0 for 1800000.gpu on minor 0`
- 3/3 repeated `A733 HARDWARE COMPUTE OK` plus 1/1 across a runtime
  suspend/resume cycle (idle state `suspended`); zero powervr
  fault/error lines in dmesg
- deploy-a733-ota.sh gained an `A733_DTB` override with the trial DTB
  staged under the standard U-Boot boot name, plus DTB basename
  passthrough; rollback path unchanged


## Limitations

- Driver still requires `exp_hw_support=1` and is tainted out-of-tree
  quality; Mesa itself labels the implementation non-conformant for this
  BVNC. This is experimental silicon validation, not production support.
- No DVFS: only the two passive handoff OPPs are accepted; no voltage
  scaling, no higher OPPs, no thermal stress testing performed.
- Suspend-to-idle with GPU active not yet tested; runtime PM only.
