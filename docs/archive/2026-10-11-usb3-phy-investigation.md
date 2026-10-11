# A733 USB3 prerequisite and PHY investigation

## Boundary

The owner requested all USB hosts. USB0/USB1 EHCI/OHCI now have separate
root-bus, read-only storage and reboot-persistence evidence in
[the USB investigation](2026-10-09-usb-host-investigation.md).
USB3/DWC3 remains disabled: no SuperSpeed result is claimed here.
The running proven bundle remains
`7.2.9-a733-host0-20261011T124926-00006-g17bba91987fe`.
No USB3 PHY, clock, calibration or power-domain writes were made during
this investigation. The newer prerequisite build was not deployed.

## Corrected software prerequisite

The integration configuration selected DWC3 host mode but left
`CONFIG_USB_XHCI_HCD` unset. DWC3's Kconfig selects its platform companion
only **if** the xHCI core is already selected. Therefore DWC3 alone was
not a complete host configuration.

Source `24e7284`, integration `db5213af0`: explicitly select xHCI core,
xHCI platform and DWC3 as modules, preserving host-only mode. Update the
generator input and generated defconfig together. Modular probing is needed
to keep future trials behind normal watchdog initialization.

Checks passed: 75 readiness regressions, factory/layout/documentation and
whitespace, actual Kconfig checks for all three modular selections,
Image/DTBs/modules build, AIC8800 compile and sealed snapshot, and exact-tree
16-patch WIP export replay.

Bundle: `artifacts/builds/a733-usb3-modular-prerequisite/`.

- Release: `7.2.9-a733-usb3-prereq-20261011T131604-00007-gdb5213af0b28`.
- Full vermagic: release plus `SMP preempt mod_unload aarch64`.
- Image SHA256:
  `f6fbdad78e3b4925796f94160d60a1089d1c597039ba0377fec0daf33b1d6aca`.
- DTB SHA256:
  `1f2e41f0a3a96735c354669299d025d1ef3238534ce6e942b1b257e9e96aa481`.
  This DTB is unchanged from the tested USB2 bundle; it does not enable DWC3.

Logs: `artifacts/logs/a733-usb3-{module-config-validation,modular-prerequisite-build,prerequisite-export-replay}.log`.
A successful build is not USB3 hardware validation.

## Shipped-kernel evidence

Primary Image SHA256:
`fa1f28e4e6b53dc5976e626d3d104f5ac94255bd2df3e5e676ebba50eab81f9a`.
Matching zero-VMA analysis ELF and System.map:
`artifacts/re/ubuntu-v5.15.147/`. Shipped DTB:
`artifacts/re/vendor-iso-extract/`.

The DWC3 instance is `0x06a00000`, SPI 155, USB2 power domain 8.
It has two distinct PHY consumers: USB2 PHY `0x06b00000` and Cadence combo0
with wrapper `0x06c01000` and PMA aperture `0x06c80000`.
The schematic puts combo0 SuperSpeed lanes into the blue Type-A socket;
that socket's USB2 connection is **host0**, not DWC3's USB2 PHY.
DWC3's USB2 connection feeds the companion plain USB2 socket.
Both share the already-owned PB7/U24 VBUS supply.

Clock provenance was resolved from the Image's RELA records and matching
System.map, not inferred from a vendor header. `clk_hw_onecell_data` at
`0xffffffc00966f008` has count 323 and 8-byte header/alignment before its
pointer array. Verified vendor IDs:

- `0xde`: USB2 U2 reference; upstream `CLK_USB2_U2_REF` (218).
- `0xdf`: USB2 suspend; upstream `CLK_USB2_SUSPEND` (219).
- `0xe0`: USB2 master-frequency clock; upstream `CLK_USB2_MF` (220).
- `0xe1`: U3 UTMI; upstream `CLK_USB2_U3_UTMI` (221).
- `0xe2`: U2 PIPE; upstream `CLK_USB2_U2_PIPE` (222).
- `0xe5`: SerDes configuration clock; upstream `CLK_SERDES_PHY` (225).
- `0x10b`: shared resistor-calibration clock; upstream `CLK_RES_DCAP_24M` (264).

