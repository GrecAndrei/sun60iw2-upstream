# Display engine: first image from memory (2026-12-23)

Follows the [first HDMI picture](2026-12-23-hdmi-first-picture.md). A lab module made the A733
display engine read a 1920x1080 XRGB8888 image from memory and send it to a Philips 4K TV. The
owner compared the TV with the source image and reported no fault: corner colours, border,
text and grey ramp. **This is lab code; the DRM driver is not written yet.**

Kernel `7.4.0-a733-v74-00107-gb9622468e3ce`, one-time boot. SHA-256 prefixes: trial DTB
`b3d184d5fe56a170`, `detest.ko` `4b9003937e78e030`. That module selected route 3; the route was then changed to 4
by a register write, which is what made the image appear. The saved source has 4.

## Findings

- The version register `0x5008014` reads `03520100`, so the engine is v352.
- The layout is the one mainline uses for the H616 (DE33): channels at `0x100000 + n * 0x20000`,
  display at `0x280000`, global control at `0x8100`. UI channels 0-2 are physical channels
  6, 7 and 8, as in mainline's H616 map.
- **TCON-TV0 is output route 4** in `0x5008010`. With 0 to 3 the engine did not run. With 4 its
  line counter (`0x5008104` bits 31:16) advanced.
- Plain register writes work. The vendor's register command queue is not needed.
- The buffer was at `0xf0400000` with the IOMMU left untouched, so no IOMMU driver is needed.

## Top block (`0x5008000`)

| Offset | Value | Purpose |
|---|---|---|
| `0x00`, `0x04` | `0x10001` | Display 0 reset release and clock |
| `0x08` | `0x11` | Memory bus reset release and clock |
| `0x10` | `0xfff4` | Display 0 to TCON-TV0, others off |
| `0x28`, `0x2c` | 0 | Video and UI channels to display 0 |
| `0x30` | `0xa980` | Blender ports 0-3 to video 0, UI 0, UI 1, UI 2 |
| `0x50` | `0x2000` | Buffer depth, from the vendor code |
| `0x80` | bits 31:16 = 2048 | Memory urgency, from the vendor code |

Mainline's H616 clock driver writes `0xa980` to its offset `0x28` as an unknown value. On the
v350 layout the vendor code names that offset the port-to-channel map, so it is the same table.

Needs power domain `PD_DE_SYS`, resets `BUS_DE_SYS` and `BUS_DE0`, and clocks `AHB_DE`,
`MBUS_DESYS`, `BUS_DE0` and `DE0` at 600 MHz.

## Not covered

Scaling, YUV, several layers, alpha blending, the second display, buffers above 4 GB, vblank
interrupts and power-down. TCON debug bit 30, named "fifo underflow" in the vendor header, was
set even with the internal pattern and did not clear, so it is not usable as an error check.

Lab files: `artifacts/hdmi-lab/`. Log: `artifacts/logs/a733-hdmi-de1-20261223.log`.
