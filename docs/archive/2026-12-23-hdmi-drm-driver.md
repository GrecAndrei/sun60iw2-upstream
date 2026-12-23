# HDMI output from the DRM driver (2026-12-23)

Follows the [first display engine image](2026-12-23-display-engine-first-image.md). The A733 is
now supported by the mainline `sun4i-drm` driver, extended on `feature/a733-v7.4`. At boot the
Orange Pi 4 Pro shows a 1080p60 text console on a Philips 4K TV without any lab module.

## Evidence

One-time boots, build `7.4.0-a733-v74-00118-gc0ee878c0ce5-dirty`. Its display code is that of
the commits `c0ee878c0ce5..61f21c712447`, apart from one Kconfig help text and one comment.

| Test | Result |
|---|---|
| Boot | TV detected, 1920x1080 at 60 Hz, PHY locked, `fb0` console of 240x67 |
| Text on the TV | Owner read back a word printed on `tty1` |
| s2idle for 41 s | Picture back, owner read a second word; 23 register reads equal before and after |
| Cable out for 14 s | Output disabled, then enabled 0.3 s after detection; owner read a third word |
| `pll-periph0-480M` | Stays at 480 MHz with the display engine at 600 MHz |
| USB controllers | All probe with the shared calibration registers; the internal hub enumerates |
| Device tree | `CHECK_DTBS` against the ten schemas concerned: no messages |

Logs in `artifacts/logs/`, SHA-256 prefixes: `a733-drm-trial3-20261223.log` `84160406c0a03c2d`,
`a733-drm-sleep-1-20261223.log` `6825b3d2836e84a8`, `a733-drm-hotplug-20261223.log`
`95218b8dfa2b3f26`.

## Installed

Build `7.4.0-a733-v74-00130-g627f8c7c369b`, clean tree, went through the guarded OTA trial and was
promoted. It is the board default; `00107` is the rollback.

| File | SHA-256 |
|---|---|
| Image | `cec99ed0f857446bab3df78fb1c6f9ba25f445c4d4bc8d59a59e6d07d2ae43e2` |
| Board DTB | `130320892a0b1f0df2ff6c8a376d3cc77fec5ff94f14cab40605c8203f29819d` |

On this build: HDMI console at boot, s2idle for 28 s with equal registers and no ES8389 error,
silent playback accepted, Wi-Fi connected, NPU driver loaded. The kernel configuration also gained
function, syscall and kprobe tracing. Its `.config` differs from the committed defconfig in the
local version, hung task detection and etnaviv.

Logs: `a733-hdmi-deploy-20261223.log` `b0b3009afc636c18`,
`a733-drm-sleep-final-20261223.log` `fcaed1668379aba2`.

## Findings

- **The PHY does not lock without SVSRET** (`PHY_CONF0` bit 5). Trial 2 failed with "PHY did not
  lock"; setting the bit by hand locked it at once. It can be cleared later without losing lock.
- **The display engine clock can retune a shared PLL.** PLL_DE idles at 2088 MHz, which does not
  divide to 600 MHz. The clock core then changed the 480 MHz output of PLL_PERIPH0. The device
  tree now sets PLL_DE to 1800 MHz and selects it. DI, EINK, VE_ENC0 and VE_DEC0 have parents
  with the same risk and are unchanged.
- **HDMI registers hang the bus while the TCON TOP gate is closed.** s2idle powers the display
  domains off, so the gate is restored before device interrupts are enabled.
- Only the HDMI gate (`0x5510020` bit 28) is needed for register access.
- Mainline's mixer regmap ends below the last DE33 channel, so the third UI plane cannot work on
  the H616 either. Fixed in its own commit, not tested on an H616.
- **ES8389 resume fails with -6 on every s2idle.** An I2C trace shows the register cache writing
  0x26 to 0x29 in one message, which the codec does not acknowledge. Fixed by `627f8c7c369b`.
  Trace: `a733-codec-resume-trace-20261223.log` `82d22fe3650b45fd`.

## Not covered

Modes above 165 MHz (so no 4K), modes other than 1080p60 on the TV, HDMI audio, CEC, HDCP, the
second display, planes other than the console, a device in the USB3 port after the calibration
change, and use with the GPU.