Evidence: `artifacts/logs/a733-usb3-vendor-clock-indices.txt`.
The DWC3 DTB clocks are `0xe0`, `0xde`, `0xdf` in bus/ref/suspend order;
the vendor ID numbers must not be transplanted into upstream bindings.

USB2 PHY lifecycle addresses:

- `phy_u2_set`: `0xffffffc008ad03a0`.
- `phy_res_set`: `0xffffffc008ad08b0`.
- `sunxi_phy_init`: `0xffffffc008ad0ab0`.
- `sunxi_phy_exit`: `0xffffffc008ad0a40`.

The enable path clears PHY-relative `0x10` bit 3 and conditionally sets
bits 5/10. The init path subsequently writes the DTB tuning word
`0x143338d6` at PHY-relative `0x18`. REXT mode 2 changes shared system-control
`0x160`: clears bit 0, sets bit 10; it ORs `0xc8` into bits 15:8 at `0x168`.
Exit clears the mode-selection bit and may set bit 0 depending on bits 4/5.
This is **shared** calibration state, not private PHY MMIO: driver ownership,
locking and interaction with active USB0/USB1 must be solved before porting
these effects. Do not reproduce BSP global MMIO ownership or copy its code.

Focused disassembly:
`artifacts/logs/a733-usb3-vendor-u2-{set,lifecycle}.disasm`,
`a733-usb3-vendor-u2-probe.disasm`,
`a733-usb3-vendor-combo0-init-focused.disasm`,
`a733-usb3-vendor-combo0-param-config.disasm`, and
`a733-usb3-vendor-clock-reset.disasm`.

The combo0 parameter routine performs 16-bit writes at doubled Cadence
Torrent CDB register indices, but Allwinner's wrapper is distinct. A register
layout resemblance does not justify declaring an existing Torrent compatible.
Reference-clock tuning, wrapper/reset sequencing, lane ownership and readiness
polls must also match. The configuration-clock rate set during init is not
proof of the PMA reference-clock rate.

## Live read-only shared-state baseline

Board root UUID and exact running release were verified over pinned SSH via
`a733.local`. Only always-on system-control and CCU registers were mapped
read-only; no gated USB3 or combo PHY aperture was accessed.

System control at `0x03000000`:
`0x160=0x00c81103`, `0x164=0x00c8c8c8`, `0x168=0xc8c8c800`.
Thus the vendor enable sequence's change to common calibration bit 0 would
change the existing state while the two proven USB2 hosts are operating.

CCU at `0x02002000`: USB3-related offsets `0x1348`, `0x1350`, `0x1354`,
`0x1360`, `0x1364`, `0x13c0` read zero; `0x1a00=0x8` retains the shared
calibration gate. These reads do not establish whether an unclocked PHY has
been initialized or whether its power domain is accessible.

Evidence: `artifacts/logs/a733-usb3-shared-state-mmap-before.log`.
An initial `/dev/mem` `pread` failed with `EFAULT`; that failed attempt is
retained in `a733-usb3-shared-state-before.log`, not treated as register evidence.
The successful capture uses read-only `mmap` of the documented apertures.

## Next implementation gates

1. Match and own shared resistor calibration without breaking active USB2.
2. Implement the distinct USB2 PHY and VBUS lifetime using mainline APIs.
3. Match combo0 wrapper/reset, reference clock, PMA/lane tables and bounded
   readiness polls; reuse suitable mainline Cadence abstractions only where
   actual register/clock compatibility is established.
4. Add bindings and disabled SoC nodes with explicit clocks/resets and PCK600
   domain ownership; validate actual DTB against those schemas.
5. Build and seal a complete guarded candidate; preserve the current USB2
   Image/DTB, all ordered modules and metadata as rollback.
6. Probe after watchdog/feeding checks with UART available. Validate the direct
   USB2 socket first, then genuine SuperSpeed enumeration and bounded read-only
   transfers using a USB3-capable peripheral. The current USB2-only stick cannot
   establish SuperSpeed operation.
