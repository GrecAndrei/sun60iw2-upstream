# A733 USB3 prerequisite and PHY investigation

## Boundary

The owner requested all USB hosts. USB0/USB1 EHCI/OHCI now have separate
root-bus, read-only storage and reboot-persistence evidence in
[the USB investigation](2026-10-09-usb-host-investigation.md).
Maintained USB3/DWC3 nodes remain disabled: no SuperSpeed result is claimed.
The retained proven USB2 bundle is
`7.2.9-a733-host0-20261011T124926-00006-g17bba91987fe`.
At the initial prerequisite checkpoint, no USB3 PHY, clock, calibration or
power-domain writes were made and the prerequisite build was not deployed.
Later guarded high-speed-only DWC3 trials and recovery are recorded separately
below; they do not inherit USB2 or SuperSpeed validation.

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

## Disabled implementation checkpoint

Source `c0467b1` / integration `41c3687ee` add an original experimental
DWC3 USB2 PHY implementation. It is opt-in, built-in, and defaults off.
Direct `W=1` compilation and strict checkpatch passed with no diagnostics;
masked field-save/restore regressions passed. The driver performs no PHY or
calibration register accesses in probe. Consumer init saves the original state,
selects manual REXT trim and host PHY controls, and applies the board tuning;
consumer exit restores only the calibration/control fields it owns and the
original tuning. The shared calibration clock remains referenced for the
built-in driver's lifetime, avoiding accidental removal while USB0/USB1 run.
Manual unbind is suppressed. This exclusive-window, single-consumer draft is
not a replacement for a future multi-client calibration provider.

The shipped compatible's `has_vbusvldext` byte was independently resolved from
the matching Image RELA data: `allwinner,sunxi-plat-phy` at
`0xffffffc008f547a8` points to `0xffffffc008f54a08`, first byte 1; the v2 match
points to a different byte 0. Evidence:
`artifacts/logs/a733-usb3-vendor-u2-match-data.txt`.
This supports setting PHY control bits 5/10 for this exact image/compatible.

Disabled SoC nodes and draft schemas now describe the PHY, the existing
A733-compatible PCK600 provider and a DWC3 simple wrapper. The wrapper owns
system AHB/MSI-lite2 gates and the controller reset; the child owns the three
controller clocks. This avoids pretending that DWC3 core consumes arbitrary
extra clock names: its clock-get routine retrieves only named bus/ref/suspend
clocks. The direct-socket stage is capped at high-speed, with only its USB2
PHY listed. No SuperSpeed PHY or lane tables are declared implemented.
The existing mainline simple-wrapper driver gains an A733 match; no BSP
implementation was copied.

The PCK600 aperture is verified in the shipped DTB's parent node:
`pck-600@7060000`, size `0xb000`; domain index 8 is the USB2/DWC3 domain.
A separate one-line mainline-driver safety fix initializes each domain's
`pd->pck` owner before registering callbacks. Previously the error-reporting
path could dereference an unset owner on a power-transition timeout.
The modified object compiled; no timeout or crash was deliberately induced.

Draft schema validation was performed against the integrated kernel's binding
collection. An initial source-only `dt-doc-validate` could not resolve the
upstream DWC3 reference; its diagnostic is retained, not claimed as a pass.
The corrected integrated run completed with no diagnostics. Targeted actual-DTB
validation passed, as did an **offline** fixture with the three draft nodes
changed to `okay` so disabled-node missing-property exemptions could not hide
requirements. That fixture was not deployed. Evidence:
`artifacts/logs/a733-dwc3-draft-doc-validate-integrated.log`,
`a733-dwc3-draft-dtb-validation.log`, and
`a733-dwc3-enabled-fixture-schema-validation.log`.
These checks do not establish full-board schema or hardware validation.

## First direct-USB2 guarded candidate

Maintained integration `f70a37722` keeps the draft nodes disabled; its refreshed
**18-patch** WIP export passed exact-tree replay. Separate experimental branch
`debug/a733-dwc3-usb2-trial-20261011`, tip `a53c43181`, enables only the direct
USB2 topology. PCK600 remains modular for watchdog-gated loading; the shared
calibration PHY is built in. The config and temporary enable patch are retained
under local artifacts, separate from maintained source.

Sealed bundle: `artifacts/builds/a733-dwc3-usb2-first-trial/`.
Release: `7.2.9-a733-dwc3-u2-trial-20261011T134611-00011-ga53c43181f6f`.
Full vermagic adds `SMP preempt mod_unload aarch64`.
Image SHA256: `22cf456dead32156a820603ae5c0f4156e05e1d0f819a03b517e43c59fc88b6c`.
DTB SHA256: `45caa3819c107a357890f8be1b134759cde03edaaf5364d249aa19d7d274bb7b`.
Full Image/DTBs/modules, AIC8800, sealed snapshot and targeted actual-DTB schemas
passed. A coherent pre-trial backup verified current USB2, host1 rollback,
preserved 7.1.3 Images/DTBs and all current ordered modules against sealed data.
Build/backup evidence is local under `artifacts/logs/a733-dwc3-usb2-*` and
`a733-before-dwc3-coherent-backup.log`.

