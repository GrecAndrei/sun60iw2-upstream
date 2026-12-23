# 40-pin header GPIO map (2026-12-23)

Board on `7.4.0-a733-v74-00107-gb9622468e3ce`. **No signal has been observed at a header
pin**: the owner had no jumper wires. Only the internal pulls were tested.

## Map

From `physToGpio_4_PRO` in the vendor `libwiringPi.so.2.58` (SHA-256 `6f58e34c34a9…ff8da93`,
package `wiringpi-2.58-1`), identical to the wiringOP `next` source. The commented-out
`gpio-line-names` in the vendor 6.6 DTS differ and put header pins on the ES8389 I2S lines;
they are not for this board.

| Pin | GPIO | Pulls | Pin | GPIO | Pulls |
|---|---|---|---|---|---|
| 3 | PB3 | stays high | 8 | PL6 | stays high |
| 5 | PB2 | stays high | 10 | PL7 | stays high |
| 7 | PL4 | ok | 12 | PL8 | ok |
| 11 | PL9 | ok | 16 | PL5 | ok |
| 13 | PL12 | ok | 18 | PL2 | ok |
| 15 | PK9 | stays high | 22 | PD23 | ok |
| 19 | PE2 | stays high | 24 | PE12 | stays high |
| 21 | PE3 | stays high | 26 | PE4 | stays high |
| 23 | PE1 | stays high | 28 | PB4 | ok |
| 27 | PB5 | ok | 32 | PD5 | ok |
| 29 | PD0 | ok | 36 | PD6 | ok |
| 31 | PD1 | ok | 38 | PD7 | ok |
| 33 | PD2 | ok | 40 | PL13 | ok |
| 35 | PD3 | ok | | | |
| 37 | PD4 | ok | | | |

"ok": reads 1 with the pull-up and 0 with the pull-down (18 pins). "stays high" is not
explained; board pull-ups or an unpowered PE/PK bank are guesses. The owner counted 2 red,
2 yellow and 8 black header pins, which fits a Raspberry Pi style power layout.

## Open

- Drive test with jumpers 29-31, 33-35, 36-38 and 16-18:
  `python3 a733-gpio-header-20261223.py pair 29 31 33 35 36 38 16 18`.
- Bank voltages have not been measured. `spidev` is not enabled in the kernel.

Script and output: `artifacts/logs/a733-gpio-header-20261223.{py,log}`.
