# A733 USB2 module autoload and USB3 retest — 2026-12-19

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

## USB3 retest on the same release

The owner inserted the Kingston `0951:1666` stick in the upper blue socket
after the final boot.

- **Link.** Native xHCI linked it at 5000 Mbit/s (`/sys/bus/usb/devices/2-1/speed`).
- **Read-only throughput.** The disk stayed unmounted. Two direct 256 MiB reads
  ran at 212 and 215 MB/s, and a 2 GiB direct read at offset 4000 MiB ran at
  197 MB/s.
- **First 64 MiB.** Two direct reads gave the same digest, SHA256
  `8ea8b4d31acee2092acfe3118292f402d8d4ed56b94f7e7efae15ca573031f6a`. This
  differs from the 2026-11-19 digest because the stick has since been
  rewritten with an archiso image (iso9660 label `COS_202611`, created
  2026-11-23).
- **End-to-end integrity.** A user-space ISO9660 reader read the image's own
  `arch/x86_64/airootfs.sha512` checksum file and hashed the 2,974,900,224-byte
  `airootfs.sfs` through the same path. The result was `OK`. The board kernel
  has no iso9660 support, so the reader was used instead of mounting.
- **Hotplug.** The owner unplugged and replugged the stick. The disconnect was
  reported at 324.06 s, and the stick re-enumerated at SuperSpeed (device
  number 3) at 329.74 s. A read after the replug matched the digest above.
- No USB, SCSI or xHCI errors and no oops appeared.

Evidence:

| File | SHA256 |
| --- | --- |
| `artifacts/logs/uart/a733-uart-20261218T230929Z-usb3-retest.log` | `8457c3c95ac6b70d11e5df97b3a3cdaf412f1db9c93de4c73f4e43d3b6f9d3db` |
| `artifacts/logs/a733-usb3-hotplug-dmesg-20261219.log` | `9eae34986d3fdd9825496f8685dc38fb0527c2a0cccfa143102b49062a9071bb` |
| `artifacts/logs/a733-usb3-isock-20261219.py` (reader) | `494008ba86e87313ec5355abf51da26318a291cae68b162eb823ea4339167196` |

## Limits

- No USB2-only device was attached to the blue socket, so host0 enumeration was
  not re-exercised on this release.
- No media writes were performed, and USB across s2idle was not tested.
- Bus numbers vary between boots because probing runs in parallel. Use sysfs
  paths, not bus numbers.
- The removed files are saved on the board in `/root/a733-usb-guard-backup-20261219/`.
- The 7.1.3 fallback lacks these modules, so it is unaffected.
