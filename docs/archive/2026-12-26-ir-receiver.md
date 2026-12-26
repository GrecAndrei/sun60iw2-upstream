# IR receiver (2026-12-26)

The A733 has CIR receivers that the mainline `sunxi-cir` driver can use. No receiver was found
on the Orange Pi 4 Pro itself. Nothing here has run on hardware.

## Is there a receiver on the board?

| Evidence | Result |
|---|---|
| Board DTB of vendor image 1.0.6 (`d49dfb0b83234aa3…`) and 1.1.0 (`801f03b7ca26506e…`) | both IR receivers `disabled`, no IR overlay |
| Vendor kernel configurations | 5.15 builds no receiver driver; 6.6 builds a module that no node uses |
| PL4, read over SSH on 2026-12-23 (output not saved as a log) | follows the internal pull-up and pull-down, so nothing drives it |
| A third-party review (Lunar Computer) | lists an onboard IR receiver |

The official manual and product page could not be loaded, and the schematic is no longer on
disk. A look at the board would settle it. A powered receiver on PL4 would hold the pin high
against the pull-down, but an unpowered one, or one on another pin, is not ruled out.

## The hardware

The receiver of the PRCM domain is at `0x07040000`, interrupt SPI 206, clocks
`CLK_BUS_R_IR_RX` and `CLK_R_IR_RX`, reset `RST_BUS_R_IR_RX`, input PL4 (mux 5), which is pin 7
of the 40-pin header. The vendor DTBs give the same address, interrupt, clocks and reset.

The register offsets and the bits `sunxi-cir` uses match Allwinner's 6.6 source
(`bsp/drivers/ir-rx/sunxi-ir-rx.h`). This is source evidence; the shipped module was not
disassembled. The driver runs the clock at 8 MHz, 24 MHz divided by 3.

## Changes

Kernel branch `wip/a733-ir` on `76e47a7cdb77`, exported to
[`patches/wip/a733-ir/`](../../patches/wip/a733-ir/README.md): binding, SoC node and pin
(disabled), the board variant `sun60i-a733-orangepi-4-pro-with-ir.dtb` for a module on the
header, and the configuration options. The normal board DTB does not enable the receiver.

## Checks

Build `7.4.0-a733-v74-00141-gaad5882bfb3a` from the installed 00137 configuration plus the IR
options, saved with its DTBs in `artifacts/builds/a733-ir-aad5882bfb3a/` (modules stay in the
build tree). No compiler warnings. The binding check and the schema check of both board DTBs
against the IR binding pass, the receiver is `disabled` in the normal DTB and `okay` in the
`-with-ir` one, and the exported patches rebuild the branch tree.

Because the normal DTB is now also the base of a variant, it gets a `__symbols__` table and
keeps two unused pin nodes (`gmac1-pins`, `mmc0-cd-pin`). Apart from those, renumbered
phandles and the two new disabled IR entries, it equals the installed DTB.

## Trying it with a module

A 38 kHz receiver module on a small board (for example KY-022) and three female-female jumper
wires are enough. A phone with an IR transmitter can be the remote.

1. Before connecting anything, measure the header's 3.3 V and ground pins with a multimeter,
   and the voltage of PL4 with its internal pull-up on. The I/O voltage of port L has not been
   confirmed. Stop if it is not 3.3 V.
2. With the board off: module output to pin 7, supply to 3.3 V, ground to ground. Never 5 V.
   Check the labels against the module's own data; their order differs between modules.
3. Boot the `-with-ir` DTB from RAM. A device `rc0` should appear.
4. `ir-ctl -r` shows raw pulses; `ir-keytable -t -p all` shows decoded codes.
