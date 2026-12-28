# H.264 encoder, VP9 decoding and the screen over Wi-Fi

Kernel branch `wip/a733-video`, tip `9d93b153ccce`. All numbers are from the
Orange Pi 4 Pro on 2026-12-28.

## Encoder

`cedrus-enc`, a module of its own next to the decoder. It is the encoder half
of Bootlin's cedrus rework by Paul Kocialkowski with Klebiano's H616 changes,
plus the A733 parts. It runs at 624 MHz, the vendor's limit at 0.8 V. No
voltage was changed.

| Test | Result |
| --- | --- |
| 1920x1080 | 151 fps, PSNR 44 to 46 dB |
| 3840x2160 | 35 fps |
| Bitrate control in FFmpeg | 3, 8 and 20 Mbit/s hit within 0.1 %; asked for 1, got 2.67 |
| Guard areas around all work buffers, 640x368 to 3840x2160 | nothing written outside |
| `v4l2-compliance -s` | 55 of 55 |

QP stops at 47: 49 to 51 give wrong chroma, 48 was not tried.

The input stage takes 32-bit RGB. The format values are not documented and
come from encoding a picture of four coloured fields with each of the 32
values of `VE_ISP_CTRL` bits 31:27: 16 is B,G,R,X in memory, 18 X,B,G,R,
20 R,G,B,X and 22 X,R,G,B. The hardware converts to limited range BT.601.

## Decoder

The driver itself takes 0.2 ms or less per frame. At lower clocks (156 and
312 MHz), about three quarters of the time of a 4K H.264 frame follows the
engine's clock, and HEVC almost all of it. The clock is already at the
vendor's limit, and none of the 20 mode and buffer settings tried made H.264
faster by more than the noise of 3 %. So H.264 4K stays at about 40 fps.

What did improve, by taking two posted series by Jernej Skrabec for the H616
(patchwork.kernel.org series 1206285 and 1224041):

- VP9 in hardware. The A733 uses the same registers.
- VP8 above 2048 pixels.
- Fixes, among them one for memory lost each time a player is killed.

| Clip | Against FFmpeg's software decoder |
| --- | --- |
| VP9 640x360, 1280x720, 1920x1080, 2560x1440 with tiles, 3840x2160 | identical |
| VP9 854x478 and 66x66 | identical |
| VP9 error resilient with segments | identical |
| VP9 10-bit 1280x720 | upper 8 bits identical; the output has 8 bits |
| VP8 1280x720, 3840x2160 | identical |
| H.264 and HEVC 3840x2160 | identical |
| Five streams at once (VP9, VP8, HEVC) | identical |

VP9 speed including the start of GStreamer: 200 frames of 1080p in 0.73 s,
60 frames of 4K in 0.79 s. 15 players killed in the middle left no memory
behind. A damaged file caused one timeout, and the next file decoded
correctly. `v4l2-compliance`: 49 of 49.

The H.264 code waited without a limit for the bitstream parser. With the
engine hung on purpose (`VE_MODE` bit 18), every later video program blocked
until a reboot. It now gives up after 1 ms, and the next program works. The
same fix is already posted (Arun Iyengar, 2026-12-01), so there is nothing to
send.

Not tested: MPEG-2 after the new series, VP9 with a changing picture size
(the series says it is mostly unsupported).

### The reset after each VP9 frame

Series 1224041 resets the decoder core after every VP9 frame and says an H.265
picture of another context fails otherwise (seen on H616). Checked on the A733
with the installed kernel (00212): six streams at once for 50 s (VP9 640x360,
1920x1080, altref and error resilient, HEVC 3840x2160, H.264 1920x1080), each
output compared with the one decoded alone. With the reset, 136 decodes all
matched, 4 of them HEVC. With only the `cedrus_engine_reset()` call removed
(out-of-tree copy of the module), HEVC failed 4 of 4 with `Failed to setup
decoding job: -22`; the other streams still matched. HEVC, VP9, HEVC run one
after another did not show it. The installed module was loaded again after.

A test report for the series is in `patches/wip/cedrus-vp9-tested-by/`.

## Screen over Wi-Fi

See `tools/screen/README.md`. 1080p60, 35 ms from a key to the decoded
picture on the laptop.
