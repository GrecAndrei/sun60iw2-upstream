# A733 hardware spinlock — 2026-12-13

## Summary

- The A733 hardware spinlock at `0x03005000` uses the mainline
  `sun6i_hwspinlock` register layout and reports one bank of 32 locks.
  It is described with `"allwinner,sun60i-a733-hwspinlock",
  "allwinner,sun6i-a31-hwspinlock"`.
- Mainline `sun6i_hwspinlock` could not probe a schema-valid node: it looks
  up its clock and reset by the name `"ahb"`, while the binding defines no
  `clock-names`/`reset-names` (and `additionalProperties: false`). The first
  trial failed with `unable to get AHB clock (-2)`. The driver now requests
  the single clock and reset without a name. This is an upstream candidate
  fix independent of A733.
- All 32 locks pass an acquire / held-state / release / re-acquire test on
  hardware. Status: **hardware-tested** (register level).

## Evidence

Neither shipped vendor kernel uses this block (`CONFIG_AW_HWSPINLOCK` is
unset in both the 1.0.6 `5.15.147` and 1.1.0 `6.6.98` configs), so the
evidence is the vendor DTB node plus live register captures.

- Vendor 1.0.6 DTB (`d49dfb0b…`): `hwspinlock@3005000`, 4 KiB, one bus
  clock and one reset, `num-locks = <0x20>`.
- Vendor source (secondary, consistent): `LOCK_SYS_STATUS_REG 0x0`,
  `LOCK_STATUS_REG 0x10`, lock *n* at `0x100 + 4n`, read `0` = acquired,
  write `0` = release — the same as mainline `sun6i_hwspinlock`.
- `/dev/mem` on `7.2.9-a733-trial-20261212T221616-00035-g41db842d7db8`, with
  CCU `0x02002724` (bus gate bit 0, reset bit 16) temporarily set to
  `0x10001` and restored to `0`: SYSSTATUS read `0x10000000` (bank field 1,
  i.e. `1 << (4 + 1)` = 32 locks in the mainline formula).

## Hardware trial

| Item | Value |
|---|---|
| Kernel commit | `56a501019` (`feature/a733-hwspinlock`, fast-forwarded into `debug/a733-v7.2.9`) |
| Release | `7.2.9-a733-trial-20261212T223116-00040-g56a501019e7e` |
| Image | `a195782e6056ddac783ccabce894950ec8e2d8b15e704ddbe7685dd6d9fb8b62` |
| Board DTB | `9672c1bdf47f388ae39e98a9341db7a707bd653f832d5f55ba2035712d10b6ed` |
| `sun6i_hwspinlock.ko` (installed, stripped) | `f131d9fc3af5b5c6c1c8f7aba960eebe6e24957d6f61249a066146584a756369` |
| Test module `hwlocktest.ko` | `bbc0fe9a4e4774b78f843813fdba73495a9416ebf41b9d184701ad3f3826ad5d` (source: workspace `artifacts/builds/hwlocktest.c`) |
| UART | workspace `artifacts/logs/uart/hwlock-trial-20261212T222903.log` (covers both the failing `00039` and the passing `00040` boots) |
| Deploy logs | workspace `artifacts/logs/setup/deploy-hwlock-*.log` |

Results on `00040` (boot ID `d84879a2-531d-4501-92a2-8e9730b2c725`):

- `3005000.hwlock` bound; debugfs `sun6i_hwspinlock/supported` = `32`.
- For each lock 0–31: `hwspin_trylock_raw()` succeeds; while held, STATUS
  (`0x10`) has exactly that bit set and a raw read of the lock register
  returns `1` (taken); after `hwspin_unlock_raw()`, STATUS reads `0`; a
  second acquire/release succeeds. Result: `32 pass 0 fail`.
- `rmmod`/`modprobe` cycle clean; no failed systemd units; the OTA trial
  promoted on Wi-Fi health.

## Limits

- No in-kernel consumer exists yet; cross-core contention with the E902 was
  not exercised.
- These results apply only to the exact artifacts above.
