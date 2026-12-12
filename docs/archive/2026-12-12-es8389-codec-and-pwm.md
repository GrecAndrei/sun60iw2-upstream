# ES8389 codec correction and A733 PWM driver — 2026-12-12

## Summary

- The Orange Pi 4 Pro audio codec on TWI7 address `0x10` is an **Everest
  ES8389**, not an ES8388. The 2026-12-06 audio validation of
  `7.2.9-00040-g5530a41f3054` proved I2S4/DMA timing only: with the
  `es8328` driver bound, every capture was all-zero samples and every
  codec register read returned `0xff`.
- The board now binds the mainline `es8389` driver. A codec-internal
  DAC→ADC mix carries a 1 kHz tone end to end (I2S4 TX → codec → I2S4 RX).
- The mainline `es8389` driver unbalanced the codec MCLK (`i2spcm4`)
  refcount on probe and on resume; it is fixed in the integration tree.
- New `pwm-sun20i` driver for the two main-domain D1-style PWM
  controllers (`0x2527000`, `0x2528000`, ten channels each), checked
  through sysfs and live registers. The output **waveform on a pin is not
  yet observed** (no on-board consumer, see Limits).

## Codec identification evidence

Running `7.2.9-00040-g5530a41f3054` (es8328 bound to `2-0010`):

- `i2cdump -f -y 2 0x10 b`: `0x00`–`0xef` all `0xff`; `0xfd 0xfe 0xff` =
  `83 89 01` (ES8389 chip ID). RTC (`1-0051`) reads on another bus are
  valid, so the controller read path works.
- Capture at every ES8388 PGA/mux setting: peak 0, 0 non-zero samples.
- I2S4 internal loopback (set `CTL` bit 3 at `0x2536000` during
  play+record of `/dev/urandom`): 144,894 / 192,000 non-zero samples. The
  SoC side (I2S4 RX, DMA, `PK3` din0 mux) works; the fault was the codec
  description.
- Vendor image 1.0.6 (`vmlinux-5.15.147-sun60iw2`, SHA-256
  `fa1f28e4e6b53dc5976e626d3d104f5ac94255bd2df3e5e676ebba50eab81f9a`):
  the only Everest compatible string is `everest,es8389`;
  `es8389_set_bias_level` at `0xffffffc008e17dec`. The vendor DTB node
  `compatible = "everest,es8388", "everest,es8389"` binds through the
  second entry. Vendor 1.1.0 (6.6.98) carries the same driver.

## Integration commits (`feature/a733-pwm`, on `58fda1afd`)

| Commit | Subject |
|---|---|
| `1fe809e69` | arm64: dts: allwinner: orangepi-4-pro: describe the ES8389 codec |
| `cdf2fba58` | ASoC: codecs: es8389: balance MCLK enable and disable |
| `42c84132a` | dt-bindings: pwm: add Allwinner A733 PWM controller |
| `c6b5025c6` | pwm: add Allwinner D1-style PWM driver for A733 |
| `c7b3e0399` | arm64: dts: allwinner: a733: add PWM controllers |
| `41db842d7` | arm64: configs: sun60iw2: enable the A733 PWM driver |

WIP export: 31 patches, tip `41db842d7`, tree
`e4b623b74a38c49916283a7baaaefce912d95ff7`; clean `git am` replay and
exact tree equality PASS.

## Hardware validation

### ES8389 fix — `7.2.9-a733-trial-20261212T220737-00031-gcdf2fba581c4`

| Artifact | SHA-256 |
|---|---|
| `Image` | `3479c12973d7de4e07e4fded7b92c1fe6f9f34e44e2b46de7134bbc604f5c22b` |
| `sun60i-a733-orangepi-4-pro.dtb` | `c1d75cc37a5714c8a1ba8902b49418c98ceb4dcdeacc7632442d35d5cd0935d2` |
| `snd-soc-es8389.ko` | `097358c1a46d7c00dd022d96b7f2f0e3188f1f656dcd1bc957dfe7f56eb25ac9` |

Guarded OTA trial promoted on Wi-Fi health, then normal boot
(`boot_id=23b239e4-1912-4a14-9b06-d9167505185e`), `/boot` hashes match.

- Card `orangepi-4-pro-es8389`; codec registers read real values.
- 1 s streams: play 48 kHz 1037 ms, 44.1 kHz 1010 ms; capture 1011 ms,
  exactly 192044 / 176444 bytes; full duplex 384044 bytes.
- Capture noise floor peak 24–29 (was exactly 0).
- 1 kHz tone, amplitude 8000, codec `ADC Mixer DAC* ADC* Mixer` on:
  capture peak 8017–8044, 1 kHz bin 3999.7, 700 Hz/1.5 kHz bins 0.0;
  mixer off: noise only.
- `i2spcm4` enable count: 0 idle, 2 during playback (I2S + codec), 0
  after 20 open/close cycles; no `already disabled/unprepared` warnings
  (the unfixed driver warned on every probe).
