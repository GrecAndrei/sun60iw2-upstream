# A733 USB2 hosts: normal module autoload replaces the gated service — 2026-12-19

## Result

The four legacy USB2 controllers (host0 `4101000`/`4101400`, host1
`4200000`/`4200400`) now probe through ordinary udev module autoload at boot.
The module blocklist `configs/a733-usb-host-modprobe.conf`, the
`a733-usb-host.service` unit, and its `scripts/a733-usb-host.sh` bind script
are removed. That script blocked host0 until host1 was ready and rebooted the
board if a probe took longer than 10 s.

The guard was added on 2026-10-11 (`141e13b`), before host0 had ever been
probed. No EHCI/OHCI probe hang was ever recorded. The only recorded USB probe
timeouts were DWC3 `dwc3_core_soft_reset` `-110` failures on the separate
native controller (`2026-10-15-direct-usb2-functional-trial.md`), and those
were resolved separately.

## Exact artifacts

- Release `7.2.9-a733-trial-20261213T184238-00062-g0dc6b3e03064`, unchanged.
- `/boot/Image` SHA256 `ec80c098ae00c54e081467444ef0edc71a264b0220ce12adf453e8e331d128bc`.
- DTB SHA256 `d7b13676ace47ef0f1ced56a38383b46b311dc2fccccf695a7f650287743ad23`.
- Root UUID `6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf` was checked before each change.

Only the board userspace configuration changed. No kernel, DTB, or module was
rebuilt.

## Tests

1. **Runtime reorder, no reboot.** All four controllers were unbound, and
   `usb_storage`, `ehci_platform`, `ohci_platform` and `phy_sun4i_usb` were
   removed. They were then reloaded with no `driver_override`, so host0 probed
   first. All four bound within about 1.2 s, and host1's hub `1a40:0101`
   re-enumerated at 480 Mbit/s.
2. **Three guarded trial boots without the blocklist.** In each boot, udev
   bound all four controllers between about 19 and 26 s of uptime. The host1
   hub enumerated, `systemctl --failed` was empty, and the hardware watchdog was
   active.
   - An early-boot one-shot unit restored the blocklist on any boot not
     confirmed over SSH, so a watchdog reset or power cycle would have reverted
     the change.
   - In the first trial that unit lacked `RemainAfterExit=yes` and ran a second
     time at 34.5 s. That restored the blocklist early, after all modules had
     already loaded, so that boot's result stands. Trials 2 and 3 used the fixed
     unit.
3. **Final boot with the guard fully removed** (boot id
   `be0184ec-1777-484b-ae26-d9cb4108964f`). All four controllers were bound,
   the hub was present, there were no failed units, and the watchdog was active.

The UART capture covers trials 1–3 and the final boot. It contains no oops,
call trace, or hung-task report:
`artifacts/logs/uart/a733-uart-20261218T230124Z-usb-autoload.log`
(SHA256 `135872f5bf147f6b68ab1efbd6a5dcd784f05f3f1edc5651eed4fff8189eb290`).

## Limits

- Only host1's hub was attached. No device was in the upper blue socket, so
  host0 and SuperSpeed enumeration were not re-exercised on this release. The
  2026-11-19 storage results belong to that earlier artifact set.
- Bus numbers vary between boots because probing runs in parallel. Use sysfs
  paths, not bus numbers.
- The removed files are saved on the board in `/root/a733-usb-guard-backup-20261219/`.
- The 7.1.3 fallback lacks these modules, so it is unaffected.