This is a candidate, not hardware validation. Trial policy suppresses promotion
and automatic loading of PCK600/DWC3/xHCI. The planned controlled probe verifies
watchdog feeding, UUID, exact release and attempted guard first, refuses
mounted/swap USB media, quiesces **all four existing HCDs** before modifying the
inherited shared calibration state, then restores host1 followed by host0.
Linux window reservation and masked updates do not alone establish analog
coexistence; USB0/USB1 must be revalidated after the new state is installed.
No SuperSpeed implementation or transfer result is claimed.

The controller reset was also verified directly in the Image. The vendor reset
array at `0xffffffc00966fa28` has a **12-byte** stride: the assert/deassert
routines at `0xffffffc0089fa760` / `0xffffffc0089fa800` multiply the reset ID by
3 then shift by 2. Vendor ID `0x58` resolves to CCU offset `0x135c`, mask
`0x10000`, key zero, matching mainline `RST_BUS_USB2=89`. An initial 8-byte
stride interpretation was wrong and is retained separately, not used as evidence.
See `artifacts/logs/a733-usb3-vendor-reset-{ops.disasm,provenance.txt}`.

## First guarded runtime attempt: rejected core signature

The first candidate booted with trusted UART/pinned SSH identity, exact payload
hashes, active 16-second watchdog / 15-second feeding and promotion suppressed.
Boot ID: `8079892e-3069-4e6e-84f4-38a8dde7e867`. All **19 modules** were installed
with full-vermagic and copied-hash checks. An initial installer invocation
omitted its required `--vermagic`; it changed no modules and was corrected.
Both legacy hosts initialized before the controlled probe.

The probe quiesced all four HCDs and loaded PCK600, xHCI platform, the simple
wrapper and DWC3. DWC3 then reported at kernel time `377.230941`:
`dwc3 6a00000.usb: this is not a DesignWare USB3 DRD Core`.
No DWC3 binding, direct-socket enumeration or SuperSpeed success is claimed.
The trial remains unpromoted and its attempted marker is retained.

Restarting the maintained USB2 service alone did not restore explicitly
unbound host1 devices: `modprobe` of an already-loaded driver does not rebind
them. A bounded explicit host1 rebind followed by service restart restored
all four existing HCDs; UART marker `A733_DWC3_U2_FAILED_PROBE_USB2_RESTORED`
records this. Investigation is checking actual PPU state versus Linux's
cached domain state before any power-domain repair or another candidate.
Evidence: `artifacts/logs/a733-dwc3-usb2-{controlled-controller-probe,
failed-probe-diagnose-restore,explicit-host-restoration}.log`.

## Diagnostic correction and recovery requirement

Read-only PPU policy/status sampling after the PCK600 driver held its bus clock
showed USB2 domain 8 at `PWPR=0x8`, `PWSR=0x8` (ON). Thus a stale OFF state is
not established as the cause of the rejected signature; no speculative PPU
power-state change was made. GPU_CORE domain 6 differed (`PWPR=8`, `PWSR=0`);
GPU remains outside this USB trial and was not powered or stressed.

A temporary diagnostic module from experimental commit `afb509691` made an
incorrect register-helper call: Linux 7.2.9's `dwc3_readl` takes a **DWC3
context**, not `dwc->regs`. That instrumentation caused an unintended null
access/Oops at kernel time `1275.946029`. This is an agent diagnostic bug,
not evidence that the original driver or USB hardware crashed. USB2 controllers
were restored by the bounded failure handler. Promotion stayed suppressed;
a guarded reboot to the exact preserved USB2 bundle was requested. Reboot
completion still requires UART/SSH evidence and is not inferred from the command.

The faulty diagnostic is retired. Corrected experimental tip `71a25d7d1` adds
only one error log of the already-read local `reg` in `dwc3_core_is_valid`.
It performs **no additional MMIO reads** and retains the original error path.
Its net patch relative to `a53c43181` is retained under local artifacts. No
further probe is allowed on the Oops-affected boot; first establish a clean
known-good boot, then validate a new candidate. Maintained source and the
sealed first Image/DTB were not altered by this temporary module.

## Recovery blocked on physical reset

UART reached `systemd-shutdown[1]: Rebooting.` at kernel time `1488.752340`
after root UUID `6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf` was remounted read-only
and all filesystems were unmounted. No subsequent boot appeared; the capture's
last output was over six minutes old when checked. Although shutdown reported
a 16-second hardware watchdog, it did **not** demonstrate an automatic reset.
The OTA guard remains next-reset recovery, not a watchdog. Physical reset or
power cycle was requested; recovery is not yet verified. Persistent UART capture
remains active. No additional trial may be deployed until the exact proven USB2
bundle is observed booting and its pending/guard state, hashes and modules are
verified. The corrected cached-signature candidate built and sealed successfully
but remains undeployed.

## Physical recovery verified and cached-signature trial prepared

