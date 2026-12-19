# A733 boot without `clk_ignore_unused` and the remaining-workaround inventory — 2026-12-19

## Scope

The owner asked for the remaining board workarounds to be replaced with proper
support. This record covers:

- the first trial without the `clk_ignore_unused` boot argument;
- an offline comparison with the vendor kernel's clock flags;
- an ordered inventory of what is left.

The first trial changed no kernel, DTB, module or boot script. The later
retest removed `clk_ignore_unused` from the boot script.

## One-shot boot without `clk_ignore_unused`

Method:

- The board was rebooted and U-Boot autoboot was interrupted over UART.
- The unchanged Image (SHA256 `ec80c098ae00c54e081467444ef0edc71a264b0220ce12adf453e8e331d128bc`)
  and DTB (SHA256 `d7b13676ace47ef0f1ced56a38383b46b311dc2fccccf695a7f650287743ad23`)
  were loaded by hand.
- They were booted with the normal bootargs minus `clk_ignore_unused`.
  `/boot/boot.cmd` was not modified, so the next reset boots normally.
- The root UUID `6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf` was verified.

The kernel logged `clk: Disabling unused clocks` at 0.96 s.

Before that boot, the running system had 56 clocks that were hardware-enabled
with an enable count of zero. These are the clocks the boot would gate:

`ahb-cpus ahb-iommu0-sys ahb-msi-lite0 ahb_iommu1-sys apb-iommu0-sys
apb_iommu1-sys bus-dpss-top1 bus-hdmi-tv bus-its-pcie0-aclk bus-msi-lite0
bus-msi-lite1 bus-r-riscv bus-r-riscv-cfg bus-r-rtc bus-r-timer bus-tcon-tv0
bus-timer ext-32k hdmi-sfr mbus-iommu0 mbus-iommu0-sys mbus-iommu1
mbus-iommu1-sys mbus-msi-lite0 mbus-msi-lite2 pll-audio1-div2 pll-audio1-div5
pll-de-12x pll-de-3x pll-de-4x pll-periph0-160M pll-periph0-480M
pll-periph0-800M pll-periph1-150M pll-periph1-160M pll-periph1-200M
pll-periph1-300M pll-periph1-400M pll-periph1-480M pll-periph1-800M
pll-video0-12x pll-video0-3x pll-video0-4x pll-video1-12x pll-video1-3x
pll-video1-4x pll-video2-12x pll-video2-3x pll-video2-4x r-riscv r-timer0
r-timer1 rc-16m timer0 ufs-cfg xin32k`

With those clocks gated, the following worked:

| Area | Result |
| --- | --- |
| USB3 | Kingston stick at 5000 Mbit/s; same first-64 MiB digest as the earlier retest |
| USB2 | host1 hub enumerated |
| Wi-Fi | SSH over `wlan0` |
| Bluetooth | `btmgmt` LE scan found nearby devices (bluetoothd is not installed on this image) |
| Audio | ES8389 playback and capture |
| Remoteproc | E902 start (`/dev/ttyRPMSG0`) and stop |
| DVFS | 408 MHz–1.8 GHz table; `performance` reached 1.8 GHz |
| Other | RTC, SPI NOR read, thermal zones, 38 `sun60i` crypto algorithms, `/dev/hwrng` |

There were no failed units. Compared with the previous normal boot, the only
kernel warning differences were the expected `clk: Not disabling unused clocks`
and `watchdog did not stop!` lines. `end0` had no link in either boot because
no cable was attached.

