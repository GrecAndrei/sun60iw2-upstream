# The system runs from the NVMe drive (2026-12-28)

Kernel `7.4.0-a733-v74-00198-ge23e4f0ebd30` (Image SHA256
`175f900723413a836fa43ac58150824a67dbacefecb2c176eb1a0044433f42fc`) was installed with `deploy-a733-ota.sh` and
promoted. The root file system is on the Lite-On 256 GB drive (`c2880d30-71d0-41e0-9ff4-61f2e506d1ab`, label `a733-ssd`).

## How it starts

U-Boot has no NVMe driver, so it loads kernel, DTB and `boot.scr` from the card as before. The kernel mounts the card
and runs `/usr/local/sbin/a733-ssd-root` (`scripts/a733-ssd-root.sh`), which checks and mounts the drive, makes it the
root and keeps the card at `/mnt/card`. `/boot` is the card's `/boot`.

It continues with the old system on the card when

- the drive is missing, has another UUID, or fails `e2fsck -p`
- the drive's system did not reach `a733-ssd-root-ok.service` twice (counter `/boot/a733-ssd-tries`; delete it to try again)
- `/boot/a733-use-card` exists or the command line has `a733.root=card`

To go back for good, restore `/boot/boot.cmd.bak-before-ssd-20261228` and `/boot/boot.scr.bak-before-ssd-20261228`.
The system on the card is a copy from this day and is not kept up to date. `deploy-a733-ota.sh` identifies the board
by the card behind `/boot` and also puts the modules on the card; it has not been run from the drive's system yet.

## Checks

| Check | Result |
|---|---|
| Copy | same files, contents of `/etc`, `/usr/bin`, systemd, firmware and current modules compared; only `/etc/fstab` differs |
| Start-up script | 12 cases with faked commands, on the host |
| Start from the drive, from the card (`a733-use-card`), from the drive again | works, no failed units, no journal recovery |
| s2idle with the root on the drive | 1 of 1 |
| Python with modules, cold cache | 446 ms, card 1394 ms |
| `ffmpeg -version`, cold cache | 390 ms, card 2062 ms |
| 3000 small files | 672 ms, card 2119 ms |
| up to 60 big files | 2.9 s, card 18.4 s |
| Time to `multi-user.target` | 17.6 s, card 20.6 s; most of it is the wait for the network |

Console `artifacts/logs/uart/a733-uart-ssdroot-20261228T161843Z.log`.

## SPI flash

Adding the DMA lines from Brunet's series 1247172 (request 23) to `spi0` made the probe fail with a timeout at
224 bytes, while it works without them on our kernel. The change was dropped. The occasional timeout when the whole flash is read has another,
unknown cause.