The owner's physical restart selected the exact retained USB2 boot set:
UART `A733 OTA: prior trial did not commit; loading rollback boot set`.
Recovery boot ID `e3f3d97a-d817-43c3-b22d-60d5e43b27a1` ran the proven
`7.2.9-a733-host0-20261011T124926-00006-g17bba91987fe` with rollback cmdline,
no pending file and a clear raw guard sector. Active watchdog/feeding and
Image/DTB, **all 13 ordered module hashes/full vermagic**, original built-in
metadata and preserved 7.1.3 Image were checked against sealed data.

A subsequent normal reboot, boot ID `7cd94e01-a6e2-4a5d-99da-3445095124d5`,
had no trial/rollback cmdline; the same checks passed, and the maintained
service automatically bound all four EHCI/OHCI controllers. This resolves
the earlier physical-reset blocker. Evidence:
`artifacts/logs/a733-clean-usb2-{recovery-verification,
post-normal-reboot-verification}.log` and persistent UART capture.

At low load on the bare board (owner reports no heatsink/fan), thermal sensors
reported approximately 55–58 degrees C. CPU trip settings are 70/90/110 degrees
C, but absolute accuracy and thermal/DVFS protection remain unvalidated.
No CPU stress, rate/voltage change or trip-setting experiment was performed.

Corrected **complete** candidate, not a live replacement module:
`artifacts/builds/a733-dwc3-cached-signature-trial/`, source tip `71a25d7d1`.
Release `7.2.9-a733-dwc3-cached-id-20261011T143139-00013-g71a25d7d1fad`;
full vermagic adds `SMP preempt mod_unload aarch64`.
Image `f2fddeac03233e7a71ad52dfe396123f37889a682517d9e51bdc30e50bbc7b93`;
DTB `45caa3819c107a357890f8be1b134759cde03edaaf5364d249aa19d7d274bb7b`.
Full build/AIC/snapshot, 19-module packaging and targeted actual-DTB schemas
passed. The helper forbids live core replacement and automatically restores
host1 explicitly before restarting the maintained service if a probe fails.

Initial staging encountered a local package filename error before installing
any trial payload. The filename was corrected; guarded deployment completed
with promotion still suppressed. The corrected full candidate booted and its 19-module installer passed.
At UART time 145.307624, the controlled probe printed
`dwc3 6a00000.usb: unrecognized core GSNPSID=00000000`, then the original
invalid-core rejection. No direct USB2 enumeration or promotion occurred.
The bounded failure handler reported `A733_DWC3_U2_FAILED_PROBE_USB2_RESTORED`.
Evidence: `artifacts/logs/a733-cached-signature-{postboot-module-install,
controlled-probe,shared-state-before}.log` and UART capture. The cached-signature
log prints the already-read local `reg` value only; it introduces neither a
new register read nor an alternate pointer argument. This trial did not
reproduce the retired diagnostic's Oops.

The owner subsequently requested offline-only work and reported shutting down
the board. No subsequent SSH, deployment, reboot or active UART input is
permitted during that offline phase. Shutdown completion and the next guarded
rollback boot have not been verified; retained UART capture is passive.

## Offline IDA investigation: missing supplier-probe side effects

IDA analysis uses the exact matching shipped Image, SHA-256
`fa1f28e4e6b53dc5976e626d3d104f5ac94255bd2df3e5e676ebba50eab81f9a`,
wrapped in `artifacts/re/ubuntu-v5.15.147/vmlinux-arm64.elf` (SHA-256
`1566325abe553a81b1c8ee0589090dd6f96ed2787e7f619b1047d9e7d2488412`).
IDA loads this reconstructed ELF at zero: add `0xffffffc008000000` to an IDA
address to obtain the shipped virtual address. Symbols imported into the
working IDB come from the matching `System.map`; decompiler inferred argument
lists, error-path reconstruction and register names are not hardware facts.

The shipped `dwc3_probe` at `0xffffffc00883d704` maps the resource starting
at offset `0xc100`, deasserts reset and prepares/enables its clock array before
reading mapped offset `0x20`: physical **`0x06a0c120`**, the same GSNPSID
aperture as 7.2.9. The signature check precedes its later `dwc3_core_init`
(`0xffffffc00883c7b0`), which calls generic PHY initialization. Consequently,
merely moving USB2 analog tuning into its existing PHY init cannot explain a
missing prerequisite at this earlier signature check. Do not bypass the check
or fabricate a valid signature.

A distinct **supplier probe** side effect is missing from the current draft:

- `sunxi_cadence_phy_probe`, `0xffffffc008abe020`, maps DT resource 0 to the
  provider's first pointer (`0x06c00000`) and resource 1 to its second pointer
  (`0x06c06000`). The shipped DT has neither `usb-disable` nor `udp-disable`.
- Probe calls `sunxi_cadence_phy_serdes_init`, `0xffffffc008ab90b0`, whose
  USB-enabled path calls `combo_usb_clk_set` at `0xffffffc008ab4980`.
- That helper performs a masked read/modify/write of first-resource offset
  `0x8`, setting **bits 16 and 17**: physical **`0x06c00008`**. It does not
  program the PMA, PHY lane tables or CPU/DDR clocks.
