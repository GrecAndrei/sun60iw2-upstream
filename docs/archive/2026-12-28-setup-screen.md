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
- The whole SPI flash reads as empty, at 1.4 MB/s. The 5120 MiB of memory above
  4 GiB pass the test in 16 s. One core writes 8064 MB/s and reads 2424 MB/s.

- Linux started with changed settings, nothing saved: the CPU, memory, device
  and debug options in four groups. The command line and the device tree had
  what was chosen, and Linux was still answering after 45 s. The same with 48
  options at once. In that run `systemd-sysctl` failed, probably because the
  system sets IPv6 values while IPv6 is off.
- The root file system on a USB partition that does not exist: Linux waits for
  it, and the board restarts by itself after a minute
  (`watchdog.open_timeout=60`). Before that limit it waited forever and needed
  the reset key.

Sending many keys at once over the serial port loses some, because the port
keeps only 64 characters while the screen is drawn. This once selected the USB
root by accident and looked like a hang.

Power off and USB recovery ask for a second Enter within five seconds. A test
script came one Enter away from USB recovery, because it relied on where the
selection had been before. It now reads the selected line first.

In the emulator: these questions, saving, a taken sector, a damaged copy, values out of range,
profiles, and five boot orders and modes.

## Not good yet

- The supplies of the Ethernet PHY (DC1SW1 and DC1SW2) were on because Linux had
  run before. After a cold start this is not known.
- USB recovery through the RTC flag `0x5aa5a55a` was never tried.
- Never saved to the real card. Power off, the EFI entries, the start over the
  serial port and the time from the internet were not tried on the board.
- No Wi-Fi, no NVMe, and no USB in the blue socket.

## 2026-12-29: after the open boot chain went on the card

- New page "Firmware": the first stage, TF-A, U-Boot and its device tree read back from the SD card with their checksums
  and versions; EL, PSCI and SMCCC versions; result of the last full RAM test.
- "Restart and test all RAM": the first stage does it (`patches/wip/uboot-a733-dldo1/`, patch 0011), which has to be on
  the card for it to work.
- "USB recovery (FEL)" removed. It set a flag that the vendor boot0 looked at, and boot0 is no longer on the card. The
  boot ROM still offers USB without a card.
- Tested in the emulator only, including a card image with the installed boot chain. Not run on the board yet.


Later that day the new page ran on the board from RAM. Added: "Keyboard over the network" on the Network page (netconsole,
UDP port 6666; without an address the board takes 10.77.33.2 and listens to 10.77.33.1). Tested on the board: keys sent
from the laptop over the cable moved the cursor. The first try flooded the screen with "ipaddr not set": `env_set()` does
not run the `ipaddr` callback, so the address is now set as a typed command.

Then a pass on ease of use, nothing removed: named groups in the long lists, all choices of the selected setting with its
default, "Enter" behind actions, a footer for the selected kind of line, and "not saved" kept in the tab bar. Checked
page by page in the emulator; loaded on the board from RAM.
