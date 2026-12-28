# The U-Boot setup screen, 2026-12-28

A "BIOS" for the Orange Pi 4 Pro: the `setup` command of U-Boot, opened with
Esc at the countdown, on HDMI (1920x1080) and on the serial console. It lives
on branch `wip/a733-bios` of the U-Boot tree, on top of the mainline port. It
has only been started from RAM so far. **The U-Boot on the SD card is
unchanged.**

## What it has

| Page | Content |
|---|---|
| System | clock chip, time zone, PLLs, 48 clock gates, caches, CPU features |
| Boot | four boot places in any order, UEFI/legacy/both, Linux start options, the BOOT-SEL table of the boot ROM, all boot places with their state |
| CPU, Memory, Devices, Debug | 50 options for Linux, through the command line and the device tree |
| Storage | SD card with all raw areas, SPI flash, eMMC socket, speed and content checks |
| Network | link, PHY registers, DHCP, ping, time from the internet, network boot |
| Monitor | graph of 5 temperature sensors or 8 analog inputs; lines, time span, rate and scale can be chosen |
| Board | picture of both sides, live state of 25 parts, mode and level of the header pins |
| Tools, Exit | memory test, profiles, start from one place once, serial upload, USB recovery |

The settings are two copies with a checksum in raw sectors 16384 and 16400, in
the gap before the first partition. Profiles are in the four sectors after each.
Nothing raises a clock, a voltage or a temperature limit, and nothing talks to
the power chip.

## Drivers that came with it

- Ethernet: GMAC210 glue for `dwc_eth_qos`. The PHY needs 25 MHz from the SoC
  and up to 7 s for its link, U-Boot gave up after 4.
- ADC: `sun20i-gpadc`, polled. BOOT-SEL reads 1799 mV: SD card, then UFS.
- SPI flash XM25QU128C (16 MiB, empty), HYM8563 clock, eMMC socket (empty).

## Tested on the board

- All pages, with pictures taken from the running board (F12 sends them to a
  TFTP server).
- 1 Gbit/s link, DHCP, ping, a 20 MiB download with the right checksum.
- Linux 7.4 started over PXE from the menu, with the root on the SD card.
- Flash, clock, ADC and the empty eMMC socket.

In the emulator: saving, a taken sector, a damaged copy, values out of range,
profiles, and five boot orders and modes.

## Not good yet

- **A start with about 40 options changed at once hung Linux after some 20
  seconds:** the kernel still answered interrupts, but nothing read from the SD
  card or Wi-Fi any more. Which option does it is being looked for.
- The supplies of the Ethernet PHY (DC1SW1 and DC1SW2) were on because Linux had
  run before. After a cold start this is not known.
- USB recovery through the RTC flag `0x5aa5a55a` was never tried.
- Never saved to the real card.
- No Wi-Fi, no NVMe, and no USB in the blue socket.