- The probe-init path also deasserts the SerDes reset and reads the second
  resource's version register at offset `0x1ffc` (`0x06c07ffc`). Independent
  12-byte-stride decoding of reset ID `0x5b` confirms CCU `0x13c4`, bit 16,
  matching maintained `RST_BUS_SERDES=92`. This is distinct from DWC3 reset
  ID `0x58`, CCU `0x135c`, bit 16 (`RST_BUS_USB2=89`).
- The later combo0 USB PHY **init** separately enables first-resource bit 4,
  requests the SerDes functional clock at 100 MHz and programs combo0/lane
  state. These later operations must not be conflated with the earlier
  supplier-probe gate setup or treated as a proven PMA reference frequency.

Evidence saved locally: `a733-ida-vendor-{dwc3_probe,
sunxi_cadence_phy_probe,sunxi_cadence_phy_serdes_init,combo_usb_clk_set,
sunxi_cadence_combo0_usb_phy_init}.c`, `a733-ida-crosscheck-serdes-{usb-gates,
probe-init}.disasm`, and `a733-serdes-offline-provenance.json`, all under
`artifacts/logs/`. The IDB is saved beside the reconstructed ELF.

Secondary source cross-check only: the 6.6 reference's
`bsp/drivers/phy/sunxi-cadence-combophy.c` calls the matching offset-8 bits
`USB3P1_HCLK_EN` (16), `USB3P1_ACLK_EN` (17), and
`USB3P1_USB2P0_PHY_RSTN` (4). Its operations agree with the shipped binary,
but those descriptive names do not establish electrical behavior. In
particular, the later bit-4 operation is a reset release according to this
secondary naming, not a third independently proven clock gate. The source
also names bits 20/21 as clock selections but contains no use of those
constants; do not invent a USB2-only mux configuration from their names.

**Interpretation boundary:** this establishes a missing initialization path,
not that these two bits alone cause the zero ID. Exact electrical meanings,
actual vendor boot ordering, retention and ownership across DP/PCIe/USB,
required power/rail sequencing and safe USB2-only prerequisites still need
proof. No SerDes register was read or written on the board during this offline
investigation. Future work must model an explicit shared owner and dependencies;
no hard-coded physical writes, speculative reset forcing, or copying the BSP
implementation into the maintained USB2 PHY.

## Additional offline proof: dependency machinery and exact candidate DT

`artifacts/tmp/a733-offline-serdes-proof.py` checks the pinned Image/vendor DTB/
trial DTB hashes, exact mask/writeback instruction words, enabled vendor
SerDes resources, reset-map entry, mandatory PHY parser relocation, compiled
fw_devlink flags, and **every candidate DT node** for absent SerDes resources.
All checks passed; output is `artifacts/logs/a733-offline-serdes-proof.log`.
This is a repeatable static check, not a hardware simulation.

The shipped dependency machinery is present, not inferred from mainline alone:

- `of_supplier_bindings` starts at `0xffffffc008f0ebd0`. Matching Image RELA
  at entry `0xffffffc008f0ec90` points to `parse_phys`,
  `0xffffffc00897f250`; entry stride is **16 bytes** and its optional flag
  at entry+8 is zero. This stride is distinct from the 12-byte CCU reset map.
- `parse_phys` parses `phys` with `#phy-cells`. The shipped
  `of_fwnode_add_links`, `0xffffffc00897d690`, walks to a compatible supplier
  ancestor. The DT's combo0 USB PHY subnode has no compatible property;
  its enclosing SerDes node does, identifying the provider dependency.
- `__driver_probe_device`, `0xffffffc0087274c0`, calls
  `device_links_check_suppliers`, `0xffffffc0087236f0`, and proceeds to its
  driver-probe path only on success. That checker returns `-EPROBE_DEFER`
  for an unavailable mandatory supplier. The compiled flag word at
  `0xffffffc009638e30` is `0x120`; the shipped checker distinguishes it from
  permissive `0x180`. Extracted DT bootargs do not override fw_devlink.
- Actual bootloader-added arguments, dependency-cycle relaxation and vendor
  runtime state are not captured by this static result; therefore supplier
  ordering under every vendor boot is **not** asserted.

An IDA boundary error was caught while checking the small parser: its initial
function merged adjacent parsers because `__stack_chk_fail` lacked a noreturn
prototype. The original `a733-ida-vendor-parse_phys.c` is retained as invalid
for this claim. The corrected bounded `0x97f250..0x97f2f0` result is
`a733-ida-vendor-parse_phys-corrected.c`, independently checked with raw
instructions in `a733-ida-crosscheck-parse-phys.disasm`. Inferred extra
arguments in pseudocode are not treated as a kernel ABI. Core/supplier
pseudocode refreshed after that annotation has a `-noreturn-corrected` suffix.

**What is now proven:** the working image has a concrete SerDes supplier
probe path that controls shared USB bus bits; the entire exact failed candidate
DT lacks that provider/resource/dependency; both cores test the same physical
ID aperture. **What is not proven:** those bits were clear on the failed boot,
that asserting them alone yields a valid ID, or that all other requirements
are already satisfied. The earlier clock ownership capture is post-rejection,
when clocks have been unwound, and must not be presented as an in-probe gate
measurement.

