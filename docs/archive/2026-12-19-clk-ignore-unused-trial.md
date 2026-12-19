# A733 boot without `clk_ignore_unused` and the remaining-workaround inventory — 2026-12-19

## Scope

The owner asked for the remaining board workarounds to be replaced with proper
support. This record covers:

- the first trial without the `clk_ignore_unused` boot argument;
- an offline comparison with the vendor kernel's clock flags;
- an ordered inventory of what is left.

No kernel, DTB, module or boot script was changed.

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

## Next board session, in order

1. Run `rtcwake -m freeze -s 8` on a normal boot (with `clk_ignore_unused`),
   with nothing in the USB3 socket and a full UART capture. This shows whether
   s2idle has regressed since 2026-12-06 independently of clock gating.
2. If step 1 fails, unbind or unload one suspect at a time and repeat:
   `sun60i-ce` (and hwrng use), the E902 remoteproc/msgbox, ES8389, then the
   other 2026-12-13 additions.
3. If step 1 passes, repeat it under the U-Boot one-shot without
   `clk_ignore_unused`. If that fails, find the clock by bisecting with
   `clk_ignore_unused`-free boots that keep subsets of the list enabled through
   DT consumers, starting with the MSI-lite/IOMMU gates. Fix the result in the
   CCU generator data or the DT, never in bootargs.
4. Repeat with the USB3 stick attached. The lab drivers do not support suspend.

## Remaining workaround inventory

| Item | Where | Proper replacement | Board needed |
| --- | --- | --- | --- |
| `/etc/modprobe.d/a733-dwc3-trial.conf` blacklists built-in dwc3/xhci/pck600 | board only, untracked | delete | yes |
| `clk_ignore_unused` | `/boot/boot.cmd`, `scripts/install-aic8800-modules.sh` | the clock ownership fixes above | yes |
| `init=/sbin/a733-boot` brings Wi-Fi up before systemd | `scripts/a733-boot.sh`, `install-aic8800-modules.sh` | plain systemd init; `aic8800-wifi.service` already runs the same bring-up | yes |
| `a733-sdio-clock.sh` devmem SMHC1 override | `scripts/` | already a no-op on the current kernel ("kernel-managed SDIO clock 50000000 Hz"); kept only for the 7.1.3 fallback | no |
| wlan0 MAC derived from SID in shell | `aic8800-wifi-bringup.sh` | nvmem/DT MAC in the separate AIC8800 draft driver | yes |
| USB3: `a733-serdes-usb-bus-lab`, `a733-serdes-ref-lab`, `a733-combo0-control-lab`, `a733-combo0-usb3-phy-lab`, `a733-dwc3-usb2-phy`, plus the UTMI handoff | kernel, 1,124+ lines | a SerDes CCU from generator data, a combo PHY driver with USB3 mode and DT bindings, a shared USB2 calibration provider, suspend support | yes, several trials |

Payoff and cost:

- The first three rows are cheap: about one board session.
- The USB3 row is multi-session. It matters for upstream submission and
  suspend with USB3, not for current function.
