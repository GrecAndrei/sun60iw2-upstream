# A733 display and HDMI survey (2026-12-22)

Offline survey for a mainline HDMI output. **No display code exists and nothing
here has been tested on hardware**, except the vendor U-Boot message below.

Primary source: the shipped vendor 1.1.0 DTB
(`sun60i-a733-orangepi-4-pro.dtb`, sha256
`801f03b7ca26506ef64d99e7802f1caf7ff34a8b89b6258ad8596f35da197c59`).
Items marked (src) come only from the vendor 6.6 source at `2ac08e8c7` and still
need checking against the image or registers.

## HDMI path

| Block | Address | IRQ (SPI) | Clocks | Power domain |
|---|---|---|---|---|
| Display engine v352 | `0x5000000`, 4 MiB | 50, 34 | vendor names `clk_de`, `clk_bus_de`, `ahb_vid_out`, `mbus_vo_sys`; DE at 600 MHz | `PD_DE_SYS` |
| TCON top 1 | `0x5510000` | - | `BUS_DPSS_TOP1` and the video-out AHB gate | `PD_VO1` |
| TCON-TV0 | `0x5730000` | 57 | `BUS_TCON_TV0` | via TCON top 1 |
| HDMI TX | `0x5520000`, 1 MiB | 61 | `HDMI_CEC`, `HDMI_TV`, `BUS_HDMI_TV`, `HDMI_SFR`, DCXO | `PD_VO1` |

The vendor names the last HDMI clocks `clk_hdmi`, `clk_hdmi_24M` and `clk_hdcp`.
The board supplies are DCDC2 and CLDO2 in the vendor kernel DTB. The packaged
vendor U-Boot DT names DLDO2 instead of CLDO2, so the second supply must be
checked.

## Reuse

- **HDMI TX:** DesignWare HDMI 2.0 with byte-wide registers (src) and a Synopsys
  PHY. Mainline `dw-hdmi` with a small glue driver is the likely fit. The PHY
  drive table is in the shipped DTB (`snps_phy`); the MPLL table is only in the
  source. A separate wrapper holds a PHY PLL and pad select (src).
- **TCON-TV:** close to the mainline `sun4i-tcon` TV channel. On this SoC
  `basic1` holds the doubled vertical total instead of the scaling size (src).
- **Display engine:** new code. v352 is not a variant `sun8i-mixer` supports.
- **HDMI resistor calibration:** bit 12 of `0x3000160` and bits 31:24 of
  `0x3000164` (src).

## Display engine v352 offsets (src)

- Top at `0x8000`: reset `+0x00`, clock `+0x04`, MBus `+0x08`, DE-to-TCON mux
  `+0x10`, video/UI channel-to-core mux `+0x28`/`+0x2c`, port-to-channel mux
  `+0x30`, line buffer depth `+0x50`, per-display control `+0x100`, size `+0x108`.
- Channels at `0x100000 + n * 0x20000`: video 0-2 are n = 0-2, UI 0-3 are
  n = 6-9. The overlay is at `+0x1000`.
- Displays at `0x280000 + n * 0x20000`: blender `+0x1000`, formatter `+0x5000`.
- TCON-TV0 is input 3 of the DE-to-TCON mux.

## Plan

1. Capture a register dump from the vendor U-Boot with a monitor attached. Its
   log prints `hdmi0@5520000 disconnected` today, so its driver probes the block.
   Do this before mainline U-Boot replaces it.
2. HDMI glue: controller ID, hotplug and EDID.
3. TCON-TV solid colour (source select 2, src) through HDMI, without the display
   engine.
4. Display engine with one UI plane on display 0, then the framebuffer console.
5. DT bindings and board DT. Audio, CEC, HDCP, scaling and eDP/DSI are later work.