Causal proof requires a future guarded comparison with an explicit shared
provider: capture its owned state under valid clock/reset/power ownership,
keep core/PHY/clock/power settings identical, vary only the proven bus-gate
prerequisite, and compare cached GSNPSID. Separate SerDes reset/rail prerequisites
must not be changed simultaneously and blamed on a single bit. No such test
has been run or queued during the owner's offline-only interval.

## Owner-authorized restart after offline investigation

The owner resumed board access. UART capture
`artifacts/logs/uart/a733-uart-20261011T195658.676990Z.log` started without
startup bytes; initial output was incomplete/garbled, so it does not prove
an early bootloader rollback message. Pinned SSH independently verified the
exact proven host0 Image/DTB, all 13 module hashes/full vermagic, built-in
metadata, preserved 7.1.3 Image, designated root UUID, clear raw guard, no
pending trial, and active 16-second watchdog/systemd 15-second feeding.
Recovery boot ID was `757b866c-54fb-408f-9f93-65193e621a98`, with
`a733.ota_rollback=1`. USB startup was intentionally inactive on that boot.

After rechecking those invariants, a normal reboot completed: boot ID
`4e0026de-c304-4e79-b519-7110840c67ca`, no OTA cmdline, exact payload and
watchdog checks repeated successfully, active USB service, all four HCDs
bound, and no failed units. Hub `1a40:0101` and storage `090c:1000` enumerated
at 480 Mb/s; no storage transfer/mount was performed. Sensors at uptime
50 seconds reported approximately 40–42°C, not calibrated thermal safety.
DWC3 remained unbound; no SerDes MMIO experiment or new probe was performed.

Evidence: `a733-restarted-recovery-verification.log`,
`a733-restarted-pre-normal-reboot.log`,
`a733-restarted-normal-baseline-verification.log`, and
`a733-restarted-normal-host-verification-corrected.log` under
`artifacts/logs/`. Retained failed checks reflect missing `lsusb` and an
assistant address error: host0 is `4101000.usb`/`4101400.usb`, not
`4100000.usb`/`4100400.usb`. The corrected sysfs check passed; neither failure
was a board crash or missing hardware binding.

## Isolated SerDes prerequisite laboratory (undeployed)

Continued investigation traced shipped supplier lifecycle rather than stopping
at the restored baseline. IDA/disassembly of SerDes init
`0xffffffc008ab90b0` shows voltage arguments `0x1b7740` (1,800,000 uV),
regulator enable, separate SerDes reset deassertion, and USB bus gates.
Suspend `0xffffffc008ab5430` reverses gates/reset/rail ownership. Evidence:
`artifacts/logs/a733-ida-vendor-*-ownership.{c,disasm}`. No PMA/lane sequence
is inferred from that supplier initialization.

The schematic has an internal discrepancy: PDF page2 / sheet03 power-tree
summary associates `AVDD-H-COMB0` with CLDO4, but page3 / sheet04 power
sequence and the actual page4 / sheet05 PMIC net wiring associate it with
**CLDO5**, consistent with the exact shipped DT supply phandle `0x73`.
Rendered net evidence is
`artifacts/re/opi4pro-pmic-detail-left-offline.png`. CLDO5 also feeds other
I/O nets; it is not an exclusively USB-owned switch. The current baseline
omits its DT regulator node and exposes no CLDO5 in sysfs; this is not proof
that the physical rail is disabled. The driver supports the descriptor but
registers only DT-described AXP8191 rails. Inventory was read-only and is in
`artifacts/logs/a733-serdes-readonly-supplier-inventory.log`.

An original lab provider lives in
`artifacts/experiments/a733-serdes-bus-provider/`, not maintained source:

- Explicit managed control resource, mandatory rail/reset/access-clock
  dependencies, no probe MMIO, no hard-coded physical mapping or PHY tables.
- CCF prepare callback runs through the existing wrapper bulk preparation
  **before** core population/GSNPSID. The paired prerequisite claims no bus
  frequency; this abstraction is experimental, not an upstream clock ABI.
- Requires the already-reported rail voltage to be 1.8 V; it never calls
  `regulator_set_voltage`. The lab DT has no voltage constraints, preserving
  the inherited selector, and keeps shared CLDO5 always-on.
- Saves/restores only bits16/17 and releases only acquired references;
  restores reset only if it changed an initially asserted reset. Exclusive
  reset ownership prohibits simultaneous DP/PCIe providers. Suspend rejected.
- A prerequisites-only control and a gate-enabled fixture differ by exactly
  one DT property; neither fixture is approved for deployment. Never clear
  inherited gate bits just to manufacture an off control.

