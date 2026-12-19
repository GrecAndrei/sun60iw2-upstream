# A733 USB3 SerDes driver rewrite — 2026-12-19

## Status

The rewrite was written and built offline. **It has not run on hardware.**
Nothing here is a hardware result. It is not merged into
`debug/a733-v7.2.9`, and the WIP patch exports are unchanged.

## What changed

The USB 3.1 controller previously depended on four laboratory drivers, a
DWC3 core change and a delayed UTMI handoff. These are replaced by two
drivers that follow the shipped image's register sequences (Image SHA256
`fa1f28e4e6b53dc5976e626d3d104f5ac94255bd2df3e5e676ebba50eab81f9a`).

**New `phy-sun60i-a733-serdes.c`** (compatible `allwinner,sun60i-a733-serdes`,
node `phy@6c00000`) is a single provider for three things:

- clocks: `SERDES_CLK_USB3_HCLK` and `SERDES_CLK_USB3_ACLK`, the gates at
  bits 16 and 17 of the control register at offset 0x8;
- a reset: `SERDES_RST_USB2_PHY`, the active-low bit 4 of the same register;
- a PHY: `SERDES_PHY_COMBO0_USB3`.

At probe it enables the 1.8 V supply and the bus and MBUS clocks, and
deasserts the subsystem reset.

Combo PHY 0 `init` runs in the shipped order:

1. power up (two writes);
2. combo clocks on;
3. orientation and the 223-entry PMA profile;
4. PHY reset pulse, lane control, PIPE reset, request, DP reset;
5. the conditional PMA 0x18010 write;
6. a wait for PMA ready.

`exit` reverses this. Initialization is repeatable: there is no warm-state
refusal and no `-EBUSY` on suspend.

**The reworked `phy-sun60i-a733-dwc3-usb2.c`** takes its reset from the
SerDes provider. `init` asserts reset, writes the calibration and tuning, and
deasserts reset last, as the shipped image does: there, `combo_usb2_clk_set(1)`
runs only after `sunxi_phy_init` has programmed the PHY. The old driver
released bit 4 when a clock was prepared, before programming. The removed
UTMI mux (bit 21), the handoff and the late reset pulses compensated for that.

Mainline DWC3 calls `phy_init` before `dwc3_core_soft_reset`. With the USB2
PHY released at the end of its `init`, the UTMI clock should be running when
`DCTL.CSFTRST` is issued. This is the hypothesis Image A tests.

**Removed:**

- `serdes-usb-bus-lab`, `combo0-control-lab` and `combo0-usb3-phy-lab`, with
  their bindings and `tools/testing` scripts;
- the A733 branch in `dwc3_core_soft_reset`;
- the CCU `U3_UTMI`/`U2_PIPE` overrides and the `-usb2-trial` DTB.

**Kept:** `serdes-ref-lab` remains the SerDes `ref` clock. The RTC clock
controller already describes this gate as `CLK_HOSC_SERDES0`, but registering
it also brings up the SoC RTC, which has no interrupt in the device tree and
could become `rtc0` ahead of the HYM8563. That is a separate change.

CLDO5 is now pinned at 1.8 V in the board DTS. The vendor DTB gives a wide
range, but its SerDes driver sets 1.8 V. The only other vendor consumers are
the SD card's 1.8 V I/O supplies, which this board does not use: SD `vqmmc`
is the 3.3 V supply.

## Offline checks

Results:

- W=1 build of the new and changed objects: no warnings.
- `checkpatch --strict`: clean.
- `dt_binding_check` on the SerDes, USB2 PHY, DWC3 wrapper and RTC-reference
  bindings: clean.
- `dtbs_check` on the board DTB: no reports for the SerDes, USB, CLDO5 or
  reference nodes. The 55 existing reports are for other blocks.
- `scripts/check-a733-build.py` passes for both trees.
- `scripts/test-a733-readiness.py`: 82 tests pass. They include new ordering
  checks for both PHY drivers and the absence of the handoff.

## Trial images

The DTB is identical for both: SHA256
`c67686357a50f82fdfccfc758d2519bc61a6865e81e8ca1cd383c718361cb4cf`.

