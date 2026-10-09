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

The initial USB candidate has **not been deployed**. The board remains on the
validated baseline with normal watchdog feeding; the proven fallback bundles
are unchanged. Proceed with the clock/PHY evidence work before a guarded trial.