Initial provider W=1 compilation, strict checkpatch, six reference-model/source
scope tests and both fixture compilations passed. The reference model is not
execution of driver C or hardware validation. Exact flattened-DT equivalence
check passed: control SHA256
`225194ef653759468083b57f0c653dd5c3d9666fd0a72705c87b91fba99c1d3d`,
gate-enabled SHA256
`48fd6920240a0d7996a014e4c7dc9a3ef46e340a900ecf564503f753e5b61e6c`.

Separately, `artifacts/tmp/a733-serdes-access-clock-proof.py` verifies the
pinned Image RELA gate objects and their exact masks/registers: vendor ID
`0x43` maps SerDes AHB to CCU `0x5c0.bit8`, vendor ID `0x4f` maps SerDes MBUS
to `0x5e0.bit28`, matching maintained IDs67/80. IDA gate-enable and locked
RMW instruction crosschecks establish object layout. This proves register
identity, not that both gates are electrically necessary for a valid DWC3 ID.

Isolated full-kernel candidate worktree:
`artifacts/experiments/a733-serdes-u2-trial`, branch
`debug/a733-serdes-u2-trial-20261011`, lab source commit `2ba17a9c4` on
`71a25d7d1`. The built-in laboratory provider defaults off; the new DT is a
separate explicitly named lab target. The ordinary board DT and maintained
integration source are unchanged. Patch exported locally to
`artifacts/tmp/a733-serdes-usb-bus-laboratory.patch`. Full Image/modules/DTB
build was started, but completion/sealing/deployment are not claimed here.
The board remains on the exact restored proven USB2 bundle.

## Sealed identity-only comparison candidates

The initial full laboratory build completed successfully. A separate debug
commit `575c834a1` then narrowed the experiment: the normal cached GSNPSID
read is logged, and a recognized core deliberately returns `-ECANCELED`
through normal clock/reset unwind before hardware-parameter caching, generic
PHY initialization or controller programming. An unrecognized ID follows
its existing rejection path. The identity-only behavior is restricted to
A733 wrappers in a build with the lab Kconfig option. It neither supplies
an invented signature nor bypasses validation.

That revision was rebuilt successfully as Image/modules/DTBs, with W=1 core
object, strict checkpatch, matching AIC8800 compile check and clean Git state.
Lab provider/wrapper binding checks and targeted DTB checks passed. Both
actual comparison DTBs were additionally validated against the experimental
processed schema with **empty diagnostic output**. This is targeted validation,
not whole-board electrical/upstream validation. The two-commit laboratory
export at `artifacts/tmp/a733-serdes-usb-bus-laboratory-series.patch` passes
forward checks on exact base `71a25d7d1` and reverse checks on its tip.

Sealed bundles are
`artifacts/builds/a733-dwc3-serdes-{prerequisites,gates}-trial/`:

- Both release `7.2.9-a733-serdes-u2-lab-20261011-00015-g575c834a1a57`,
  full vermagic suffix `SMP preempt mod_unload aarch64`, same 19 modules.
- Shared Image SHA256:
  `96349fd0477a64e9aaf49bf7ce5e77d993637010f47144140f21a7ead678913b`.
- Control/gate-enabled DTB hashes remain the two values recorded above.
- Shared AIC core:
  `6f870626d5c4988f047d8e277714187e579f0356e18f19c97ef00527aca3c4af`;
  SDIO `a70c6b75ff33544aa671dc91c1524328aed92834a8655177db6fce0b8990b6fb`.

`artifacts/tmp/a733-serdes-seal-comparison.py` stages the explicitly selected
lab DT at the bootloader's canonical filename without replacing the normal
source-tree DT output. Each bundle includes hashed `LAB-PROVENANCE.json`;
SHA256 manifests and all module vermagics were verified before packaging.
A fresh coherent designated-board backup, including proven USB2/7.1.3 and
matching module trees, passed embedded hash checks; path is recorded in
`artifacts/logs/a733-serdes-u2-backup-path.txt`.

The identity-only helper does not detach existing HCDs or initialize a PHY.
It requires exact release/config/variant, pending next-reset guard, suppressed
promotion, active watchdog, bound existing HCDs, unloaded core and an already
bound explicit supplier. After exactly one cached-ID capture it unbinds only
the laboratory DWC3 wrapper to restore supplier-owned state, verifies the
existing HCDs and rejects faulted boots. Timeouts request recovery but do not
promise physical reset. Preflight failure cannot trigger cleanup on another
target. No inherited gates are cleared to manufacture a comparison.

A prerequisites-only guarded deployment was started after fresh baseline
verification; no result, identity improvement or hardware success is claimed
in this checkpoint. Evidence logs include
`a733-serdes-identity-only-rebuild-and-wifi-validation.log`,
`a733-serdes-lab-bindings-validation.log`,
`a733-serdes-exact-dtb-validation-sealing-and-packaging.log`, and
`a733-serdes-fresh-coherent-baseline-backup.log` under `artifacts/logs/`.

## Control result and owner-requested break

