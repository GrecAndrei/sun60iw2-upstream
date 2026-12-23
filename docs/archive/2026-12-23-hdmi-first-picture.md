# HDMI: first picture (2026-12-23)

Follows [HDMI first contact](2026-12-23-hdmi-first-contact.md). Two lab modules sent a 1080p60
test picture to a Philips 4K TV. The owner watched the TV and confirmed all four steps: solid
blue, red and green, then the test pattern. **This is register-level lab code, not a driver,
and it does not use the display engine.**

Kernel `7.4.0-a733-v74-00107-gb9622468e3ce`, booted once from the U-Boot prompt. SHA-256
prefixes: Image `7d293e8c9f9cc457`, trial DTB `4913420f6ff833f1`, `hdmiprobe.ko` `c139e9ace92e9c38`,
`hdmicolor.ko` `0979340e424e8150`.

## What each step shows

| Picture | Source | Path covered |
|---|---|---|
| Blue, red, green | HDMI controller forced video (`0x1200`) | PLL, TCON-TV0 timing, controller, PHY, TV |
| Test pattern | TCON-TV0 pattern 1 (`+0x40`) | The same, plus pixel data from TCON to HDMI |

Measured from the TCON line counter: 17 frames in 283177 us, 60.03 Hz, highest line 1125.

## Settings

| Block | Setting |
|---|---|
| Resistor select | `0x3000160` bit 12 set, `0x3000164` bits 31:24 cleared (shipped DTB asks for the on-board resistor) |
| Wrapper PLL (`0x5520000 + 0xe0000`) | `+0x20 = 0xe80d4f00`, `+0x28 = 0x35000`, `+0x2c = 0`, `+0x30 = 0x30000000`, `+0x24` bit 7 set and bit 8 clear; lock is `+0x40` bit 0 |
| PHY, internal I2C address `0x69` | `06=0001 10=2080 11=020a 19=0007 0e=8160 09=8188` |
| TCON top 1 (`0x5510000`) | `+0x20` bits 20 and 28 set, `+0x00` bit 3 clear: TCON clocked from the PHY PLL |
| Controller | DVI mode, RGB 8 bit, no InfoFrames, no HDCP, no audio |

Notes for a driver:

- The PLL output is 26 MHz x (N + 1) / (P + 1). The lab value gives 148.571 MHz, 0.05% above
  148.5 MHz, and the measured frame rate agrees. The vendor table value `0xe80f5a00` would
  give 147.875 MHz by the same formula, unless its pattern register adds a fraction. It was
  not tried.
- PHY register `0x0e` read back `0160` after writing `8160`. The others read back as written.
- PHY register `0x11` replaces `0x15` of the older vendor PHY table, so mainline's
  `hdmi_phy_configure_dwc_hdmi_3d_tx()` does not fit unchanged.
- The resistor register is shared with the USB 2 PHY driver, which uses other bits. A driver
  needs a shared syscon or similar, not a second mapping.

## Not covered

Other modes including 4K, HDMI mode with InfoFrames, audio, hotplug handling, other displays,
power-down and re-enable, and the display engine.

Lab files: `artifacts/hdmi-lab/`. Log: `artifacts/logs/a733-hdmi-color1-20261223.log`.
