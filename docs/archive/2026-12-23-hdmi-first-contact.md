# HDMI: controller, hotplug and EDID (2026-12-23)

Follows the [display survey](2026-12-22-display-hdmi-survey.md). A lab module read the HDMI
transmitter and the EDID of a connected Philips 4K TV. **No video signal was generated, and
no driver exists yet.**

Kernel `7.4.0-a733-v74-00107-gb9622468e3ce`, booted once from the U-Boot prompt with the
installed DTB plus one lab node. The normal boot files were not changed.

## Results

| Item | Value |
|---|---|
| Design and revision ID | `21 2a` |
| Product ID | `a0 c1` |
| Config 0-3 | `9f 62 fe 00`; PHY type `0xfe` is "vendor PHY" in mainline `dw-hdmi` |
| PHY status `0x3004` | `f2`: hotplug set, receiver sense on all four lanes |
| EDID | two blocks, name "Philips FTV", first timing 1920x1080 at 60 Hz |
| Supplies, from PMIC registers | DCDC2 on at 0.8 V, CLDO2 on at 1.8 V, both already set at boot |

The controller registers are bytes at stride 1, and its own I2C master reads the DDC bus.
The supply choice DCDC2 and CLDO2 comes from the shipped vendor kernel DTB.

## Access needs the TCON top

The first attempt, without the TCON steps, froze on its first read (the PHY wrapper at
`0x5520000 + 0xe0000`) and the watchdog reset the board. The second attempt worked with:

1. Power domain `PD_VO1`.
2. Resets: video-out 1, DPSS top 1, HDMI main, sub and HDCP, TCON-TV0.
3. Clocks: `AHB_VID_COUT1`, `BUS_DPSS_TOP1`, `BUS_HDMI_TV`, `HDMI_TV`, `HDMI_SFR`,
   `HDMI_CEC`, `HDCP_ESM`, `BUS_TCON_TV0`.
4. TCON top 1 (`0x5510000`): bits 20 and 28 of `+0x20` (vendor names `tv0_clk_gate`,
   `tv0_hdmi_gate`). Both were 0.

The second attempt added the TCON-TV0 clock and reset together with step 4 and read the
controller before the wrapper, so which change was needed is not known. A driver must
enable the TCON top before it touches HDMI.

## Next

PHY and TCON-TV0 set-up for a solid colour at 1080p60, then the display engine.

Lab files: `artifacts/hdmi-lab/`. Logs: `artifacts/logs/a733-hdmi-probe2-20261223.log`,
`artifacts/logs/uart/a733-uart-hdmi-probe*-20261223.*`.