The prerequisites-only identity capture completed on boot
`2aed578d-fd7c-46aa-8a5f-46b847f0bb54`. Provider log at uptime69.558589:
prior gate mask `00000000`, observed control `00000000`, reset released by
this provider, gate trial disabled. Cached GSNPSID at uptime69.635156 was
`00000000`; original rejection followed, with no Oops. The helper unbound
the wrapper and verified all four existing USB2 HCDs remained bound. No PHY
initialization or promotion occurred. Evidence:
`artifacts/logs/a733-serdes-prerequisites-identity-only-capture.log`.
This establishes the comparison control, not a successful DWC3 detection.

A guarded reboot selected the proven rollback; UART captured
`A733 OTA: prior trial did not commit; loading rollback boot set`.
The owner then requested shutdown and a break, superseding further trial
work. Pinned SSH verified designated root UUID and the proven host0 release
on rollback boot `bdf419e3-7a38-431e-9e85-22ed7b75229a` before requesting
poweroff. UART captured root remounted read-only, all filesystems unmounted,
and `[117.576209] reboot: Power down`. Evidence:
`artifacts/logs/a733-serdes-owner-break-clean-shutdown.log` and the persistent
`artifacts/logs/uart/a733-uart-20261011T195658.676990Z.log`.
Electrical rail removal was not measured. The board reached clean software
power-down; **the gate-enabled bundle remains undeployed and untested**.
No further board access, reboot or trial is authorized by this break request.
On resumption, reverify actual boot/guard state; do not assume normal boot,
clear pending state or completed gate-enabled comparison from this checkpoint.

## Offline hardening and stronger ordering evidence

The owner's subsequent request was offline-only. No SSH, UART input, reboot
or deployment occurred during this phase. Original sealed comparison bundles
and the power-down evidence above are unchanged.

The new maintained `scripts/test-a733-serdes-lab-ownership.py` executes the
actual original and hardened C callbacks with mocked kernel primitives,
ASan and UBSan, rather than only a Python reference model. It reproduced
hidden reset/rail cleanup errors, unchecked gate-restoration readback and
permitted retries after uncertain cleanup in the original lab code. The
isolated fix marks the provider fail-closed and rejects later preparation
before touching any primitive. Cleanup failures can still leave physical
state changed; error logging is not restoration. A void CCF `unprepare`
callback cannot return a failure, so the future hardened capture helper also
rejects explicit supplier cleanup-fault messages. Twelve hermetic log-policy
cases passed with output mocked; no real dmesg was read.

Probe tests additionally showed that bulk-get-all accepted one access clock
or wrong clock names. The new variant requires both named `ahb` and `mbus`
inputs, preserves dependency deferral, and performs no probe MMIO. This is
not a flaw observed in the deployed control's already validated two-clock
DT, nor evidence causing its zero ID.

Kernel branch `debug/a733-serdes-offline-hardening-20261012` has separate
commits `adb082297` (cleanup) and `3df3282f9` (named dependencies), based on
`575c834a1`. The two-commit export
`artifacts/tmp/a733-serdes-offline-hardening.patch` passed forward/reverse
checks and exact changed-source replay. Original C: 55 cases, intentionally
reproducing the gaps. Hardened C: 56 cases including 19 probe scenarios.
Host GCC16.2.1, ASan/UBSan, W=1 kernel object and strict checkpatch passed.
A full Image/modules/DTBs build, AIC8800 regeneration/compile, factory and
78 hermetic readiness regressions passed. Release is
`7.2.9-a733-serdes-offline-20261012-00017-g3df3282f99aa`; an initially overlong
release suffix was rejected and shortened, with its failed log preserved.
No new bundle is sealed/deployed and none inherits hardware validation.
Evidence includes `a733-offline-real-c-probe-dependency-contract-tests.log`,
`a733-offline-hardened-full-image-modules-dtbs.log` and
`a733-offline-hardened-wifi-and-hermetic-regressions.log` under `artifacts/logs/`.

Shipping PHY creation at `0xffffffc008abdcb0` maps resources, gets clocks,
creates objects and registers the provider; it does not directly run the USB
PHY callback. The exact ops init RELA slot is
`0xffffffc008f52d80 -> 0xffffffc008ab9f60`; generic `phy_init` later dispatches
the first stored ops slot. The existing signature read at
`0xffffffc00883deac` precedes recognized-core initialization at
`0xffffffc00883e1a4`. That core-init function directly calls generic PHY init
at `0xffffffc00883ca00`/`0xffffffc00883ca10`, not through core-soft-reset as an
initial scan incorrectly assumed. Independent BL decoding caught that
assumption. Thus supplier creation must not be conflated with the later
100-MHz request, bit4 or PMA/lane work. Reproduction:
`artifacts/tmp/a733-phy-registration-offline-proof.py`, pinned spans/call sites
and matching IDA/independent instruction files under `artifacts/logs/`.
This is not a complete asynchronous/indirect graph or proof of DP runtime
order; no speculative frequency changes follow from it.

