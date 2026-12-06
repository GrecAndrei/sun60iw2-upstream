# DMA, audio, GPADC validation and clean-kernel promotion — 2026-12-06

## Promoted release

Kernel release `7.2.9-00040-g5530a41f3054`, vermagic
`7.2.9-00040-g5530a41f3054 SMP preempt mod_unload aarch64` (clean, no `-dirty`).

Integration commits on `debug/a733-v7.2.9` (on top of `b8af981e6`):

- `accb82a28` — `dmaengine: sun6i: support A733 per-channel IRQ registers and 35-bit addressing`
- `45ac465f3` — `arm64: dts: a733: add GPADC0, I2S4, ES8388 audio, and mmc2 DS/store clocks`
- `5530a41f3` — `arm64: defconfig: sun60iw2: enable sun6i DMA, GPADC, and ES8388/I2S4 audio`

Source commit in `projects/sun60iw2-upstream`: `130e8ca`
(`arm64: a733: add GPADC0, I2S4/ES8388 audio, mmc2 updates, and defconfig categories`).

Artifact SHA-256:

| Artifact | SHA-256 |
|---|---|
| `Image` | `4ef8938656e9c4217c3a3767016953ded453b4b8c2cab0bc18e01dc0f47f71ff` |
| `sun60i-a733-orangepi-4-pro.dtb` | `46dc788c366525a2b3f74c5bbb872b74ddafc4153253dd13b69c00d02b5e527d` |
| `sun60i-a733-orangepi-4-pro-pvr-lab.dtb` | `9de7bef531296d67cdeee8921b5f23f807dae5d351c2e1f3e272468fd63d20fc` |
| `aic8800_core.ko` | `0a8a78e3806fe39cf7fd66d526d6c5124d0e2a2f560691c69b012662e447a9a7` |
| `aic8800_sdio.ko` | `db6e2628354f6bc226af00772515774b75d3501c1c659d4f8b7627e305dec1df` |

## DMA root cause

Live register dump during active `aplay` proved A733 DMA IP v1.02/v3.3
lacks the packed `DMA_IRQ_EN0` register; IRQs are per-channel at pchan base
`+0x34` (enable) / `+0x38` (status, write-to-clear). Pending status
`0x00000003` never fired, stalling playback ~2.4x and failing capture with
`-EIO`. High-address LLI bits are 35-bit fields (`<< 11` src / `<< 15` dst),
matching vendor `sunxi_dma_v106`. The fix is upstream-clean and confined to
`has_per_chan_irq` / `has_35bit_addr` on the A733 config. Post-fix:
`4601000.dma-controller` fires 8 IRQs per 1 s 48 kHz stream (16 for two
streams), TX+RX channels `dma0chan0/1` bound to `2536000.i2s`.

## Hardware validation (promoted clean kernel, normal boot)

Guarded OTA promotion: `boot_id=78055620-df85-4709-a0a0-a0279209b8d1`,
`/proc/cmdline` free of `a733.ota_trial`/`a733.ota_rollback`, `/boot/Image`
and DTB hashes match the table above, `/boot/a733-ota/rollback/` preserves
`7.2.9-00037-gb8af981e6b9f` (`8c128209...`). Note: a stale drop-in
`99-a733-usb-trial.conf` (`ConditionKernelCommandLine=!a733.ota_trial=1`,
leftover from the earlier USB trial era) was blocking automatic promotion;
it was moved aside to `/root/99-a733-usb-trial.conf.stale` and promotion
then completed normally.

UART capture: `/tmp/uart-fix-225029.reconnect-565.raw` (offset 860420 before
promotion reboot).

- **Audio playback** (stereo S16_LE, 1.0 s): 48000 Hz wall-clock 1.029 s;
  44100 Hz 1.002 s — real-time. Post-s2idle playback OK.
- **Audio capture**: 48000 Hz 1.004 s, file exactly 192044 bytes; 44100 Hz
  exactly 176444 bytes. Full-duplex simultaneous play+record passed
  (Trial #3, `-dirty` pre-promotion kernel). Post-s2idle capture OK,
  exactly 192044 bytes.
- **GPADC0** (`sun20i-gpadc`, scale 0.439453125 mV/LSB): ch0..7 raw
  4094 1373 2098 3002 3716 2027 1697 1646.
- **eMMC**: `mmc2` disabled as optional module socket; zero
  initialization-failure messages. Chip unpopulated on the tested board.
- **s2idle regression**: verified minute-aligned HYM8563 wakealarm
  (`armed == expected`), clean suspend entry/exit at the armed minute
  boundary, zero PM/audio/dma/gpadc/usb/phy errors, audio playback and
  capture both pass post-resume.

## Prior trial evidence (`-dirty` builds, same source)

Trial #2 established codec response after the schematic-verified power
fixes: ES8388 `DVDD` + TWI7 pull-ups are `BLDO4` (VCC-1V8-AUDIO),
`AVDD`/`PVDD`/`HPVDD` are `DC1SW2` (VCC-3V3), and `CLK_I2SPCM4` must be
parented to `CLK_PLL_AUDIO1_DIV5` at 24.576 MHz for a valid initial
`set_sysclk`. Trial #3 validated the DMA fix. The HYM8563 wakealarm has
minute resolution; sub-minute alarm writes truncate into the past and
never fire (this caused the first trial's apparent suspend wedge — a test
artifact, not a kernel regression).