- s2idle with minute-aligned HYM8563 wake (armed == expected), 52.7 s
  across the 16 s WDT0; post-resume tone loopback and both capture rates
  pass; `i2spcm4` count back to 0 when idle.
- Regression on the same boot: GPADC0 8 channels, HYM8563 read, SPI NOR
  repeat-read identical, DVFS steps 408 MHz–1.8/1.992 GHz on both
  clusters, thermal zones, USB hub enumeration, E902 remoteproc start +
  2000/2000 RPMsg round-trips (avg 58.1 µs, 17,221 msg/s) + 3 restarts +
  stop, Bluetooth `AIC8820` HCI 5.4 power-on and LE scan (32 devices),
  no failed units.

### PWM — `7.2.9-a733-trial-20261212T221616-00035-g41db842d7db8`

| Artifact | SHA-256 |
|---|---|
| `Image` | `77be2a721421d6f4d25a5976e004c39d4555752fc765ac2fa1c9a11bf4ac61b0` |
| `sun60i-a733-orangepi-4-pro.dtb` | `1e9adc4f457c7339a58be1329d56f26a1442cea4c53f6c87278160f4fa358f3f` |
| `pwm-sun20i.ko` | `81424a7c6758abe1cfd77a06051d53514202f20b51e4555098c31db552b3ca16` |
| `snd-soc-es8389.ko` | `1673943874430b2376cc4a458d346e24695d71c70b426146048e098b38997f90` |

Guarded OTA trial promoted (`boot_id=d04327c7-57b6-42b2-b3a6-bed21caa314a`).

- Register layout from the shipped vendor 5.15.147 kernel:
  `sunxi_pwm_v203_data` (`0xffffffc00979ced8`) = PDZCR `0x60`, PER
  `0x80`, CER `0xc0`, VER `0x50`, PCR `0x100`, PPR `0x104`, PCNTR
  `0x108`, per-channel stride **`0x40`** (v201: `0x20`). Live `0xf0`
  reads `0x00030001`.
- `pwmchip0` (2527000) and `pwmchip1` (2528000), `npwm=10`.
- Channels 0 and 9 of both chips at 25 µs/50 %, 1 ms/25 %, 100 ms/100 %
  and 2 s/0 %: PCCR/PCR/PPR decode to the requested period and duty
  (e.g. 2 s → divider 736, 1,999,988,000 ns), PER and PCGR bits set,
  channel counter advancing; disable clears PER. Shared-pair divider:
  a 2 s period on channel 1 while channel 0 runs at 25 µs returns
  `-EBUSY`; a compatible 50 µs period is accepted. Result 22/22.
- Polarity: `normal` sets PCR bit 8 (`0x100`), `inversed` clears it.
- Audio tone loopback repeated on this artifact: pass, no MCLK warnings.

UART captures: `artifacts/logs/uart/es8389-trial-20261212T220401.*`,
`es8389-fix-trial-20261212T220737.*`, `es8389-s2idle-20261212T221104.*`,
`es8389-normal-boot-20261212T221232.*`, `pwm-trial-20261212T221616.*`.

## Status classification (2026-12-13)

| Item | Status |
|---|---|
| ES8389 codec binding, I2S4 DAI link, digital DAC→ADC path | Hardware-tested (artifacts above) |
| ES8389 MCLK refcount fix | Hardware-tested (enable count, 20 cycles, s2idle) |
| Headphone output / microphone input (analog jacks) | **Implemented, not hardware-tested** |
| `pwm-sun20i` register programming, pair divider sharing, polarity | Hardware-tested (register/sysfs level) |
| PWM waveform on a physical pin | **Implemented, not hardware-tested** |

The owner deferred the jack and pin checks (no jumper or listening test
planned); they remain open and must not be described as working. The
feature branches were fast-forwarded into `debug/a733-v7.2.9`
(`11757ab48`), and the board runs the promoted
`7.2.9-a733-trial-20261212T221616-00035-g41db842d7db8`.

## Limits

- Analog headphone output and microphone input were not listened to or
  driven; the tone test is codec-internal (digital) only.
- PWM pin output is unverified. The A733 PIO data register does not
  reflect pins muxed to a peripheral function (idle-high TWI7 `PJ22`/
  `PJ23` read 0), so it cannot sample PWM. A jumper from a PWM pin to a
  GPIO input, or a scope, is needed. The board DTS enables `pwm0`/`pwm1`
  without pin muxing.
- Only the 24 MHz HOSC source is supported (periods ≥ 2 HOSC cycles);
  `s_pwm0` (`0x7023000`, R-CCU module clock) is not described.
- The generated `pinctrl-sun60i-a733.c` ended with a blank line (`git am`
  whitespace warning). Fixed on 2026-12-13 in `generate_pinctrl.py`; the
  regenerated file is in integration commit `11757ab48`.
- These results apply only to the exact artifacts above.
