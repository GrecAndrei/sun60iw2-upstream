# PRCM and PWM clock check (2026-12-27)

After the CPU PLLs turned out to run from the 26 MHz DCXO instead of the
assumed 24 MHz, the other users of the `osc24M` placeholder were checked.

A PWM channel without a pin was set to a 100 ms period and its counter was
timed against `CLOCK_MONOTONIC_RAW` (`CLOCK_MONOTONIC` is off by up to 2 %
shortly after boot, while NTP corrects it).

| Block | Real clock | Before | After |
|---|---|---|---|
| `r_pwm` (PRCM `hosc`) | 26.000 MHz | 92.307 ms | 100.000 ms |
| `pwm0`, `pwm1` | 24.000 MHz | 99.999 ms | 99.999 ms |
| RTC seconds | - | 30.000 s in 30 s | 11.000 s in 11 s |

The "before" run used `CLOCK_MONOTONIC`, 57 minutes after boot.

## Changes

- `f8d7ec98bc5f`: the `timer@3009000` node is gone. It claimed the A23 register
  layout. With the bus clock switched on by hand, the A23 registers ignored
  writes, and a timer in the bank at 0x20 counted at 24 MHz. The node did not
  enable the bus clock either. Linux had registered it as broadcast timer, but
  there is no cpuidle state that needs one.
- `7bd6e5056b35`: `r_ccu` gets `dcxo26M`, `pwm0` and `pwm1` get `CLK_SYS_24M`.

`pio`, `r_pio` and `wdt` still name `osc24M`. The pin controllers use it only
for `input-debounce`, which no node sets, and the watchdog driver does not read
the rate. Their real clocks were not measured.

## Result

Release `7.4.0-a733-v74-00170-g7bd6e5056b35`, Image
`0aed9dcef8e9678da536dd5a2c832c6d107831adb1f1898e4616bf9921a289e3`, DTB
`c386da2c0c3b1858c985e18504333a01e2848076805174a92adf49c81897e25d`, boot ID
`3befd742-0ab9-42b1-9ad3-8f75268428ec`. Trial boot, promotion, Wi-Fi,
Bluetooth, an s2idle cycle and an E902 start and stop passed.
Logs: `artifacts/logs/uart/a733-uart-cleanup-33-*` and
`artifacts/cleanup-trials/logs/33-*`.

A cold start on this release passed as well: after `systemctl poweroff` the
owner cut and restored the power. Boot ID
`e979fedd-00e5-4fac-b5dc-65728417b356`, no failed units, no kernel errors,
Wi-Fi, Bluetooth and both sound cards present. The serial capture started at
0.7 s of kernel time and holds only pieces of the boot0 output:
`artifacts/logs/uart/a733-uart-coldstart-00170-235132.log`.

Later the same evening the commits after `a0ac6bf49f2a` were rewritten: Gmail
address in sign-offs and authors, session links removed, all trees identical.
The tip `7bd6e5056b35` that the board release names is now `c1d70fccda09`. The old
commits stay reachable through `backup/a733-v7.4-before-email-fix`.
