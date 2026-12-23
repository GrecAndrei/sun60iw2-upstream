# Headphone jack listening test (2026-12-23)

Follows the [ES8389 record](2026-12-12-es8389-codec-and-pwm.md), which left the analog
jack untested. Board on `7.4.0-a733-v74-00107-gb9622468e3ce`, hashes in the
[open BL31 record](2026-12-22-open-bl31-kvm.md#installed). Apple EarPods with a 3.5 mm
plug; the owner listened, commands ran over SSH. No UART capture was made.

## Headphone output: works

- 440 Hz beeps at -60, -50, -40 and -30 dBFS, DAC volume at its default 191: "beautiful
  and clear".
- Left-only and right-only beeps came from the correct sides.
- `HPOL` and `HPOR` were on during playback.

## Microphone: works, quality open

Five seconds of speech per input setting, 24 dB PGA gain. RMS of 50 ms blocks, median and
90th percentile, in 16-bit steps:

| PGA select | Left | Right |
|---|---|---|
| Differential | 0.6 / 2.4 | 19.2 / 79.3 |
| Line 1P (left), Line 2N (right) | 1.2 / 1.2 | 3.2 / 17.9 |
| Line 2P (left), Line 1N (right) | 7.5 / 15.3 | 1.1 / 1.2 |

- Only the second input pair carries the signal, so the jack microphone is on
  `INPUT2`, the right channel, and `Differential` is the strongest setting.
- The owner recognised their voice in the playback, with scratching behind it.
- The left channel had 341 full-scale samples around 3.07 s of the differential
  recording. Not explained.

## Scratching: mostly Wi-Fi activity

A SteelSeries Arctis 3 (right input, 36 dB) gave a clear voice, with a pitch near 110 Hz,
and the same scratching. It is a series of clicks one or two samples long. The unused
right input had none at 36 dB, idle, with all CPUs loaded or during SD reads, so they
enter on the microphone line or its supply, not in the ADC or DMA.

Clicks per second on the microphone input, headset mute button pressed (mute not
confirmed), two rounds of 6 s recordings:

| Wi-Fi | Round 1 | Round 2 |
|---|---|---|
| idle | 17.6 | 19.2 |
| flood ping to the gateway | 326.2 | 336.4 |
| `wlan0` down | 13.4 | 15.2 |

Traffic raises them about 18 times. Not separated: radio pickup, the SDIO lines and the
3.3 V or microphone supply. The clicks left with `wlan0` down have no known source; the
module stayed powered and Bluetooth was not switched off.

Script and output: `artifacts/logs/a733-mic-wifi-20261223.{py,log}`.

## Open

- Repeat with the Wi-Fi and Bluetooth module unpowered.
- A thump fills the first 0.5 s of a recording.
- The board DTS routes the microphone to `INPUT1` as well, which this test contradicts.
- Jack detection is not described; the vendor DTB has a `hp-det-gpio` that has not been
  matched to this jack.
