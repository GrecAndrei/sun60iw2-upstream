# USB host investigation — 2026-10-09

## Live baseline

The owner powered the board back on into the previously validated
`7.2.9-a733-series-check-00016-g94deac78d3f7` image. UART and pinned SSH
reverified root UUID `6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf`.

`/sys/bus/usb/devices` was empty. Platform devices `4101000.usb`,
`4101400.usb`, `4200000.usb`, and `4200400.usb` had no driver bindings.
Only USB-core/HID registration was present in the kernel messages.
Evidence: workspace `artifacts/logs/a733-usb-before-enablement.log` and the
existing UART capture. This confirms a current-image gap, not a claim about
every earlier build.

## Configuration checkpoint

Source commit `368c9cb` and integration commit `2a3ab57b0` enable modular
EHCI/OHCI platform controllers, sun4i USB PHY, USB storage and SCSI disk
support, with explicit extcon, SCSI and input-event dependencies. Modular
loading permits controlled investigation after normal watchdog feeding is
established; module selection alone does not guarantee that ordering.

Image/DTBs/modules and AIC8800 checks passed. Initial host-only release:
`7.2.9-a733-usb-host-20261009T073835-00003-g2a3ab57b01ef`.
Full vermagic adds `SMP preempt mod_unload aarch64`.
Image SHA256: `17daf7784c6e1df6db0365dc3dc5d8a64cdb57cfbb14f2e3cc53afc304716241`.
DTB SHA256 is unchanged from the validated baseline:
`ff3d828b91878d4a4bf7dbc33404d56c82e29d65046ad0ddf68efa18a2d8a114`.

The maintained 16-patch export cleanly replays to the new integration tree.
This is replay coverage plus an integration build, not a new clean-replay
build or hardware-success claim. The previous export was archived by the
exporter. Source regressions (70), factory checks (55), layout, documentation
and whitespace checks passed.

The initial host bundle is sealed at workspace
`artifacts/builds/a733-usb-modular-initial/`. The snapshot helper now preserves
all modules listed by modules.order, not just the AIC8800 pair, rejects unsafe
paths, checks copied bytes and hashes all additional modules. The existing
OTA Wi-Fi installer still has a narrow module-install scope; do not assume
these additional modules are automatically installed or loaded by it.

## Primary vendor evidence and remaining investigation

Exact shipped Image SHA256:
`fa1f28e4e6b53dc5976e626d3d104f5ac94255bd2df3e5e676ebba50eab81f9a`.
Exact shipped DTB SHA256:
`d49dfb0b83234aa31f153348a7f6c92098642c780d5939a531f590a30cf97b77`.
The analysis ELF's extracted binary was byte-compared to the shipped Image;
it is a zero-VMA wrapper of those same bytes. Disassembly uses link base
`0xffffffc008000000`, confirmed by the companion System.map `_text` entry.

Vendor EHCI/OHCI nodes specify additional `res_dcap`, `usb_sys_ahb`, and
`msi_lite` clocks missing from the draft mainline controller nodes. Resolving
ARM64 RELATIVE relocations in the shipped Image's `sun60iw2_hw_clks` table
at `0xffffffc00966f008` (323 entries) maps DT clock indices as follows:

- `0xdd`: `usb_ref_clk`.
- `0xd8` / `0xdb`: `usb0_ehci_clk` / `usb1_ehci_clk`.
- `0x10b`: `res_dcap_24m_clk`.
- `0x42`: `usb_sys_ahb_gate_clk`.
- `0x3b`: **`msi_lite2_clk`**, not MSI_LITE0.

Vendor `open_clock` at `0xffffffc008ac2a34` calls `clk_prepare`
(`0xffffffc00866f0f4`) and `clk_enable` (`0xffffffc00866dbd0`) on multiple
clock handles. Vendor `sunxi_hci_set_siddq` at `0xffffffc008ac3390` changes
bit 3 at controller-relative offset `0x810`. The draft D1 PHY compatible is
not yet established as a complete A733 match; register bases, calibration,
clock gating/key semantics and OTG/host routing must be checked before loading.

