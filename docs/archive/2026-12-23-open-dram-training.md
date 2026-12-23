# Starting the A733 RAM without the closed training program (2026-12-23)

The DDR PHY has its own small processor (ARCv2 EM). Boot0 loads a proprietary 64 KB
program into it, which starts the LPDDR5 chips and searches the signal timings. This record
is about replacing it. **Nothing here has run on hardware yet**; the board was off.

## How it was studied

The program (code 64 KB, from boot0 `a2322351...`, see the
[boot0 record](2026-12-23-boot0-replacement-survey.md)) runs in a simulator on the laptop:
its instructions are translated to C by a script, and a model of the PHY answers it. The
program then reports the correct data rate (3600 MT/s) and mode registers and ends with
"passed". The signal quality in the model is made up, so the timings it finds are too.

From the outside we recorded what it does to the PHY registers, and which registers react
when a property of the modelled hardware changes. The simulator and everything derived from
the program stay local in `artifacts/re/pmu-emu/`. No code of the program, and nothing from
Armbian's decompiled version, was used for ours.

## What the program does

1. Calibrates impedance, PLL and delay lines.
2. Starts the RAM as JESD209-5 describes: reset 200 us, wait 2 ms, mode registers at half
   the command speed, ZQ latch.
3. Searches the timings.
4. Measures the two oscillators in the RAM (MR35/36, MR38/39) and stores `0x80000 / count`
   as the reference for the later periodic retraining.
5. Writes the final mode registers at full speed and leaves the RAM in self refresh.

Only step 3 needs a search. In 36 runs with random properties that passed, only these
settings depended on the search:

| Setting | PHY registers | Per |
|---|---|---|
| read data delay | `0x1bl10`-`0x1bl13` | line and rank |
| write data delay | `0x1bl26`, `0x1bl27` | line and rank |
| write clock delay | `0x1b02a`, `0x1b02b` | byte and rank |
| receiver reference voltage | `0x1bl4e`, `0x1bl4f` | line |
| command delay | `0x3cl01` | command line |
| RAM reference voltages (MR14, MR15) | data memory `0xb72`-`0xb79` | rank |
| extra clocks when the direction or rank changes | data memory `0x26`, `0x41` | |

`b` is the byte, `l` the line, `c` the channel. None of these changed when the delay lines
of the model became faster or slower: the PHY stores them as a fraction of the clock and
converts them with its own measurement at each start. This is why a stored table can work
at other temperatures. TF-A does the same for the STM32MP2 with a PHY of this family: it
restores saved results after standby (`drivers/st/ddr/phy`).

## Our code

`dram_sun60i_a733_phy.c` in U-Boot (patch 0024, `CONFIG_DRAM_SUN60I_A733_TUNED`) does steps
1, 2, 4 and 5 from the CPU and loads a table for step 3. The SPL then contains no
proprietary code and shrinks from 111 to 52 KB.

Compared with the closed program for the same modelled hardware, with a different value for
each rank, channel and byte where possible:

| Check | Result |
|---|---|
| PHY registers after the setup | 2621 same; the other 129 are writes to lines 1-8 of registers that exist once per byte, and to a fifth byte |
| Command sequences to the RAM | 65 of 65 in the same order; 4 use the tuned voltages from the start, 4 also write MR31-MR34, which the training leaves changed |
| Controller and clock registers | 379 writes, all same |
| SPL to U-Boot prompt in the emulator | works |
| Broken RAM, 22 cases | all found |
| Build with the closed program | still same as boot0 with four sets of results |

The comparison found two mistakes in our code (MR41 and MR46 left out at first, a clock
left on), both corrected.

What this cannot show: whether the RAM is stable, whether the delays between the steps are
long enough when the CPU does them, and whether the real PHY has tuned settings that the
model does not. The capture tool looks for the last one.

## Next steps

1. Capture the real timings. This needs no change to the card: stop the normal boot at the
   U-Boot prompt, enter the output of `scripts/capture-a733-dram-tuning.py commands`, and
   convert the log. The commands only read, apart from two PHY access registers that are
   put back. U-Boot runs from this RAM while it reads, so the board may hang and need a
   power cycle. Do it a few times, cold and warm, to see how much the timings vary.
   The tool refuses the log if a register that should be fixed has another value.
2. Start the SPL with that table from a spare SD card and run `mtest`.
3. If the margins turn out small, add a short search around the stored timings.

A table belongs to one board layout and RAM type. Whether it also fits other boards of the
same type is unknown until a second board is measured.
