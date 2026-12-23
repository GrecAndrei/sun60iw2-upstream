# Replacing the vendor boot0: survey and reference recording (2026-12-23)

boot0 is the last closed program the CPU runs on this board. It sets up power,
clocks and LPDDR5, then loads the boot package. This record covers what it does and
what an open replacement (U-Boot SPL) needs. **No replacement exists yet and nothing
was written to the card.** All results are from the laptop; the board was off.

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

## Plan

1. SPL for the board in our U-Boot tree. Compare its register writes in the emulator with
   the recording.
2. Start it over USB with `sunxi-fel` and test the RAM.
3. Load TF-A and U-Boot from the card. Install only with the owner's approval, with the
   vendor boot0 kept for recovery.
