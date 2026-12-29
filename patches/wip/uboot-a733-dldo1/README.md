# DLDO1 set to 3.3 V by the posted A733 U-Boot series

Sent by the owner on 2026-12-29 with `send-reply.sh now`, message ID `20261229094728.1023531-1-alex092lap@gmail.com`.

## What is wrong

D'Silva's U-Boot series (ozlabs:533459, and the branch `upstream-v3-core-bringup` at `32a54a0203d` of
`github.com/InfernoEmbedded/u-boot`) sets `CONFIG_AXP_DLDO1_VOLT=3300` for the Orange Pi 4 Pro. DLDO1 is VCC-EFUSE,
a 1.8 V supply. **Do not run that SPL or U-Boot on the board unchanged.**

## Evidence

- Schematic v1.3.2, page "POWER AXP318": DLDO1 1.8 V to VCC-EFUSE.
- Vendor device tree (`vendor-6.6.dts` from the Armbian 26.11 image, sha256 `72fbad69c6b69a88…`): `sid@3006000` has
  `sid-supply` = `dldo1` and `voltage` = 0x708.
- Register 0x34 reads 0x0d (1.8 V) on the running board. The vendor boot0 in the emulator never writes it.
- D'Silva's Linux board file v4 has `vcc-efuse` at 1.8 V; up to v3 it had `vcc-sd` at 3.3 V.
- The posted SPL in `scripts/emulate-a733-spl.py`, PMIC preloaded from the board: `W 34 1c`. Built with a stub
  instead of the RAM training firmware; the supplies are set before the RAM. Not run on the board.

## Safe build for a first run