A further primary-image audit found a **remaining clock-helper difference**:
shipped SerDes AHB/MBUS objects have feature bit8, and their same-register
helper ORs auxiliary constants `0x010000ff` at CCU offset `0x5c0` and
`0x41055800` at `0x5e0`, besides the known gate masks. This is pinned from
object bytes/RELA and the instruction pair at `0xffffffc0089fb6e0`, not
inferred from secondary BSP labels. The saved baseline AHB word
`0x110103ff` already contains the first constant; no matching saved MBUS word
at `0x020025e0` was found. The earlier proven-baseline read-only inventory
also reported both `ahb-serdes` and `mbus-serdes` hardware-enabled with zero
Linux references (`a733-serdes-readonly-supplier-inventory.log`). This narrows
the simple access-gates-off hypothesis for that baseline, not the whole-bank
modifier question or another artifact's sequencing. Register meanings,
necessity and causal relevance remain unresolved. Do **not** blindly copy those multi-bit constants or call
successful CCF votes proof that the full shipped access sequence was matched.
No CCU changes were made for this observation. Reproduction:
`artifacts/tmp/a733-serdes-access-clock-modifier-proof.py` and corresponding
`artifacts/logs/a733-serdes-access-clock-modifier-proof.{log,json}`.
The main CCU-probe decompilation initially merged sleep-init because IDA lacked
`panic` noreturn; it was explicitly trimmed/reanalyzed. Only the corrected
outputs are usable; the old output is marked invalid.

The follow-up init-data scan independently pinned `hw+16 -> init` and
`init+48 -> core.flags` against shipping `__clk_register`. SerDes AHB/MBUS
init flags are `0x8`, causing their gate initialization to skip the default
disable path; `serdes-phy-cfg` flags are `0x4`, and `usb2-mf` flags are zero.
These are **CCF init flags**, not the separate common feature bit8 (`0x100`).
They reinforce the distinction between inherited access gates and later PHY
configuration, without proving another consumer's runtime ordering or
justifying an early 100-MHz write. Reproduction:
`artifacts/tmp/a733-serdes-clock-init-flags-proof.py`; matching registration
and gate-initializer instruction files are under `artifacts/logs/`.

### Real-framework UML follow-up (still offline)

The separate `debug/a733-serdes-uml-offline-20261012` checkpoint `88bdf4aab`
adds only UML test scaffolding on `3df3282f9`; the provider source remains
byte-identical (SHA256
`e38824e824a3e1f89f33d3fbc0fbaf911343d0d9db0cf1e58d8e64178c10065f`).
**Ten cases passed executing actual Linux CCF, reset-control and regulator
consumer frameworks** with synthetic clocks/regulator/reset actors and a
registered UML `logic_iomem` RAM backend. IO callbacks check prerequisites
at each read/write. Cases cover gated/control restoration, always-on rail
retention, voltage rejection, reset/rail/compound cleanup failures, rejected
gate writes with verified retry, failed gate restoration with persistent
retry blocking, and inherited clock-enable state. Lockdep/atomic-sleep debug
were enabled; full captured output has no warning, BUG/Oops or matching
lock/sleep diagnostic. W=1 object and strict checkpatch also passed cleanly.

Evidence: `artifacts/logs/a733-offline-uml-real-framework-kunit{,-raw}.log`,
`a733-offline-uml-framework-object-w1.log` and
`a733-offline-uml-framework-checkpatch.log`. Reproduction/config and bounded
claims are in that worktree's `README-a733-uml-lab.md`. SPDX validation added
`ply 3.11` to the isolated dtschema venv. Preserved earlier failures were a
software-reference field spelling error, invalid plain-RAM use of indirect
IO, and an unnecessary Kconfig select cycle; none involved the board.

This is stronger lifetime coverage, **not electrical/ARM64 hardware, real
CCU/PMA, probe/devres, suspend/retention or signature validation**. Low-level
actors and IO behavior remain simulations. No physical register range is
mapped, no host module loaded, and no new ARM64 bundle sealed/deployed.
The maintained integration and original sealed comparison pair are unchanged.
A clean-tip rerun passed all ten cases again; exact touched-file patch replay
and reverse checks passed on `3df3282f9`. Export:
`artifacts/tmp/a733-serdes-uml-framework-tests.patch`; replay metadata:
`artifacts/logs/a733-serdes-uml-test-replay.json`. Documentation refresh/check,
repository layout and all 55 factory checks also passed in
`artifacts/logs/a733-offline-uml-clean-tip-and-evidence-checkpoint.log`.
This isolated test patch is not part of the maintained ARM64 WIP series.

CCF balancing restores logical references, not necessarily the physical
state of an enabled firmware clock with zero Linux references. The host-C
harness does not execute full CCF/devres; UML extends the framework coverage,
but neither suite validates electrical clocks, retention or physical bus
fault behavior. At this offline checkpoint the gate-enabled ID comparison
remained unrun. The later, separately authorized matched hardened comparison
read **`00000000` in control and recognized `33313130` with gates enabled**;
see [the 2026-10-15 trial](2026-10-15-serdes-gate-comparison.md) for exact
artifacts, UART evidence and scope. No PHY init or SuperSpeed result follows
from that ID-only capture. Never compare
the old control Image with a newly hardened gate Image as otherwise-identical:
a changed pair requires both variants rebuilt and a fresh control capture
in a separately authorized hardware phase.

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