Evidence: workspace `artifacts/logs/a733-usb-vendor-{evidence.sha256,clock-indices.txt,open-clock.disasm,siddq.disasm,phy-write.disasm}`.
Vendor 6.6 source is secondary explanatory material only; no BSP implementation
has been copied. Generic platform HCD drivers accept only four clock handles,
so simply appending every vendor clock is not a correct solution.

## Clock-wiring follow-up

The initial export subsequently passed a full clean-series build. Source
`c5d81c4` and integration `4eb9482db` then added explicit USB system AHB and
MSI-lite2 dependencies, moved the common USB reference clock to the PHY,
and assigned each OHCI clock to the independent 24 MHz source divided by two.
The A733 OHCI binding permits the four clocks supported by the generic driver.
No CPU, DDR or PLL rates were changed.

UUID-verified read-only inspection at the DT-defined CCU base `0x02002000`
found `0x5c0 = 0x110103ff`, `0x5a4 = 0x30001`, `0x1a00 = 0x8`, and
both OHCI control registers zero. Thus firmware currently leaves the USB
system/MSI-lite2/calibration gates on. The unassigned OHCI clocks resolve to
11,076,923 Hz in clk_summary, not 12 MHz. Evidence:
`artifacts/logs/a733-usb-baseline-clock-state.log`. An earlier read used an
incorrect adjacent base; its separately named wrong-base log is not CCU evidence.

The clock-corrected Image/DTB/modules build, snapshot, 71 source regressions,
55 factory checks, OHCI schema and targeted actual-DTB USB host/PHY schema
checks passed. The maintained export cleanly replays to the corrected tree.
Bundle: `artifacts/builds/a733-usb-clock-corrected/`; release
`7.2.9-a733-usb-host-20261009T081554-00004-g4eb9482db71a`.
This still inherits firmware calibration-gate state; explicit calibration
ownership and complete A733 PHY compatibility remain follow-up work.

The planned guarded trial suppresses automatic promotion, stages additional
modules in an isolated lab module root, and blocks host0 binding before any
module load. Initial testing is host1-only with the normal 16-second watchdog
active. No USB media will be written. Both the validated 7.2.9 boot set and
exact 7.1.3 fallback must be backed up before deployment.

## Guarded host1 hardware trial

The initial configuration-only build was not deployed. The corrected `4eb9482db`
bundle was subsequently trial-booted with automatic promotion suppressed.
Exact Image SHA256: `d475da9d899f8425836bf15ac3256b7dde7e260cda65a8d61cbee600e0ae0d60`.
Exact DTB SHA256: `a73c4d8cb517ec0b0b1a09210c391b268f4dcb3e56ded7fc10463fb766fa757c`.
Boot ID: `4b812290-6fe0-479b-a902-d94846bcd623`.

A tooling restart had dropped the old UART reader before this boot; initial
boot UART coverage is missing. A single-reader PTY console was re-established
at `artifacts/logs/uart/a733-uart-20261009T084120.951526Z.log`. Its trusted
userspace output verified release, root UUID, DHCP address `.224`, trial
command line and normal watchdog feeding. The complete kernel boot messages
were retained separately through dmesg. No host-key checks were bypassed.

After preflight checked the attempted guard and pending state, host0 bindings
were blocked and host1 PHY/EHCI/OHCI modules loaded under UART/watchdog
supervision. EHCI/OHCI bound at `4200000.usb` / `4200400.usb`, IRQs 414/415.
Both root buses appeared; an actual `1a40:0101` USB 2.0 hub enumerated at
480 Mb/s. A USB flash drive subsequently enumerated through hub downstream
ports `1-1.3` and `1-1.1`. Physical connector mapping has not been established.

The 3,963,904-sector USB disk and both partitions were unmounted and explicitly
made read-only. A bounded 8 MiB direct read to /dev/null passed (0.518 seconds).
No files were copied from it and no USB media writes were performed. This is
storage/DMA transfer evidence, not sustained performance or filesystem testing.
A concurrent bounded Wi-Fi/watchdog check passed 40/40 gateway replies,
zero loss, 2.056 ms average, unchanged boot ID and active 16-second watchdog
with 15-second PID1 feeding. No services failed.