Branch `test/silva-uboot` (worktree `artifacts/worktrees/uboot-silva`): `v2027.01` main at `901903cd`, the series
ozlabs:533459 with its RAM training patches replaced by v2 (ozlabs:539962, which has Daniel Golle's fixes), and
the two patches here: `0001` repairs my merge of the two build-rule hunks, `0002` leaves DLDO1, DCDC3 and DCDC5 alone.

- SPL: `artifacts/builds/uboot-silva-safe-spl/sunxi-spl.bin`, SHA-256 `c2599a79fa029dff00540303b3f21c9c42d84998c71943f08f67f1471bd7703f`. ARC compiler:
  kernel.org crosstool gcc 15.2.0 in `artifacts/build-tools/arc-gcc`.
- Emulator, PMIC preloaded from the running board: nine supply registers written, none changes its value.
- The emulator does not run the training firmware, and cannot follow their return to USB mode (an `eret` into
  AArch32). On the board the second may fail; a power cycle recovers.
- Not run on the board. Order: the look-only image first (it also shows what the PMIC holds after a cold start),
  then `sunxi-fel spl` with this SPL, and read the RAM size on the serial console. Do not load U-Boot proper with
  it: it looks for the moved SPL header at another address than our `sunxi-fel` uses.

## 2026-12-29: first USB boot, and the RAM setup compared with boot0

The read-only SPL (commit `81453059`, SHA-256 `6d6bdb55…`) ran on the board over USB, after
a cold start without a card. It is the first own first-stage code that ran there. It wrote
nothing to the PMIC. Registers from 0x10:

```
9f 17 17 1e 1e 1e 1e 00 37 64 48 00 00 00 00 00
c1 bc a1 08 1c 17 17 17 1c 0d 0d 0d 07 0d 0d 0d
0d 0d 0d 0d 0d 1c 17 1c 17 14 10 0c 1c 1c 1c 0c
```

DLDO1 (0x34) starts at 1.8 V. DCDC6, DCDC7 and ELDO1, the RAM supplies, start switched off,
so the order in which the SPL switches them on is real. More differences to boot0 follow
from this and from comparing the register writes in the emulator:

| Posted series | boot0 on this board | Local patch |
|---|---|---|
| VDDQ (DCDC6) on before VDD2 (DCDC7, ELDO1) | VDDQ last | 0003, 0004 |
| goes on to the RAM setup after a PMIC error, no read-back | - | 0004: our AXP8191 code |
| address map `0a13001c` = `1f1f1f08`, `0a130004` = `3f17` | `1f1f0808`, `3f18` | 0005 |
| training block 0x1c = 0 | 0x0f | 0005 |
| MR11 13, MR14/15 2e, MR17 06/2e | 1b, 1d, 86/ae | 0005 |
| eight timings one clock shorter | | 0005 |

The address map has one row bit less than this 8 GB board needs. The size comes from MR8, so
the SPL would probably report 8 GB although half of it is an alias. This follows from the
register values; it was not seen on hardware. Byte 0x1c and the MR17 bits suggest that this
board has x8 dies and that the posted values are for x16 dies.

With patches 0003 to 0005 the RAM controller and PHY writes agree with boot0 before the
training, apart from the training program itself and the MBUS divider (480 MHz; Linux uses
600 MHz). Ten PMIC cases in the emulator end as intended.

Build: `artifacts/builds/uboot-silva-our-power-spl/`, SHA-256 `6d7b2c05…`, commit
`05aa076bbe36`. **Not run on the board.** The
training program was only checked for the addresses it names (PHY and its own memory), not
read line by line. No second reviewer has looked at the combination.

### Independent review

A second reviewer looked for reasons not to run that build. Verdict: run after fixes. It
found no path to a wrong supply voltage. Its two required fixes are in patch 0006:

- The posted code writes `07010310`, `07010314` and the same offsets at `0741xxxx` ("DMC
  clock setup"). boot0 never does. On H616 and A523, PRCM offset 0x310 is the resistor
  calibration. Removed.
- boot0 writes `02000040` = `01155550` (pad voltage detection), the posted code does not.
  Added. The older boot0 traces were recorded with another chip revision and hid this.

Patch 0006 also takes the MBUS divider and the 10 ms isolation delay from boot0 and drops the
writes to the bus clock gates `020025c0`, `020025e0` and `020025e4`. Outside the RAM block,
the SPL now writes nothing that differs from boot0 except two registers for the serial
port (`02000130`, `02002538`).

Open points of the review:

- `pmu/pmu_eye.c:652` divides a value that can be negative as unsigned. In the reviewer's
  simulation this made the training fail. Left as posted; not confirmed on hardware.
- `pmu/pmu_eye.c:3109` turns an argument of 1 into the address 0x20000, outside the 64 KiB
  code memory. It only reads.
- The training program was not read in full, and the electrical meaning of its settings was
  only compared with boot0.
- If the PMIC stops answering, the SPL cannot switch off; someone has to pull the plug.
- That `0x55` bit 7 removes the voltages is still not confirmed on the board.

**Build to use:** `artifacts/builds/uboot-silva-reviewed-spl/`, SHA-256 `953b3ef0…`, commit
`89f511e41b11`. The reviewer has not seen patch 0006. The builds
`uboot-silva-safe-spl`, `-order-spl` and `-our-power-spl` are not to be used.

## 2026-12-29: first RAM training on the board

The reviewed build ran once, over USB after a cold start:

```
PMIC: DCDC2 800 mV DCDC7 1080 mV ELDO1 1075 mV DCDC6 560 mV
DRAM: 10240 MiB
Trying to boot from FEL
```

The supply setup passed its own read-back, the training succeeded with two ranks (controllers
in normal mode, `0a110014` and `0a510014` = 1), and the return to USB worked (`sunxi-fel`
exit 0). Six random blocks of 256 KiB between 0x40000000 and 0xfff3ffff, written and read
over USB, came back unchanged. That is a small sample: **RAM above 4 GiB, aliasing, long
tests and repeated cold starts are not tested.**

The size is wrong: the board has 8 GB. MR8, read six times with the same result:

| | channel 0 | channel 1 |
|---|---|---|
| rank 0 | `5450` | `5450` |
| rank 1 | `5050` | `5050` |

Each byte is one x8 die. 0x50 is 8 Gbit, 0x54 is 12 Gbit; MR5 is 0x13 everywhere.
`mctl_read_mr()` only looks at the upper byte, so it counts rank 0 as 3 GiB. The smaller of
the two bytes gives 4 x 2 GiB = 8 GiB, which is what boot0 uses. Why one die reports 12 Gbit
is not known. Log: `artifacts/captures/fel-20261229/first-training.log`.

Patch 0007 uses the smaller byte. Patch 0008 adds a RAM test over all 8 GB (a sample, or
every byte twice). In the emulator it reports 8192 MiB, passes with good RAM, and finds a
stuck word and address lines 30 and 32 without effect; the full variant was only built.
Builds: `artifacts/builds/uboot-silva-ramtest-{sparse,full}/`, commit `dc44482dd9e7`.

### RAM test on the board, 2026-12-29

- Sample test: 14 starts out of 16 passed, each with 8192 MiB and 0 errors (about 0.73 s).
- Full test, one run, about 13 minutes: every byte of the 8 GB written and read back, then again
  inverted, 0 errors. After it `sunxi-fel` returned exit 2; the likely reason is its USB timeout
  during the long run, not checked.
- Two starts froze before the first serial line, see below.
- RAM with caches on, and Linux on RAM trained this way: see the Linux section below. Heat is not tested.

The watchdog (0x02050000, layout of the A523) restarts a frozen SPL back into USB mode.
Log: `artifacts/captures/fel-20261229/ram-test.log`.

### The freeze at the start

Ten power-ons with the sample test: 9 passed (8192 MiB, 0 errors), 1 froze. The watchdog
brought that one back, and its SRAM showed that the 32-bit part had stored the FEL state while
the 64-bit stack was still power-on noise. So it hung in the switch to AArch64: the RMR reset
needs the core in WFI, and a pending interrupt (the boot ROM leaves USB interrupts on) prevents that.

Patch 0009 clears ICC_IGRPEN1 before the switch. Test on the board with builds that wait before
the switch and return to FEL before the PMIC is touched: without the fix 3 of 3 froze, with it
5 of 5 started. The RAM-test build with the fix has the same PMIC writes in the emulator, and
passed 10 of 10 watchdog restarts on the board (logs `fix1-*`). Few power-ons were made with it. Builds: `artifacts/builds/uboot-start-{oldslow,newslow,ramfix}/`.
Logs: `artifacts/captures/fel-20261229/{cold1,t1old,t1new}-*`.

The second mail (RAM training result, size, freeze, settings) is in `mail-ram/`. The owner sent it on
2026-12-29, Message-ID `20261229121515.1322604-1-alex092lap@gmail.com`.

### Linux without vendor boot code, 2026-12-29

The chain: boot ROM (USB) -> this SPL -> open TF-A -> mainline U-Boot -> Linux
`7.4.0-a733-v74-00212-gbcc7cfb66ddb`, all loaded into RAM over USB. Image sha256
`d3fac94d3dcf4d56065aa9d30cffc28c5c8feffda3c105744671ea8c7fc50011`, SPL sha256
`897a44eb0201ed6435962df2fd046137077aa88dfde714190769851b41ceb799`. The device tree is
the installed one with PMIC, PCIe, MMC, GPU, NPU and remote processors disabled.

- Without patch 0010 Linux found 8 cores and 8 GB, then hung at 1.79 s, one run.
- With patch 0010 it booted to a shell, one run. The patch starts the PLL of the Cortex-A76 cluster the way
  boot0 does (same N; Linux reports 520 MHz). Linux moves these cores to that PLL, but only sets bit 31, which gave
  no lock when tried over USB. The runs also differ in `initcall_debug`, a compressed kernel and
  an init that feeds the watchdog, so the PLL is the likely cause of the hang, not a proven one.
- RAM test with caches on, 8 cores at once, 927 MiB each, 40 rounds in 102 s: 0 errors.
  Sensors read 58 to 62 degrees C after it.
- Not tested: PMIC control from Linux, SSD, SD card, USB, network and display on this chain,
  higher CPU clocks, long uptime, and repeated starts.

Log: `artifacts/captures/fel-20261229/linux-boot-ok.log`, sha256 `cf9d8f85eaeca50ab00908139bbf2351c47142a1cf5b504e7769104e9a41e9bd`.
Build: `artifacts/builds/uboot-start-linux/`. Script: `artifacts/tmp/cleanup/linuxfel/boot-linux.py`.

### The installed system on this chain, 2026-12-29

`artifacts/tmp/cleanup/linuxfel/boot-ssd.py` uses the same SPL with the unchanged installed device tree (PMIC and
PCIe on) and continues with the system on the SSD. No SD card is needed.

State of the PMIC when the first stage is done, in the emulator, start values as read from the board after a cold start:

- Cold: boot0 and this SPL end with the same values in all registers, except bit 7 of 0x19 and 0x1a (voltage ramp of DCDC8
  and DCDC9), which only boot0 sets. The device tree has neither supply, so Linux does not change them.
- After Linux ran with the CPU supplies at 1050 mV and the GPU at 960 mV, with the GPU supply on or off: same end state.
- With a CPU supply at 1190 mV, above the CPU table, this SPL refuses and switches the board off, as intended.

So Linux starts from the state it has at every normal boot. From the device tree and the driver it should then only switch on
BLDO4 (1.8 V, audio) and DC1SW1 (3.3 V, Ethernet PHY); the other listed supplies are on with the right value. The first run has
`cpufreq.off=1` and no GPU driver, so CPU and GPU voltages stay at 800 mV. The start program compares the supplies that Linux
lists with the expected values before it mounts the SSD.

Result, one run: 16 of 16 supplies right, login after 25 s of kernel time, SSD root (ext4, 2 GB read at 560 MB/s), SSH over
Wi-Fi, 8 cores, 7.9 GB. After 3 minutes the same voltages, 48 to 50 degrees C. Log:
`artifacts/captures/fel-20261229/ssd-boot-ok.log`, sha256 `b9f3a485a29f10778e35027113612059e049cd96b6d009672aac72be2eef7e56`.

- Bluetooth: all four resets timed out; reloading `hci_aic8800` brought it up. Normal boots show one or two of these
  timeouts, so it may not come from this chain. Open.
- `systemd-sysctl` failed because `kernel.sched_energy_aware` needs cpufreq, which was off.
- Not tested: CPU and GPU voltage scaling, display, Ethernet, sleep, SD card, long uptime, repeated starts.
- The Linux run before this one ended after about 15 minutes because the owner unplugged the board.

### Full speed on this chain, 2026-12-29

One boot with CPU speed control and the GPU driver on (`boot-full.py`): 16 of 16 supplies right, login.

- 8 cores under load for 60 s: up to 1.80 GHz (A55) and 1.99 GHz (A76), at most 1050 mV, RAM supplies unchanged at the start
  of the test. The hottest sensor reached 92 degrees C, and the thermal control lowered the clocks.
- Ethernet: 1 GB each way over SSH, same checksum, 900 Mbit/s to the board and 803 Mbit/s from it, no interface errors.
- HDMI: 1080p60 H.264 with 1443 frames shown and none dropped, with sound; the owner saw and heard it.
- GPU: the desktop runs on it and `vkgears` ran for 16 s. `es2gears_wayland` and `eglgears_wayland` crash; the first one also did on
  2026-12-27 with boot0.
- libvpx VP9 files: 275 of 303 have the right checksum. 26 of the 28 failures change the picture size within the file, the other two are
  `size-18x66` and `svc_1280x720_3`. Not compared with a normal boot yet, cause open. Results: `artifacts/captures/fel-20261229/vp9-vectors.txt`.
- Bluetooth came up by itself after one timeout.
- Second boot the same day (clean reboot into FEL, same files): 16 of 16 supplies right, login, no failed services,
  Bluetooth up after one retry.
- That boot was then watched for an hour (170 checks over SSH): the listed supplies stayed within their values and limits,
  hottest sensor 81 degrees C, no kernel errors of the kinds checked, no restart, and a RAM test on all cores (3 rounds,
  every tenth check) found nothing. The load was only that RAM test. Log: `artifacts/captures/fel-20261229/soak.log`,
  sha256 `ce8cf71f8184b56b8c3b0419737bfb4fcc7391f56cbdfb59d2a302e06bb19ff3`.
- Not tested: sleep, SD card, starting without a laptop.

Log: `artifacts/captures/fel-20261229/full-speed-boot.log`, sha256 `6d924e8fbaaa01c05880da581882df6820a4cdaf66f1988023b93612d1da7f10`.

## Card image for this chain, 2026-12-29 (written to the owner's card, first start worked)

`artifacts/builds/uboot-open-card/card-from-sector-16.bin`, 805888 bytes, sha256 `b0f4aad16019712de582c3371a345d16f7b20e4a0a86dc8d6dbc71af5500a8e3`:

- first stage: commit `e1ed7416cc16` as above, built with `CONFIG_SPL_ATF=y` and without `CONFIG_SPL_FIT_IMAGE_TINY`
  (`artifacts/builds/uboot-start-card/`), sha256 `c40f39e73efc1da88b7bffc307295e5245698b82fba365e65d2f6bfbdc4e93ff`;
- a FIT at card sector 240 with the TF-A used in the USB boots (load 0x48001000), the U-Boot that is installed on the card
  (`f70ae73b`, RAM size set to 8 GiB) and that U-Boot's own device tree. Without a device tree in the FIT the loader passed
  an uninitialised pointer on to TF-A.

In the emulator the card boot reaches the U-Boot prompt (8 GiB). From three PMIC states the first stage makes the same
PMIC writes as the build used over USB. The emulator does not show how the board's SD controller and boot ROM behave.

`card.py check|write|restore /dev/sdX` in the same folder changes only sectors 16..1589 (vendor boot0 in 16..495, the rest
empty), refuses anything but the owner's card with those sectors as in the backup, and reads back. Rehearsed on a copy of
the backup: after `restore` it is identical again. The vendor packages at sectors 24576 and 32800 stay but are no longer
used. If the card does not boot: take it out (the boot ROM then offers USB) and run `restore`.

Written with the owner's OK the same day, read back, partition table unchanged. **First start from the card worked**, one
cold start: first stage (8192 MiB, RAM sample test ok, `Trying to boot from MMC1`), TF-A, U-Boot, `boot.scr`, Linux with the
root on the SSD, login 32 s after the first line. No failed services, `hci0` present, RAM supplies at their values, 56 degrees C,
no SError, call trace or ext4 error in `dmesg`. Not tested: restart from Linux, shutdown and start, sleep. Log:
`artifacts/captures/fel-20261229/card-boot.log`, sha256 `56f26fc3df21364821bb69a8f42cdead513804b1cdea0ea481c4d7b67b43a86d`.

**Restart from Linux** (`systemctl reboot`, once) worked too: same first-stage lines, login 32 s after the banner, no failed
services, `hci0` present, RAM supplies unchanged, 62 degrees C. Not tested: shutdown and start, sleep. Log:
`artifacts/captures/fel-20261229/card-restart.log`, sha256 `c2e9d0d57eac6470044e1a2b2cc8bceb40ff3ae250933066a065010898fd6968`.

`0011` (same day, **not on the card, not run on the board**): a full RAM test once, when register 0x07090110 of the RTC
holds `0x4d454d54`; the number of errors goes to 0x07090114 as `0xa733nnnn`. The setup screen sets the request and shows
the result (`wip/a733-bios`). In the emulator the first stage clears the request, starts the full test and makes the same
PMIC writes as before. All eight registers from 0x07090100 read zero on the running board.
