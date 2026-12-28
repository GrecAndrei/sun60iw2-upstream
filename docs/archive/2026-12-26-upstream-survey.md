# What else to send upstream, 2026-12-26

Sources: patch titles in Patchwork (linux-arm-kernel, linux-clk, netdev, dri-devel, crypto,
pm, pwm, media, U-Boot), a few mainline `master` files read from GitHub, one web search and
our own records. Patch contents were not reviewed. Patches sent only to linux-kernel (MFD
and regulator, for example) would not show, and `lore.kernel.org` was not read.

## Others are posting much of the A733 now

Since November, mostly by D'Silva, with Tien, Brunet, Pedrosa, Adriano and Przywara: Orange
Pi 4 Pro board support, USB 2 and 3, PCIe, SPI and SPI NOR, GMAC, HDMI and display, PCK-600
and MSI-lite power domains, the crypto engine's random generator, watchdog, SID, IR, I2S,
DMIC and LED bindings, eMMC, DMA, pin voltage handling. For U-Boot, D'Silva posted A733
support including clean-room LPDDR5 training firmware (12 December), which overlaps our open
boot code and may supply what our RAM work lacks. sunxi-tools has open pull requests for
A733 USB recovery. Do not send competing versions; test theirs and report.

## Ready

- Four ES8389 codec fixes: [`patches/wip/es8389-upstream/`](../../patches/wip/es8389-upstream/README.md).

## Small fixes, each with something to settle first

| Fix | State | Before sending |
|---|---|---|
| `sun6i-rtc`: the A733 `osc24M-32k-div` has `.enable = BIT(1)`, which our record calls the crystal's enable (`d7b104bdb784`) | still in mainline, added by `0a136efc0fc2`; no posted fix found | prove it on the board: both hung trials also had the `ahb-cpus` fault |
| `motorcomm`: resume fails with -95 for an unattached YT8531 (`435f59548cc3`) | mainline has no case for it; no posted fix found | reproduce on a current kernel; the failing address may be the same PHY answering twice |
| `hwspinlock: sun6i` clock and reset names (`feeaaac27661`) | **already posted** by Tien on 27 September, not merged | reply with `Tested-by` |
| TF-A: timers non-secure, PPU policies, stacks | A733 support is only on Jernej Skrabec's branch, not in TF-A `master` (fetched 26 November) | send to that branch |
| `clocksource: sun4i` handler guard (`7169fded43c7`) | no recorded reason | do not send |

## Not posted by anyone we found

Outdated in parts: the AXP8191 is upstream as AXP318W, and others work on the CPU clocks. See the
[audit of 2026-12-28](2026-12-28-upstream-audit.md).

In rough order of value. Each needs rebasing onto current mainline and a new board test.

1. AXP8191 power chip: Linux MFD and regulator, and the U-Boot driver. Real control of the
   board's supplies depends on it. No patch was found anywhere upstream.
2. Thermal sensors, then CPU frequency scaling (OPP tables, speed bin) and CPU capacities.
3. PWM (mainline has no driver for this generation), video decoder (cedrus).
4. GPU and NPU enablement, including the etnaviv change for two reset lines.
5. Crypto ciphers and hashes: would have to be redone on top of mainline's driver.

## Checked again on 2026-12-28

By patch title in Patchwork, mainline `master` (7.4) and `tty-next`. Contents were read only
where noted.

- **Do not send the 8250_dw fix** (`8ca0ce8c1c9a`, console stuck after a settings change).
  `tty-next` already keeps the BUSY-safe callback for fractional divisors (code read). Mainline
  7.4 does not have it yet.
- **PWM is no longer free:** James Hilliard has a sun8i/H616 driver at v12, and Aleksandr
  Shubin a D1 driver at v13. Offer A733 support on top of one of them, not a third driver.
- **AXP8191:** still nothing found, by tracker or web search. Andre Przywara's AXP318W series
  (v6) touches the same files, so compare with it first. Ours has no interrupts yet.
- **Thermal, CPU frequency, NPU for the A733:** still nothing found. Thermal should go on top
  of Mikhail Kalashnikov's A523 series (v7), which changes the calibration code.
- **PowerVR 10 ms idle delay** (`12f88514dcc5`): mainline still has 0, no title matches. Needs
  a power measurement and an opinion from the Imagination maintainers.
- **Testing:** D'Silva's USB 2.0 series (v4, 20 December) includes the Orange Pi 4 Pro.

## Correction, 2026-12-28

The AXP8191 is the AXP318W under the vendor's name. All register addresses in
our driver match the AXP318W support that is in linux-next (next-20261218), so
there is nothing to send. It is not in 7.4.

Our voltage tables for DCDC6 to DCDC9 came from the vendor's Linux driver (5.15 and 6.6 have the
same) and are wrong. The ones in linux-next are right:

- The vendor's own U-Boot has other limits than its Linux driver: DCDC7 goes to 1.84 V, and DCDC8
  and DCDC9 use 20 mV steps up to 1.84 V, then 100 mV steps to 3.4 V. That is what linux-next has.
  The binary in the shipped image has the same table: offsets 0x10bf548 to 0x10bf788 of the first
  32 MiB, SHA-256 `1f5811bf7627cca6e14d3ef05e8ad3a2045930d70fa5414b37aee000bf92c60b`.
- The board's schematic (V1.3.2) labels DCDC8 "0.8/1.2/1.8V". The register reads `0xe4`. That is
  1.8 V with the U-Boot and linux-next tables, and 3.1 V with the vendor's Linux table.

No voltage was measured with a meter. We never set these supplies, so nothing was harmed.

DCDC1 is different: the vendor's U-Boot and Linux both allow 3.8 V, linux-next 3.4 V. Nothing shows
which is the chip's real limit. We take 3.4 V because it is the safer one and the board uses 3.3 V.

All 37 supplies now have the same registers and voltages as in linux-next (kernel branch
`wip/a733-axp-tables`). The driver itself can be replaced when we move to a kernel that has it.

Booted on the board on 2026-12-28 as `7.4.0-a733-v74-00191-g507c8c8edb38` (Image SHA-256
`6410db51d12c2d167aaf503b71c0fd20f826f0bbe0756c5813cadae902c06f6a`, DTB
`5a6b2cce7c045576ebb9b07db3ec44db3f1032ed3823f143507333a23f70927f`). Of the 86 registers of the power
chip that debugfs shows, only 0x16 (DCDC5, a CPU supply that follows the CPU's speed) differed from
the kernel before. DCDC8 is now reported as 1.8 V.