All 13 ordered modules were installed with full vermagic and copied-hash
checks. The controlled host1 service was installed/enabled and passed an
idempotent start; an autoload blocklist keeps PHY/controller loading behind
the watchdog check. Fallback kernels without the modules skip this service.
The candidate was then promoted using the normal commit service after exact
trial hashes were checked; the temporary promotion-suppression drop-in was
removed. Normal reboot persistence is still pending.

The OHCI clock is 12 MHz, but an unsupported assigned-rate operation emitted
`-22` during probe. The next source revision removes assigned-clock-rates and
retains the explicit SYS_24M parent with its fixed divide-by-two predivider.
Host0 is disabled in the next board DTS until its routing is validated.
Neither change has yet been hardware-tested. HID/peripheral coverage beyond
the observed storage device, full PHY calibration ownership and whole-board
validation remain open.

Evidence: workspace `artifacts/logs/a733-usb-{clock-guarded-deployment,host1-runtime,storage-enumeration,storage-read-only,host1-wifi-watchdog-soak,persistent-service-install,host1-promotion}.log`.
Coherent pre-trial backup:
`artifacts/backups/a733-before-usb-trial-20261009T082553/`.
The exact 7.1.3 fallback also remains on-board at `/boot/a733-preserved-7.1.3/`;
the current rollback slot retains the proven pre-USB 7.2.9 boot set.

## All-host scope and confirmed connector wiring

The owner requested all USB hosts, not just the initial host1 baseline.
The official download page now exposes the V1.3.2 schematic dated 2026-01-09.
Workspace copy: `artifacts/re/opi4pro-v1.3.2-schematic.pdf`, SHA256
`94870b7c131a551821ed15c3450a221dcab8999099a140b18941048af67cda08`.
Source: official schematic Drive folder `1eb7S3xMriPHYjE6dfLSS5q-cSjVXvbQw`,
file `1uBjcmxtbsLXRwO0SNQnwHng_JTqoSl7X`. PDF page 20 (drawing sheet 21)
shows:

- USB1 feeds FE1.1s hub U92; downstream ports 1 and 3 feed the two USB2 sockets.
  This agrees with both downstream addresses observed during the storage trial.
- USB0 D+/D- feed the USB2 connection of the upper USB3 Type-A socket.
- USB2 D+/D- feed the lower USB2 socket in the USB3/USB2 connector stack.
- Combo0 SuperSpeed lanes feed the upper USB3 socket.
- Both sockets in that stack share U24 power switching: PB7/PWR_EN1 low
  enables VCC5V0_USB30. The shipped DTB independently agrees: regulator
  phandle `0xc0`, GPIO bank B pin 7, active-low.

Thus an earlier Type-C/data-role concern was not a verified wiring fact;
host0 is needed for USB2 fallback in the USB3 Type-A socket. Actual board
revision has not been read from PCB markings. PB7 is unclaimed in the live
Linux pinctrl view. The next host0 trial adds the corresponding GPIO-controlled
VBUS supply but retains the startup policy's host0 bind block until an explicit
guarded test. Vendor `open_clock` at `0xffffffc008ac2dac` clears bit 0 of
controller-base + `0x420`; this agrees with the upstream D1 PHY HCI-route
operation at PHY-base + `0x20`.

USB3 is a separate DWC3 controller at `0x06a00000`, requiring USB2 PHY
`0x06b00000`, combo0 Cadence PHY, clocks/resets and power domain 8.
Linux 7.2.9 already provides an A733-compatible PCK600 power-domain driver;
Cadence PHY register/initialization compatibility still needs evidence.
No host0 or SuperSpeed success is claimed yet.

### Host0 offline checkpoint, 2026-10-11

