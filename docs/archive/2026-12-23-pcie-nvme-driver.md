# PCIe host and M.2 slot: driver written, not yet run (2026-12-23)

Status: **compiled and compared with the shipped kernels in an emulator. Never run on
hardware.** Kernel branch `wip/a733-pcie`, on top of `76e47a7cdb77`; patches in
`patches/wip/a733-pcie/`. The board default is unchanged.

## What was written

| Part | File |
|---|---|
| Combo PHY 1 in PCIe mode | `drivers/phy/allwinner/phy-sun60i-a733-serdes.c` and its PCIe profile |
| Host controller (DesignWare glue) | `drivers/pci/controller/dwc/pcie-sun60i-a733.c` |
| Bindings, SoC node, M.2 slot, defconfig (PCIe, NVMe) | same branch |

One Gen3 lane, built-in MSI controller with 256 vectors. INTx, wake-up through PD21 and the
controller's DMA engine are not supported.

## Evidence

The shipped kernels were run function by function in an emulator that records register
accesses (local tool `artifacts/re/pcie-emu/`):

- 5.15.147, SHA256 `fa1f28e4e6b53dc5976e626d3d104f5ac94255bd2df3e5e676ebba50eab81f9a`:
  `sunxi_cadence_combo1_pcie_phy_init` at `0xffffffc008aba124`,
  `__sunxi_pcie_host_init` at `0xffffffc008ab0d20`, `sunxi_pcie_host_setup_rc` at
  `0xffffffc008aafde4`, `sunxi_pcie_plat_probe` at `0xffffffc008ab3150`
- 6.6.98, SHA256 `4073f9f18250cad18c869f13399980ec06ed2587e1253531a7059821a76614ce`:
  `sunxi_cadence_combo1_pcie_phy_init` at `0xffffffc080e8d1dc`, with the same accesses

| Address | Meaning |
|---|---|
| `0x06000000` | DesignWare registers; address translation at `+0x300000`, 16 windows each way |
| `0x06400c00` | bit 0 starts link training, bits 7:4 are the port type, 4 = root port |
| `0x06400e0c` | link state, bits 0 and 1 are both set when the link is up |
| `0x06c00004` | bits 18:16 gate the controller's clocks, so its registers need the PHY to be on |
| `0x20000000` | configuration, I/O (`0x21000000`) and 96 MiB of memory space (`0x22000000`) |

## Comparison with the shipped kernel

Kernel `7.4.0-a733-v74-00143-g2c50120143e5`, Image SHA256
`337b2b225ac116333f0b281648d2967b58be93052e4d07f50a8f14a6825d4569`, DTB SHA256
`839d63e7eefa1ad58acf82216be1aea403ff44a0630b3d7cc90c1c2b68b11055`, run in the same emulator:

- PHY start: 109 register accesses with the same order and values as the original, leaving out
  the ready polls and one read whose value the original discards. Combo PHY 0 is not touched.
- Root port setup: command, BARs, bus numbers, interrupt pin, class, lane count, speed request
  and memory window end up equal. Linux also sets the DMA bypass flag of the window, as it does
  on every core of this kind. The I/O window is 1 MiB at PCI address 0 instead of 16 MiB 1:1.
- PHY that never gets ready: error after 100 ms with balanced clocks. Empty slot: the driver
  stops after 100 ms. Silent device: after 1 s. The common code then waits up to 0.9 s more.

sparse and `W=1` report nothing in the new files, both bindings and the board DTB validate, and a
deliberately broken DTB is rejected. The emulator proves equal register accesses, not that the
link works.

## Deliberate differences

- Waiting for the PHY ends after 100 ms; the shipped kernel waits forever.
- The shipped kernel asserts the SerDes reset when it stops the PHY. That reset is shared
  with USB 3 on combo PHY 0, so our driver only undoes its own bits.
- In every system sleep state the power domain is switched off. The driver takes the link
  down first and tells endpoint drivers that their state is lost, so NVMe is restarted.
- The speed change is requested again after link-up only if the link is still slow.

## Supplies

| Supply | Setting | Source |
|---|---|---|
| 3.3 V of the slot | separate regulator, switched on by PL3 | 5.15 device tree and driver; Armbian's U-Boot names it U90 |
| BLDO1, slot I/O | 1.8 V, always on | both shipped kernels request 1,800,000 uV |
| CLDO5, SerDes | 1.8 V, unchanged | already used for USB 3 |

BLDO1 is register `0x2a` (value `0x0d`), enabled by bit 6 of `0x20`, in our driver and in both
shipped ones. The 6.6 vendor device tree no longer mentions PL3. The board schematic was not
available, so U90 and what BLDO1 feeds are not confirmed.

Armbian's boot code calls BLDO1 the VDD1 supply of the LPDDR5, also at 1.8 V. The shipped boot0
never writes registers `0x20` or `0x2a` (emulator recording), so if the RAM does use BLDO1, the
PMIC switches it on by itself. For that reason the rail is always on in our device tree.

An independent reviewer checked the supplies twice. The first round found the missing PL3 switch
and that BLDO1 could have been switched off under TWI9. The second found that the root port was
still accessed after a failed resume. These are fixed. Verdict before that last fix: safe for a
first boot with an empty slot, under the conditions below. The last fix was not reviewed again.

**Added 2026-12-28, from the board schematic V1.3.2, page 14:** U90 is an SY8113B step-down
converter that makes the slot's supply from 5 V, at most 3 A. PL3 (`PCIE_PWREN_H`) reaches its
enable pin through 10 kOhm. The feedback resistors set 3.39 V, not 3.30 V. Measure across C90282
or C90285 (47 uF, 0805, at the slot) or behind the inductor L30; the mounting hole H5 is ground.
What the board really has there is not measured yet.

## Before and during the first run

1. Old kernel, **slot empty**, nothing on the PE header pins. Read the PMIC: `0x2a` = `0x0d` in
   bits 4:0 and `0x20` bit 6 set. **Stop if BLDO1 is on at another voltage**, because the new
   kernel would change it while running. Also `0x12` = `0x17`, `0x10` bit 0, `0x33` = `0x0d`,
   `0x21` bit 7. Note the state of PL3 and the voltage on the slot's 3.3 V pins.
2. New kernel from RAM, slot still empty: same registers. The slot must have 3.3 V within 5 %;
   **fit no drive otherwise**. PERST# is about 3.3 V. Unbinding the driver must remove the 3.3 V,
   which proves that PL3 controls it. USB 3 must still work, also after s2idle.
3. Switch off, fit a drive, preferably one that may be lost. The first test **only reads**: link
   speed, `lspci`, SMART, reads. Nothing is written until the owner says so.
4. s2idle with the drive fitted.