> **Superseded finding (2026-12-19, later):** this failure is explained by the
> test, not by clock gating. The HYM8563 has minute alarm resolution and the
> RTC core rounds alarms down, so an 8-second alarm usually lands in the past
> and nothing wakes the board. See the
> [USB3 SerDes rewrite record](2026-12-19-usb3-serdes-rewrite.md#hardware-results-image-a).
> The trial without `clk_ignore_unused` must be repeated with a minute-aligned
> alarm.

**Failure.** `rtcwake -m freeze -s 8` did not return over SSH, and the board
stayed unreachable until it was power-cut.

- No full UART capture was running during the suspend. That was an omission.
- A later read of the console caught only two lines:
  `remoteproc0: remote processor 7032000.remoteproc is now up` (the E902 had
  been stopped before the suspend), then
  `sun60i-ce 4603000.crypto: timeout: ISR=0x1 TSR=0x0 ERR=0x0`.
- The kernel was therefore still running. `ISR=0x1` means the CE completed the
  task but its completion interrupt was not seen.

Logs:

| File | Content | SHA256 |
| --- | --- | --- |
| `artifacts/logs/uart/a733-uart-20261218T231450Z-no-clk-ignore-unused.log` | U-Boot session and boot | `ed47ee1192a805a37f85765f07fa099af2e4d87a5eb00315e2714623b8fe6a1c` |
| `artifacts/logs/uart/a733-uart-20261218T232117Z-s2idle-noclk.log` | the two lines above | `94f7225946c8c0483b0c9b0a8054cc0408f6bf500dc86aa656e9a8ebc51d2ec1` |

### Why this does not yet blame the gated clocks

The 2026-12-06 s2idle validation predates several drivers in this release:

- ES8389 (2026-12-12);
- the `sun60i-ce` crypto driver, UART6, TWI5/8/9, R-PWM and hwspinlock (2026-12-13).

`sun60i-ce` holds all four of its clocks (`bus`, `mod`, `ram`, `sys`) for as
long as it is bound, so boot-time gating never touches them. It has no system
sleep callbacks.

The USB3 lab PHY and SerDes drivers state that suspend is unsupported, and a
USB3 stick was attached and in use during this trial.

So s2idle on this release has never been tested, even with
`clk_ignore_unused`.

## Vendor clock flags, offline

`tools/a733-re/vendor-ccu-flags.py`
(SHA256 `98b7c5d0cb5c187e6b2038aae3544ea1f94b3b5747fda15d3300dfe0ddc10e47`)
decodes `clk_init_data.flags` for every clock in the shipped 5.15 kernel's
`sun60iw2_ccu_desc`, `sun60iw2_r_ccu_desc` and `sun60iw2_rtc_ccu_desc`. It
resolves pointers through the Image's `R_AARCH64_RELATIVE` relocations.

- Inputs: `vmlinux-5.15.147-sun60iw2` (SHA256 `fa1f28e4e6b53dc5976e626d3d104f5ac94255bd2df3e5e676ebba50eab81f9a`)
  and `System.map-5.15.147-sun60iw2` (SHA256 `3f8fd6bd84f8fbc69699b7370614c00eb1d86274363cbb873993e1d2691b0cd3`).
- Output: `artifacts/re/vendor-1.0.6-extract/vendor-ccu-flags.json`
  (SHA256 `b6964454e7f4ef208e911f7617538f63a7eeed5fcf6ed8a60ad1c362857f5842`).

| Descriptor | Clocks | `CLK_IS_CRITICAL` | `CLK_IGNORE_UNUSED` |
| --- | --- | --- | --- |
| main | 323 | 20 | 72 |
| R | 36 | 0 | 36 (all) |
| RTC | 13 | 0 | 0 |

The vendor's critical set covers the store, GPU0, NPU, DE, video-in/out and VE
AHB/MBUS gates, `desys-mbus-gate`, and the VE/ISP/CSI module clocks. None of
those are on the gated list above.

The vendor `IGNORE_UNUSED` set is broad. It includes every clock that
corresponds to the gated MSI-lite, IOMMU, `cpus-hclk-gate`, R-domain, RISC-V
and display gates, and also `uart0`, `pwm0`/`pwm1`, DSI, TCON and all CE
clocks. It is a blanket policy and does not show which clocks a running system
needs.

**Decision.** No `CLK_IS_CRITICAL` or `CLK_IGNORE_UNUSED` flag is added on this
evidence. The upstream A733 CCU series already marks `ahb-store`, `mbus-store`,
`pll-ddr` and `bus-dram0` critical.

## Retest and removal — 2026-12-19, later

> **Corrected later that day.** On this release the main and R CCUs probed
> only after `clk_disable_unused`, so no CCU clock was gated in this retest.
> See the [RTC clock controller record](2026-12-19-rtc-ccu-and-unused-clocks.md#correction-to-the-clk_ignore_unused-retest),
> which has the first boot where CCU clocks really went through the pass.

The s2idle "failure" above was the RTC test, not clock gating (see the
superseded note). The trial was repeated on the USB3 SerDes rewrite release
`7.2.9-a733-usb3-20261219T000002-00068-g91b9fd7fedf5`: Image SHA256
`88e246a6dc5255984f057e2e5ba998708986231962add41303232380df4ee10b`, DTB SHA256
`c67686357a50f82fdfccfc758d2519bc61a6865e81e8ca1cd383c718361cb4cf`. The root
UUID was verified.

1. **One-shot boot.** U-Boot was interrupted over UART. The same Image and DTB
   were booted by hand with the normal bootargs minus `clk_ignore_unused`.
   The kernel logged `clk: Disabling unused clocks` at 1.08 s. There were no
   failed units and no new errors. The Kingston enumerated at 5000M with
   control register `0x00030010`, and Wi-Fi associated.
2. **s2idle.** With the Kingston attached, a minute-aligned RTC alarm
   (`rtcwake -m freeze -t`) woke the board at the alarm. The suspend ran from
   163.0 s to 278.6 s; `suspend_stats` showed 1 success, 0 failures. After
   resume the stick was still at 5000M, with the same first-64 MiB SHA256
   (`8ea8b4d3…`) and 217 MB/s. The control register was restored and Wi-Fi
   stayed associated.
3. **After resume:**
   - ES8389 capture (1 s, 48 kHz stereo);
   - E902 start (`/dev/ttyRPMSG0`) and stop;
   - DVFS table 408 MHz–1.8 GHz and thermal zones;
   - Bluetooth `hci0`, CE `/dev/hwrng`, SPI NOR read and the HYM8563 RTC.
4. **Removal.**
   - `/boot/boot.cmd` was backed up as `boot.cmd.bak-clk-ignore-20261219-171715`
     (SHA256 `6caee3a1…`, with matching `boot.scr` `35041bd6…`).
   - `clk_ignore_unused` was removed from `boot.cmd`, and `boot.scr` was rebuilt
     with host `mkimage`: `boot.cmd` `a935b269…`, `boot.scr` `728286dd…`. The
     old script payload was first checked to be byte-identical to a rebuild of
     the old `boot.cmd`.
   - After a normal reboot, `/proc/cmdline` has no `clk_ignore_unused`, the
     kernel disables unused clocks, there are no failed units, and USB3, the
     hub and Wi-Fi work.
   - The installer template in `scripts/install-aic8800-modules.sh` was
     changed to match. It also gained `no_console_suspend`, which the board
     script already had.

The OTA rollback set in `/boot/a733-ota/rollback/` still carries the older
`boot.cmd` with the argument, so a rollback to the previous release boots as
it did before.

Evidence: `artifacts/logs/uart/a733-uart-noclk-usb3A-20261219T151105Z.log`
(SHA256 `84043efa1bec7cee27c837c48df29086c7d2159a99fbbfa3c91b28fd990382eb`).
It covers the U-Boot session, the one-shot boot, s2idle and the normal reboot.

## Remaining workaround inventory

| Item | Where | Proper replacement | Board needed |
| --- | --- | --- | --- |
| ~~`/etc/modprobe.d/a733-dwc3-trial.conf`~~ | board only | **done 2026-12-19:** deleted | — |
| ~~`clk_ignore_unused`~~ | `/boot/boot.cmd`, `scripts/install-aic8800-modules.sh` | **done 2026-12-19:** removed; see the retest above | — |
| ~~`init=/sbin/a733-boot` brings Wi-Fi up before systemd~~ | `scripts/a733-boot.sh`, `install-aic8800-modules.sh` | **done 2026-12-19:** plain systemd plus `10-aic8800-wlan.link`, see the [RTC clock controller record](2026-12-19-rtc-ccu-and-unused-clocks.md#plain-systemd-instead-of-a733-boot) | — |
| `a733-sdio-clock.sh` devmem SMHC1 override | `scripts/` | already a no-op on the current kernel ("kernel-managed SDIO clock 50000000 Hz"); kept only for the 7.1.3 fallback | no |
| wlan0 MAC derived from SID in shell | `aic8800-wifi-bringup.sh` | nvmem/DT MAC in the separate AIC8800 draft driver | yes |
| USB3 laboratory drivers and the UTMI handoff | kernel | **done 2026-12-19:** SerDes PHY/clock/reset driver and USB2 PHY rework, see the [rewrite record](2026-12-19-usb3-serdes-rewrite.md) | — |
| ~~`a733-serdes-ref-lab` (SerDes `ref` clock)~~ | kernel, board DTS | **done 2026-12-19:** RTC CCU `CLK_HOSC_SERDES0`, HYM8563 kept as `rtc0` by alias, see the [RTC clock controller record](2026-12-19-rtc-ccu-and-unused-clocks.md#rtc-clock-controller) | — |

The remaining rows need no board session (SDIO clock script) or belong to the
separate AIC8800 driver work (MAC from nvmem/DT).
