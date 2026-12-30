# Hardware testing by other people

Hardware testing does not require the owner's workstation or SD card. It
requires the same physical board kit the port targets, a downloadable test
kit with hash-verified boot payloads, and the official vendor image as the
bootstrap. This guide is the reproducible procedure.

## Who can run which tier

| Tier | Tester needs | What it proves |
|---|---|---|
| Static (no board) | This repository + reconstructed workspace ([continuation guide](continuation.md)) | Layout/factory checks, hermetic readiness regressions, patch replay, AIC8800 skeleton compile |
| Tier A — kernel boot | Orange Pi 4 Pro kit below + test-kit release | Candidate boots on real hardware: UART login, release/vermagic/hash identity, watchdog device, USB/SDIO enumeration, reboot persistence, rollback to the proven boot set |
| Tier B — full runtime | Tier A + Arch Linux ARM rootfs (owner `artifacts/rootfs/` copy, see continuation guide) | Guarded OTA promotion/rollback flow, AIC8800 station/monitor/inject healthchecks, systemd watchdog service |

A contributor without a board can still contribute source, generator, and
documentation changes; the PR template requires stating "not tested on
hardware" explicitly. Never borrow hardware evidence from another payload:
every rebuild needs its own trial.

## Equipment

- Orange Pi 4 Pro board (Allwinner A733). Official store links are on the
  [Orange Pi 4 Pro download page](https://www.orangepi.org/html/hardWare/computerAndMicrocontrollers/service-and-support/Orange-Pi-4-Pro.html).
- Stable 5 V supply rated for the board (see the official user manual linked
  from the same page) and a microSD card (16 GB or larger recommended).
- USB-to-UART adapter, 115200 8N1, attached so the host sees a stable
  `/dev/serial/by-id/` path.
- Linux host PC for building, imaging, UART capture, and (Tier B) offline OTA.
- Optional: Ethernet/Wi-Fi LAN for SSH and network checks. UART alone is
  enough for Tier A kernel checks.

## Downloadable test kit

Release [`hw-test-kit-20261212`](https://github.com/GrecAndrei/sun60iw2-upstream/releases/tag/hw-test-kit-20261212)
contains hash-verified boot payloads built from the GPL kernel sources in
this repository. Verify downloads before use:

| Asset | SHA-256 | Contents |
|---|---|---|
| `proven-7.1.3-boot-set.tar` | `4b6b768dbbec9d5c7f8d514f9ffe8cb6e80b2261ef1585b6b42ed06f220a5bc3` | Proven rollback/control set: `boot/Image`, DTB, `boot.cmd`/`boot.scr`, `lib/modules/7.1.3-a733-watchdog-20261007T184206-00017-g4510cd282aad-dirty/` with module metadata and AIC8800 `.ko` pair |
| `a733-7.2.9-sealed-candidate-27276740a.tar` | `4ae3a238c7905028199c683d698119a814e3ab7e4516c5201972e9fc8c4e1af3` | Sealed candidate from the 2026-10-08 guarded trial: `boot/Image`, DTB, module metadata, AIC8800 `.ko` pair, `meta/build-set.json` |

Payload hashes inside the tars (recorded in
[`2026-10-08-linux-7.2.9-hardware-trial.md`](../archive/2026-10-08-linux-7.2.9-hardware-trial.md)):

- Proven 7.1.3 Image: `cf8fba68035cfed8225157cc84a5de8a0234ab281c4fc409a3a2083cf63b7998`
- Proven DTB: `ff3d828b91878d4a4bf7dbc33404d56c82e29d65046ad0ddf68efa18a2d8a114`
- Sealed 7.2.9 Image: `ff6c0fb387cb0fa4fb93f79f46ec5c200dcbe5259e6fcb5a6a828c79779acc99`
- Sealed 7.2.9 DTB: `ff3d828b91878d4a4bf7dbc33404d56c82e29d65046ad0ddf68efa18a2d8a114`
- AIC8800 core/sdio modules (7.2.9 sealed): `9a9cba039c194436fd84ca1fd994dfc21bff39426af7bee50874240de0cb37e1` / `c58e07fed7e3ec02b477fbd92834c9ad274108f3c2fdd9aa14d9617c1f4dea05`

The tars contain no firmware. AIC8800 firmware comes from the vendor image
in step 1.

## Step 1 — bootstrap SD from the official vendor image

The vendor image provides the reserved boot chain (first 32 MiB: boot0 at
sector 16, boot package at sector 32800), the ext4 root partition starting
at sector 65536, and the AIC8800 firmware under `/lib/firmware/aic8800d80/`.
See [`bootloader.md`](bootloader.md) for the layout; do not overwrite the
reserved area during kernel tests.

1. Download the official Orange Pi 4 Pro Ubuntu image (1.0.6, Jammy,
   Linux 5.15.147) from the
   [official downloads folder](https://drive.google.com/drive/folders/1TcFAGTblG_gbDhwFotEWS0y78LwHA-VG?usp=sharing).
   Expected file: `Orangepi4pro_1.0.6_ubuntu_jammy_desktop_xfce_linux5.15.147.img`.
2. Identify the SD card explicitly (`lsblk -d -o NAME,TRAN,SIZE,MODEL` plus
   `lsblk` for partitions). Never identify it by `/dev/` name alone, and
   never write to a device you have not verified. Flash with your usual
   imager or `dd` to the whole device, then `sync` and unmount cleanly.
3. Attach UART, start capture from the source checkout, and boot the vendor
   system once as a control:

```bash
sudo tools/setup-a733-uart-access.sh
python3 tools/a733-uart.py console --reconnect
```

Logs land in `artifacts/logs/uart/` in a workspace layout. On the board,
verify the vendor identity and firmware hash:

```text
uname -r                                      # 5.15.147-sun60iw2
sha256sum /lib/firmware/aic8800d80/fmacfw_8800d80_u02.bin
# expected: 55b5a20865aca7cd2edaae1733a36da45d2b0b29060bc243d8e9ec212e139f6c
```

Stop here if the vendor system does not boot: fix board/power/SD/UART first.
Kernel testing on a board that cannot boot its vendor image proves nothing.

### Root-UUID note for guarded tools

The owner's guarded OTA and watchdog-expiry helpers check the UUID of the
partition behind `/boot` and refuse it unless it is
`6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf`. On the owner's board that partition is
the SD card; the system root is on the NVMe drive since 2026-12-28. A fresh
vendor card has a different UUID. `scripts/update-sd-boot.sh` (used in the
manual Tier A installs below) accepts another card if you pass its UUID with
`--root-uuid`. For Tier B, or for the watchdog expiry helper, set the UUID on your dedicated test card only:

```bash
sudo tune2fs -U 6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf /dev/<sd>p1
sudo blkid /dev/<sd>p1   # verify before proceeding
```

Boot arguments reference the partition by PARTUUID, so changing the
filesystem UUID does not affect booting. Never clone this UUID onto the
owner's designated card or any other card you also use as a rollback source.

## Step 2 — install the proven control boot set (Tier A)

Mount partition 1 on the host, back up the vendor boot files, extract the
proven tar, regenerate module metadata, and verify hashes by reading back
from the card:

```bash
ROOT=/mnt/a733-root   # adjust; create the mount point first
sudo mount /dev/<sd>p1 "$ROOT"
sudo cp -a "$ROOT/boot" "$ROOT/boot.vendor-backup"
sudo tar -xf proven-7.1.3-boot-set.tar -C "$ROOT"
sudo depmod -a -b "$ROOT" 7.1.3-a733-watchdog-20261007T184206-00017-g4510cd282aad-dirty
sha256sum "$ROOT/boot/Image" \
  "$ROOT/boot/dtb/allwinner/sun60i-a733-orangepi-4-pro.dtb"
# expected: cf8fba68… (Image), ff3d828b… (DTB) — full hashes above
sync && sudo umount "$ROOT"
```

Install the development UART autologin **on the board** (see
[`testing.md`](testing.md); physical UART access then grants root, so use
only on your own lab board):

```text
/etc/systemd/system/serial-getty@ttyS0.service.d/60-a733-development-autologin.conf
  <- configs/a733-serial-getty-autologin.conf
systemctl daemon-reload && systemctl restart serial-getty@ttyS0.service
```

Boot and verify the control before any candidate work:

```text
uname -r        # 7.1.3-a733-watchdog-20261007T184206-00017-g4510cd282aad-dirty
cat /sys/class/watchdog/watchdog0/state /sys/class/watchdog/watchdog0/timeout
dmesg | grep -iE 'mmc1|aic8800|watchdog'
```

Capture the full UART log. This control boot is your rollback reference:
the extracted tar stays on the host for the whole session.

## Step 3 — trial a candidate kernel (Tier A)

Two candidate sources are supported:

- **Sealed kit candidate** — the 7.2.9 tar in the release. Same manual
  install as step 2 (`depmod -a -b "$ROOT" 7.2.9-a733-series-check-00016-g94deac78d3f7`),
  then boot. This reproduces the 2026-10-08 trial payload on your board.
- **Your own rebuild** — build from the tracked exports per
  [`building.md`](building.md), then install the built `Image`, DTB, and all
  modules listed by `modules.order` with `scripts/update-sd-boot.sh` or the
  manual mount/copy/depmod procedure above. Record a unique trial
  `LOCALVERSION` and run `python3 scripts/check-a733-build.py <tree>` on the
  host first.

On the board, verify identity before functional claims:

```text
uname -r
sha256sum /boot/Image /boot/dtb/allwinner/sun60i-a733-orangepi-4-pro.dtb
cat /sys/class/watchdog/watchdog0/state
lsusb 2>/dev/null; ls /sys/bus/usb/devices
dmesg | grep -iE 'mmc1|aic8800|sdio|watchdog|usb'
```

Then, as scope requires: normal reboot persistence, Wi-Fi association if
userspace supports it, and the controlled watchdog expiry test from
[`testing.md`](testing.md) (`tools/a733-watchdog-expiry.py --expire --timeout 16`
on the board; sync and back up first, UART retained throughout; fresh boot
ID on UART is the proof, not SSH loss). The OTA guard is next-reset
recovery, not a watchdog — a hung board needs a supervised manual reset.
Do not stress CPUs or change governors/DVFS: that is unvalidated.

## Step 4 — rollback and evidence

Rollback is re-extracting `proven-7.1.3-boot-set.tar` over the root
partition (step 2), rebooting, and re-verifying `uname -r` plus the Image
hash. Do not finish a session on an unverified boot set.

Submit evidence with your PR/issue using the PR template fields:

1. Source revision and candidate Image/DTB SHA-256 (full hashes).
2. Board revision, power/boot media, and which tier was run.
3. Filtered UART milestones (the console tool omits transmitted contents;
   attach the log file for boot sections).
4. Commands run and observed results, including failures.
5. Rollback verification after the trial.

## Tier B — full runtime checks

With an Arch Linux ARM rootfs from the owner workspace copy (continuation
guide, section 3), repeat the trial through the guarded offline OTA flow in
[`testing.md`](testing.md): `--check-only` preflight, then install with
`--rollback-modules` pointing at the extracted proven kit modules, reboot
through the one-shot guard, and run the Wi-Fi healthcheck
(`scripts/a733-wifi-healthcheck.sh`), promotion checks, and watchdog
service verification. Recreating the owner's Arch rootfs from the public
upstream tarball alone is not yet documented end-to-end; treat Tier B as
requiring the owner's rootfs copy until that gap is closed.
