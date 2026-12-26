# Replacing the vendor boot0: survey and reference recording (2026-12-23)

boot0 is the last closed program the CPU runs on this board. It sets up power,
clocks and LPDDR5, then loads the boot package. This record covers what it does and
what an open replacement (U-Boot SPL) needs. **An SPL now exists and passes in the
emulator (see [below](#our-spl)). It has not run on the board, and nothing was written to
the card.** All results are from the laptop; the board was off.

## Reference recording

`scripts/emulate-a733-boot0.py` runs the boot0 of the card (commit `a2322351`, 245760
bytes, sha256 `49bfb4186f13c9642841fd4b7246c6de2d3575341546c877a9d0d6c8b84f4a1c`) in
Unicorn and logs its register accesses. The peripherals are models, and the training
processor always reports success, so this proves the sequence, not working RAM.

With the board ID voltage at 0x580 the emulated UART text agrees with the real board
(`a733-uart-4k-deploy-20261223.raw`): `select dram para2`, 560 mV, 1800 MHz, type 9,
four trainings with result 7 in the order 1200, 800, 400, 1800 MHz, 8192 MB,
`para1 = a10a, para2 = 20001001, dram_tpr13 = 65`. SD card access is not modelled.
Status bits the code waits for are modelled exactly; in the RAM setup no value is
guessed any more (guessed values carry `GUESS` in the trace, all are in the SD part).

With `CARD=` the emulator replaces the card driver by reads from a card image, and boot0
runs through to `Jump to ATF`. After the RAM setup it only writes nine bus priority
registers (0x0202446c, 0x0202466c, 0x02023a14, 0x02023c14, 0x02023e14, 0x02024014,
0x02024214, 0x0202200c, 0x0202220c) and the SD pins, then enters BL31 through
0x08001004 and an RMR reset.

Clearing bit 2 of `dram_tpr13` (image offset 0x46c, 0x65 to 0x61) makes boot0 use its
own path for a single frequency: one training at 1800 MHz, same size and parameters.
This is the reference for the SPL, which has no use for frequency scaling.

| Written to | Writes |
|---|---|
| Training processor, code | 32768 |
| Training processor, data | 131072 |
| DDR PHY | 13496 |
| RAM controller | 827 |
| Clocks, power, pins, bus, SD | 207 |

boot0 changes few PMIC registers (0x10, 0x13-0x1a, 0x22, 0x3a).

## The training firmware

The DDR PHY (Synopsys DesignWare) holds an ARC processor that calibrates the RAM. boot0
copies a program for it from offset `0x27cfe` (LPDDR5, 64160 bytes, the same one for all
four frequencies). Its initial data (1334 bytes from offset `0x277c8`) lies before it. A second one near `0x194ac` is presumably for LPDDR4. This program is
closed and belongs to the PHY vendor. An open SPL still has to load it, as mainline
U-Boot does on the i.MX8M.

## Existing work by others

Armbian (`patch/u-boot/v2026.07-sun60iw2-edge`, revision `2ad060b831c1`) carries an SPL
RAM driver by Alastair D'Silva, reported to work on the 6 GB Radxa Cubie A7A.

- Its register tables have 842 entries. All addresses occur in our recording, 812 with
  the same value. Among the 30 others are address map and lane settings, so it must not
  be used unchanged on the 8 GB board. It trains one frequency only.
- It sets nearly every PMIC rail, unlike boot0.
- Its "clean C" training firmware (`lpddr5_pmu_train.c`, 13963 lines) is a decompilation:
  216 functions are marked "Derived from vendor PMU code at address ...", and
  `build_pmu_fw.py` says "Compiles decompiled C training firmware". The GPL tag on it
  does not settle the rights. It is not used here.

`sunxi-fel` support for the A733 (linux-sunxi/sunxi-tools pull request 258) can start an
SPL over USB, so a first test needs no change to the card.

## Our SPL

U-Boot branch `wip/a733-spl`, patches 0020-0027 in `bootloader/patches/mainline-u-boot/`
(all 25 apply to `901903cd` and give the tree of the branch), configuration
`orangepi_4_pro_spl_defconfig`. The driver is our own, written from the recording; no code
from the projects above is in it. The training program is not in U-Boot or in this
repository: `scripts/extract-a733-training-fw.py` takes it from the owner's boot0 and
`CONFIG_DRAM_SUN60I_A733_TRAINING_FW` names the file. Patch 0024 makes that program
unnecessary at boot, see [the RAM start without it](2026-12-23-open-dram-training.md).

Results in the emulator, against boot0 with a single frequency:

| Check | Result |
|---|---|
| RAM clocks, controllers and PHY: 70320 registers | same values when the training starts and at the end |
| Order of the PLL, clock, reset, DFI and refresh steps | same |
| Three more sets of invented training results | same timings as boot0 |
| PMIC | same final values |
| Damaged traces (wrong value, missing write, swapped order) | all three reported |
| Training fails, never answers, controller hangs | SPL reports it and stops |
| Broken RAM: 13 of the address lines, 6 data bits in one word, 3 more places | all found, with address and bits |
| Board ID voltage | same limits as boot0 (raw 1127-1612); other boards and a silent ADC are refused |
| Card driver on a model of the SD controller | card set up at 4 bit, 50 MHz; TF-A and U-Boot equal the built files |
| The whole chain at EL3 | SPL, TF-A 2.13, U-Boot up to its prompt; 8 GiB, watchdog, card and `mtest` work |

`compare-a733-dram-traces.py` does not compare delays, reads, or the number of times a
step is repeated. The model always reports a good training and has no real RAM, so none of
this shows that the RAM works.

The fault tests found two mistakes, both corrected: the first test pattern never set the
lowest three data bits, and the small `printf` of the SPL could not print the bad bits.

In the emulator the interrupt controller's CPU registers do nothing, the value of
PLL_PERIPH0 is derived from the rates Linux shows, and time is not realistic.

Known differences from boot0: one frequency instead of four; no write to the RTC register
0x07090000; one pull-up fewer on the console pins. Only the 8 GB Orange Pi 4 Pro is
supported; boot0 has four sets of RAM settings, chosen by the board ID voltage, and all
UART logs of this board show the set used here (`select dram para2`).

`sunxi-fel` needs an entry for the A733 in `soc_info.c`; the values of pull request 258
fit the current sources by hand. The tool is built but has not talked to the board.

Later: the USB boot was [rehearsed in the emulator](2026-12-26-usb-boot-rehearsal.md), which
found faults in the SPL, in `sunxi-fel` and in U-Boot proper, and changed those addresses.

## Supply voltages

A wrong voltage can damage the board, so patches 0025 and 0027 make the SPL strict about
the AXP8191. Before the first write it checks the chip ID, that the normal register page is
selected (0xff is 0), and that the supplies it leaves as they are (DCDC3, DCDC4, DCDC5) are
within the limits of the CPUs and the GPU. It reads every register twice and every written
register back, and compares all supply registers (0x10-0x3f) at the end. If anything
differs, it switches the board off, keeps trying, and asks to remove the power if the board
stays on. Voltages outside narrow limits do not build.

| Supply | Set to | Allowed | Evidence for the value |
|---|---|---|---|
| DCDC2 | 800 mV | 750-850 | boot0 in the emulator; read from the PMIC on the board |
| DCDC7 | 1080 mV | 1010-1120 | boot0 in the emulator |
| ELDO1 | 1075 mV | 1050-1100 | boot0 in the emulator |
| DCDC6 | 560 mV | 470-570 | boot0 in the emulator; `DRAM_VCC set to 560 mv` in 336 recorded boots |
| DCDC4 | not changed, only enabled | up to 960 | boot0 in the emulator; limit from the GPU supply in our device tree |
| DCDC3, DCDC5 | not changed | up to 1050 | highest CPU operating point in our device tree |

The conversion between voltage and register value agrees with our Linux driver. The changes
to the PMIC are those of boot0, in the same order, except that DCDC8 and DCDC9 stay
untouched: boot0 only sets their ramp bit. For eMMC boot, boot0 uses 840 mV for DCDC2; the
SPL always uses 800 mV.

A separate review, which derived the values from boot0 on its own, found these mistakes,
now fixed:

- The switch-off was tried once, on the bus that had just failed, without a check.
- The CPU PLLs were set for a 24 MHz crystal. The board has 26 MHz (`0x07090160` reads
  `983fb0f7`), so the CPUs would have run at 1092 instead of 1014 MHz.
- The automatic pad voltage detection (`0x02000040`) of this chip revision was missing.
- The emulator hid both, because it answered with zeros for the revision and the crystal.
- The first version of the bus recovery sent clock pulses with the data line high. That
  completes a write that broke off, with ones: the highest voltage. It now pulses only
  while the PMIC holds the data line low, and ends the transfer with START and STOP.

One case remains that software cannot avoid: if exactly seven bits had arrived and the
clock line was left low, releasing it completes the byte. The voltage is then one step
(10 mV) off, at most three if the seventh bit was wrong too, and the switch-off follows.

63 PMIC cases in the emulator end as intended: misreads, values that do not change, other
registers that change, writes that break off, a stuck or dead bus, a wrong chip. With the
recovery mistake put back on purpose, the test shows the completed write. The registers
only show what was requested; the SPL cannot measure the real voltage. **This code has not
run on the board.** Not confirmed there: 1080 mV for DCDC7, 1075 mV for ELDO1, and that
`0x55` bit 7 really removes the voltages.

## Plan

1. Done: SPL for the board, compared with the recording in the emulator.
2. Read the PMIC during a normal start, without changing it: DCDC7 has to be `ba` in
   register 18, ELDO1 `17` in register 3a.
3. From a spare SD card, first an SPL with `CONFIG_AXP8191_READ_ONLY=y`, after a cold start
   and with someone at the power supply. It shows the registers and stops; it writes
   nothing to the PMIC. Compare chip ID, page, DCDC3-5, chip revision and crystal.
4. Then the normal SPL from the spare card, and test the RAM; the normal card stays as it is.
   Image: `u-boot-sunxi-with-spl.bin` at sector 16. At the U-Boot prompt, which an
   empty card leads to:

   ```
   mtest 49000000 fa000000 0 1
   mtest 100000000 23fff0000 0 1
   ```

   These ranges leave out TF-A and U-Boot itself. USB (`sunxi-fel`) is second choice:
   USB0, which the boot ROM uses, goes to the blue USB-A socket according to the
   [schematic notes](2026-10-09-usb-host-investigation.md), not to the USB-C socket. It
   would need an A-to-A cable, where both sides can supply 5 V.
5. Load TF-A and U-Boot from the card. Install only with the owner's approval, with the
   vendor boot0 kept for recovery.