Source commit `1abd3cd` and integration commit `17bba9198` add host0 VBUS
and enable its DTS nodes for controlled trials; the maintained startup helper
still blocks host0 binding. The owner requested shutdown before these trials.
UART confirmed `[ 4038.803180] reboot: Power down` following filesystem
unmount and sync; UUID, clear guard and absent pending state were checked.

All 75 readiness regressions, factory/layout/documentation checks and
whitespace checks passed. The refreshed 16-patch WIP export replayed to the
exact committed integration tree. Image/DTBs/modules and AIC8800 skeleton
compile succeeded. Sealed bundle: `artifacts/builds/a733-host0-trial/`.

- Release: `7.2.9-a733-host0-20261011T124926-00006-g17bba91987fe`.
- Image SHA256:
  `9cd83acac4640cb6304a7a3bc60710ab13d431d4b30c1a5273ad1cafba1ab0bc`.
- DTB SHA256:
  `1f2e41f0a3a96735c354669299d025d1ef3238534ce6e942b1b257e9e96aa481`.
- Full vermagic: release above plus `SMP preempt mod_unload aarch64`.

Logs: `artifacts/logs/a733-host0-build.log`,
`a733-host0-export-replay.log`, and `a733-usb-host0-source-regressions.log`.
The complete processed schema cache was rebuilt. The first targeted validation
used `|` separators incorrectly; dtschema uses colon-separated substring
selectors, so its empty output is not validation evidence. The corrected run
uses `generic-ehci:generic-ohci:allwinner,sun4i-a10-usb-phy:fixed-regulator`;
it passed with no diagnostics. Its transcript is
`artifacts/logs/a733-host0-dtb-validation-corrected-selector.log`.
This is targeted validation only, not whole-board schema coverage.

This bundle is not deployed or hardware-tested. Pending: guarded deployment
with all matching modules and rollback metadata, explicit host0 binding, socket
storage validation and USB3 PHY enablement.

### Host1 persistence after owner power-on, 2026-10-11

UART captured the original promoted corrected host1 kernel booting; DHCP
returned `192.168.50.224`, verified through trusted UART with the designated
root UUID before pinned SSH use. Boot ID:
`35792cd0-943b-4f65-82ef-c68c9fa8f503`.
`a733-usb-host.service` automatically completed, both host1 HCDs bound, and
hub `1a40:0101` returned at 480 Mb/s. Host0 remained unbound.
OHCI1 was 12 MHz; watchdog state/timeout/feeding remained active/16 s/15 s.
Guard was clear, pending trial absent, no failed units reported, and both
Image/DTB hashes matched the previously tested corrected bundle exactly.
Log: `artifacts/logs/a733-host1-reboot-persistence.log`.
This confirms service/module persistence for that bundle, not host0 or USB3.

### Guarded host0 root-bus trial, 2026-10-11

After verified coherent backup
`artifacts/backups/a733-before-host0-20261011T125418/`, the sealed host0
bundle above was deployed with matching module package and preserved original
rollback metadata. Normal promotion was suppressed with a temporary commit
service condition. Trusted UART confirmed the trial release, root UUID and
new DHCP `192.168.50.57` before pinned SSH reconnection. Trial boot ID:
`1d9ea6e1-853e-4549-9e6a-00903d1e936e`.

All 13 ordered modules were installed with full-vermagic/hash checks. Host1
was restored first. An explicit bounded lab bind then cleared only the known
host0 driver overrides and bound EHCI0/OHCI0 with watchdog active, 16 s timeout,
15 s feeding, pending trial and attempted marker verified first. Both hosts
now expose four root buses. EHCI0/OHCI0 IRQs are 416/417; host1 IRQs are
414/415. Both OHCI clocks are 12 MHz. The GPIO-controlled `usb30-vbus`
regulator reports enabled at 5 V (nominal software state, not voltage measured).
No failed units were reported and the previous assigned-rate warnings were
absent from USB probe messages.

