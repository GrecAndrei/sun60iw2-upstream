# Thermal sensors of the A733 for upstream Linux

**Ran on the board on 2026-12-28. Open: the names of sensors 0 and 3, and 7.5-rc1.**

Three patches on kernel branch `wip/ths-a733` (tip `28ed80d06d6c`), on top of next-20261218 and
Mikhail Kalashnikov's A523 series v7 (Patchwork series 1231874). Nobody else has posted sensor
support for the A733 as far as the Patchwork search on 2026-12-28 shows.

| Check | Result |
|---|---|
| Conversion formula against the vendor's driver, all 4096 readings | same |
| Calibration against the vendor's driver, 3 million fuse patterns, with address and undefined behaviour checks | same |
| Order of the sensors against the device tree in the vendor's image | same |
| `dt_binding_check`, `CHECK_DTBS` | nothing new; one older complaint about the pin controller |
| `checkpatch.pl --strict` | only the missing sign-off |
| The real driver in an emulator, with made-up registers and fuses in memory | reads the fuses, writes the expected calibration, all five temperatures right; no interrupt there |
| Interrupt number | 39, found on the board on 2026-12-28 (below) |
| Run on the board | five sensors, 44 to 54 degrees, interrupt counts up; [record](../../../docs/archive/2026-12-28-sensor-and-dram-readout.md) |
| Do sensors 0 and 3 belong to the cores that they are named after | **no, it looks swapped**; the vendor's device tree has the names that we use |

The vendor's device tree gives no interrupt. With our 7.4 kernel, which enables the interrupt in
the controller but does not use it, SPI 39 was pending all the time. In 29 of 29 rounds it went
away when the controller's status was cleared and came back with the next measurement. The only
other pending line, 189, did not react.

Our 7.4 tree made the interrupt optional instead. Its branch `wip/a733-ths-irq` drops that and uses
number 39; it also waits for a board test.

## Before sending

1. Done on 2026-12-28: board test with the kernel in `artifacts/upstream-review/ths-a733/test` (`boot.py <new log>`): it
   reads the sensors, counts interrupts and loads one CPU cluster at a time.
2. Decide on `cpu0-thermal` and `cpu6-thermal`: keep the vendor's names and say in the cover letter what was
   measured, or swap them.
3. Add what was tested to the commit messages and to `description.txt`.
4. Wait for 7.5-rc1 (about 3 January 2027) and look at the state of the A523 series again.