| | Image A (proposed) | Image B (fallback) |
|---|---|---|
| Release | `7.2.9-a733-usb3-20261219T000002-00068-g91b9fd7fedf5` | `7.2.9-a733-usb3b-20261219T000002-00069-ge0529da696b6` |
| Branch | `feature/a733-usb3-proper` | `trial/a733-usb3-proper-physoftrst` |
| Kernel tree | `kernels/a733-v7.2.9-usb3` | `kernels/a733-v7.2.9-usb3b` |
| Image SHA256 | `88e246a6dc5255984f057e2e5ba998708986231962add41303232380df4ee10b` | `202628752b27b407de2bd761d149312bc0fc2d7037e5e3902425d51f53eb480e` |
| `aic8800_core.ko` | `db82ad9d55bd7679ccfdbc5d3d614b7d6557cf6fee9cc22a6aae6b612f1fb274` | `6aedbfbe1b8ded838953c7b54583f2ef0824f74b0063023493523eb5a4307d4f` |
| `aic8800_sdio.ko` | `96d08a841c255f4efce3b9f0e7cd50d04697b49d3b81181de1522c09890f7238` | `97ef4d5d8ab05026c3601652a760b07053e7de5ec20ba4a74f43176d358971b0` |

Image B adds back only the vendor-style PHY soft reset in
`dwc3_core_soft_reset`, gated on `CONFIG_PHY_SUN60I_A733_SERDES`. It is
marked TRIAL and is not for merging.

Bundles, including stripped modules, are in
`artifacts/builds/usb3-serdes-{A,B}-<release>/`. The deploy script reads
from the kernel tree, so each image keeps its own built worktree. Rebuilding
either tree produces a different Image hash.

The rollback is the installed release
`7.2.9-a733-trial-20261213T184238-00062-g0dc6b3e03064`. Its modules are in
`artifacts/builds/modules-7.2.9-a733-trial-20261213T184238-00062-g0dc6b3e03064`.

## Test plan

Keep a UART capture running for the whole session
(`tools/a733-uart.py`, or `cat` from `/dev/ttyACM0` into
`artifacts/logs/uart/`). Start with no USB devices attached.

1. **Deploy A** as a one-shot trial:

   ```bash
   KERNEL_DIR=../../kernels/a733-v7.2.9-usb3 scripts/deploy-a733-ota.sh \
     --host 192.168.50.166 \
     --rollback-modules <current release>/kernel/drivers/net/wireless/aicsemi/aic8800 \
     --rollback-metadata <current release lib/modules/REL> --reboot
   ```

   Install the A module tree after the board comes back. Verify the root
   UUID `6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf` and the running release.
2. **Probe.** Check:
   - `dmesg` shows the SerDes and USB2 PHY probing with no errors;
   - there is no `USB3 PMA not ready` and no DWC3 soft-reset timeout;
   - both xHCI root hubs (480M and 5000M) are present in `lsusb -t`;
   - `/sys/kernel/debug/clk/serdes-usb3-hclk` and `serdes-usb3-aclk` are enabled.

   Read control register `0x06c00008` with `busybox devmem` or
   `tools/a733-uart.py`. Expect `0x00030010`, the value the vendor kernel
   leaves. If DWC3 fails its soft reset, go to step 7.
3. **SuperSpeed.** Plug the Kingston stick into the upper blue socket. Expect
   5000M, and a read with `dd` at the earlier speed.
4. **USB2 on DWC3.** Test a USB2 stick on the lower DWC3 socket, both
   hot-plugged and cold-plugged at boot. Expect 480M on the DWC3 USB2 root.
   This is the case the old handoff existed for.
5. **Legacy ports and Wi-Fi.** Check the EHCI/OHCI hub/storage test from the
   USB2 autoload record, then Wi-Fi association. Promote only if steps 2–5
   pass.
6. **Reboot and suspend.** Do a clean reboot with a device attached. Then run
   `rtcwake -m freeze -s 8` once with no USB3 device and once with one.
   s2idle is still suspect: see the `clk_ignore_unused` record. Keep
   `clk_ignore_unused` for this trial so the result depends only on USB.
7. **Fallback B.** Only if A's DWC3 soft reset times out, deploy B the same
   way with `KERNEL_DIR=../../kernels/a733-v7.2.9-usb3b` and repeat steps 2–6.
   If B works and A does not, the generic soft reset still needs the vendor
   path, and that needs a proper `dwc3` quirk rather than the trial branch.
8. **On failure,** let the trial boot set expire or reset: the retained
   release boots. Capture `dmesg`, `/proc/interrupts`, the control register
   and combo0 `0x06c01000`/`0x06c01900`.

After a pass:

- fast-forward `debug/a733-v7.2.9` to `feature/a733-usb3-proper`;
- run `export-a733-patch-series.py --replace` and `check-a733-patch-series.py`;
- record the results here;
- merge the repo branch `feature/a733-usb3-proper`;
- remove the stale `/etc/modprobe.d/a733-dwc3-trial.conf` from the board.