Exact trial Image/DTB hashes matched the sealed bundle. Evidence:
`artifacts/logs/a733-host0-{guarded-deployment,postboot-module-install,controlled-bind,runtime}.log`;
UART capture `artifacts/logs/uart/a733-uart-20261011T125008.970435Z.log`
and its exact-byte `.raw` companion. Host0 physical-device data transfers
passed subsequently: the owner attached the test stick on `usb3/3-1` beneath
`4101000.usb`, directly establishing host0's physical data path. Disk and both
partitions were verified unmounted and explicitly marked read-only before an
8 MiB direct read to `/dev/null`: 0.519044 s (about 16.2 MB/s). No filesystem
mounts or media/file writes were performed. Evidence:
`artifacts/logs/a733-host0-storage-{enumeration,read-only}.log`.
This is a bounded transfer, not sustained throughput qualification.
A bounded concurrent Wi-Fi/watchdog check passed: 40/40 gateway replies,
zero loss, 1.372 ms average, unchanged trial boot ID and all four HCDs still
bound; log `artifacts/logs/a733-host0-wifi-watchdog-soak.log`.
After peripheral evidence, source commit `141e13b` extended maintained startup
to initialize host1 first and then explicitly bind host0 with a 10-second
per-probe bound. Startup remains gated on normal watchdog state/feeding;
legacy DTBs without verified host0 VBUS remain host1-only. Foreign overrides
are refused, already-bound expected HCDs are accepted for idempotency, and
probe timeout requests recovery reboot. Helper regressions, factory/layout,
documentation and whitespace checks passed before installation. Unit verification
and an idempotent service restart passed on the board.

The temporary promotion suppression was removed; the normal OTA commit service
promoted the exact tested Image/DTB and cleared pending/guard state. A normal
reboot then returned boot ID `4ac459df-f440-4e09-a2ea-b4967aaece87` and both
USB2 host pairs loaded automatically. The stick returned on host0 at 480 Mb/s;
it was again verified unmounted and marked read-only before another 8 MiB read.
A second 40/40 Wi-Fi check passed with zero loss and 1.411 ms average; watchdog
feeding and all HCD bindings remained intact. No failed units or trial command
line remained, guard was clear and pending/suppression absent.
Evidence: `artifacts/logs/a733-both-usb2-hosts-{persistence-install,postreboot-validation}.log`
and `a733-host0-promote-normal-reboot.log`, plus the same persistent UART capture.
The rollback slot retains the exact working host1-only Image and matching
modules; the separately preserved 7.1.3 fallback remains intact.
USB3/DWC3 remains separate and disabled.

The owner requested elimination of manual DHCP edits. Existing mDNS support
already resolves static hostname `a733` as `a733.local`. The workstation alias
now uses `HostName a733.local`; its pinned `HostKeyAlias a733-board`, strict
verification and known-hosts file remain unchanged. Pinned SSH through mDNS
verified the root UUID and release after reboot. Evidence:
`artifacts/logs/a733-mdns-pinned-ssh-verification.log`.

### USB3 PHY comparison evidence

Focused shipped-kernel disassembly is retained in
`artifacts/logs/a733-usb3-vendor-combo0-init-focused.disasm`,
`a733-usb3-vendor-combo0-param-config.disasm` and
`a733-usb3-vendor-u2-probe.disasm`. Symbols were resolved using the matching
shipped Image/System.map, not the secondary BSP source.
At `0xffffffc008aba110`, combo0 init calls `combo0_usb_param_config`
(`0xffffffc008ab74f0`), followed by `combo0_usb_phy_reset`
(`0xffffffc008ab4da4`). Parameter configuration performs 16-bit writes:
relative offsets `0x44`, `0x54`, `0x58` receive `0x1a`, `0x34`, `0xda`.
These offsets correspond to doubled Cadence Torrent register indices
`CMN_SSM_BIAS_TMR`, `CMN_PLLSM0_PLLPRE_TMR`, `CMN_PLLSM0_PLLLOCK_TMR`.
This is a useful register-layout lead, not proof that a generic Torrent
compatible or its existing reference-clock tables can be used unchanged.
The Allwinner top-level wrapper/reset, clock selection, USB2 PHY/calibration
and shared display lanes still need independently matched ownership.
