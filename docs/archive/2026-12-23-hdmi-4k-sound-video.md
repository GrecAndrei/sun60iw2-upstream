# 4K, sound and video over HDMI (2026-12-23)

Follows the [DRM driver record](2026-12-23-hdmi-drm-driver.md). The Orange Pi 4 Pro now drives a
Philips 4K TV at 3840x2160 and 60 Hz, plays sound over HDMI and shows hardware decoded 4K video.

## Evidence

Trial builds were `7.4.0-a733-v74-00130-g627f8c7c369b-dirty`; their display code is that of the
commits `627f8c7c369b..76e47a7cdb77`.

| Test | Result |
|---|---|
| 3840x2160 at 60 Hz | 594 MHz pixel clock, PHY locked, scrambling on, `pll-periph0-480M` unchanged |
| HDMI sound | N 6144, CTS 148500 at 1080p60; owner heard the left and right test tones |
| 4K H.264 film, 10.5 minutes | Owner watched all of it and confirmed the picture; short stutters in detailed scenes |
| Hardest 20 s of the film, after the fix below | 542 frames at 30 per second, none dropped |
| Same scene as H.265 | 545 frames, none dropped, 12.4 ms of decoder time per frame |
| labwc desktop in 4K | Drawn by the GPU; owner typed in it at 1080p |
| s2idle for 35 s with the 4K desktop | Wakes, PHY locked, sound plays; the compositor returned in 1080p |

## Installed

Build `7.4.0-a733-v74-00137-g76e47a7cdb77`, clean tree, promoted by the guarded OTA trial. It is
the board default; `00130` is the rollback. The `.config` is that of `00130` plus HDMI sound,
uinput and 512 MB of CMA, so it still differs from the committed defconfig in the local version,
hung task detection, SysRq, the preemption model and etnaviv.

| File | SHA-256 |
|---|---|
| Image | `88a23846d1cf293a52550557e2be9ff2ff4ff6f175a980e8bdb91cc8180720d7` |
| Board DTB | `b85f016271099a4d1059a67cef92451a5a2d671b37bd522bf87dbe5c34f388d7` |

## Findings

- **YUV frames came out black.** The first channel has a scaler called ASU, most of whose
  registers sit at other offsets than those of the VSU mainline programs. Read back, the input
  height was 25 lines and the chroma sizes were zero. Writing the ASU offsets by hand showed the
  picture at once.
- **Mainline has no colour conversion for the DE33.** It writes to an address inside an unused
  channel. The converter of each channel is at offset `0x800` and takes the DE3 factors. The H616
  should profit as well; not tested there.
- **A hidden layer slows the decoder.** With an invisible 4K layer under the video, H.264 decoding
  took 34.2 ms per frame, more than the 33.3 ms available. Without it, 28.6 ms.
- **I2S interrupts.** Measured with the FIFO interrupt on during playback: I2S3 is SPI 45, I2S4 is
  SPI 29. The I2S4 entry had said 45. The driver does not use either.
- **256 MB of CMA is too small** for a 4K desktop and the 4K decoder together.
- **Keyboard latency** is about 16 ms on the board from the key event to the next frame, measured
  with injected keys. The rest of the delay the owner noticed is outside the board.
- PL4, the infrared input in the vendor device tree, is pin 7 of the header. It follows weak
  pull-ups and pull-downs, so nothing is connected to it.

## Open

- Pixel clocks come from a fixed 1188 MHz PLL. A Samsung CF791 offers 3440x1440 at 265.25 MHz,
  which is refused, so it runs at 2560x1080.
- Replugging the cable in 4K, and sound after a mode change, are not tested on this build.
- The decoder's frames cannot be shown by the compositor directly; the player needs the screen
  for itself.

## Logs

In `artifacts/logs/`, SHA-256 prefixes:

- `a733-hdmi-4k60-20261223.log` `f8a00d5ab7a6fe0c`
- `a733-hdmi-audio-1-20261223.log` `75b7b064b4c5bc16`
- `a733-key-latency-20261223.log` `ee79d26633b365a9`
- `a733-i2s3-irq-20261223.log` `1e5548e13e32587e`
- `a733-4k-deploy-20261223.log` `0d6a4199d08faee1`
- `a733-4k-sleep-20261223.log` `ea871253371bfc78`
