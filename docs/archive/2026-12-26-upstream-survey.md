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

In rough order of value. Each needs rebasing onto current mainline and a new board test.

1. AXP8191 power chip: Linux MFD and regulator, and the U-Boot driver. Real control of the
   board's supplies depends on it. No patch was found anywhere upstream.
2. Thermal sensors, then CPU frequency scaling (OPP tables, speed bin) and CPU capacities.
3. PWM (mainline has no driver for this generation), video decoder (cedrus).
4. GPU and NPU enablement, including the etnaviv change for two reset lines.
5. Crypto ciphers and hashes: would have to be redone on top of mainline's driver.
