# A733 GMAC0 transmit-clock analysis, 2026-11-22

## Result and scope

Offline analysis only; the board was not accessed. The guarded 2026-11-19
GMAC210 trials stalled in DWMAC DMA software reset. The shipped image, board
schematic and upstream PHY driver point to one missing input: the Orange Pi 4
Pro MAC takes its RGMII transmit clock from the YT8531C CLKOUT pin, but
upstream `yt8531_probe()` turns that output off unless the PHY node sets
`motorcomm,clk-out-frequency-hz`. Two sealed DTB candidates add that
property. Neither has been booted, so this does not establish a cause, DMA
reset, link or traffic. Board evidence is required before integration.

## Prior trial (2026-11-19) in brief

Local record: `artifacts/experiments/a733-gmac210-trial-evidence.md` (paths
here are workspace-relative). The experiment worktree
`artifacts/experiments/a733-gmac210-trial/` is integration
`11a1a6836c64218cc221777ab78dcd779ff22679` plus an uncommitted GMAC210 path in
`dwmac-sun55i.c`, GMAC0 DT nodes and a read-only diagnostic in `motorcomm.c`.
All trials used Image
`411509cbf7e3bf4b8b3dd184db5507832cce393f5a8ff8f13f5c46c478b0c017` and were
not promoted. Results:

- Disabling DC1SW1/DC1SW2 cut board power, so both are kept always-on.
  DC1SW2 also feeds the SD card.
- Pin function `rgmii0`: MDIO reads PHY ID `0x4f51e91b` (YT8531) at
  address 1 and binds the upstream driver.
- The wrapper register at `0x04508000` reads `0x00011145`: RGMII, transmit
  clock select `01` (external), TX 12 taps and RX 10 taps, the same as the
  vendor kernel.
- `ip link set end0 up` fails with `Failed to reset the dma`;
  `DMA_BUS_MODE.SWR` stays set. Keeping the PHY PLL and RXC on, enabling the
  CCU `gmac0-phy` gate, and lowering drive strength did not change this.
  No cable was attached in any trial.

## Evidence

### Vendor MAC glue selects an external transmit clock

`sunxi-stmmac.ko` SHA256
`5b038d34e7256d42bafc3760d9e5ce2409f247450af9219cc4d9fd9e325b5a6c`,
`sunxi_dwmac200_set_syscon` at `0x134` (IDA decompile saved in
`artifacts/re/gmac0-clock-2026-11-22/sunxi-stmmac.ko.decompiled.c`):

- For RGMII modes with the `aw,rgmii-clk-ext` flag it writes `5` and logs
  `RGMII use external transmit clock`.
- Otherwise it writes `6`, the internal clock.

Shipped DTB `d49dfb0b...` sets `aw,rgmii-clk-ext` on GMAC0. Upstream
`dwmac-sun55i` (A523 GMAC200) uses the internal selection. The trial matched
the vendor value.

### The external clock is the PHY's CLKOUT

The Rev 1.3.2 schematic (`artifacts/re/opi4pro-v1.3.2-schematic.pdf`, SHA256
`94870b7c...`) shows the path on two pages:

- Page 19: YT8531C pin 35 `CLKOUT` (net `CLK125`) runs through R6710
  (100R) to `GMAC1_MCLKINOUT`, then to `RGMII1-CLKIN-125M`. The page labels
  it "MAC <---- PHY" and gives a 3.3 V/1.8 V termination table.
- Page 7: `RGMII1-CLKIN-125M` connects to SoC `RGMII0-CLKIN`, PH3. PH3 is in
  the 16-pin `rgmii0` group (PH0–PH15) that both the shipped DT and our DT
  mux.

Crops are in `artifacts/re/gmac0-clock-2026-11-22/`. The schematic is
secondary evidence; the board revision was not checked physically.

### Vendor PHY driver programs 125 MHz CLKOUT; upstream disables it

Shipped `motorcomm.ko` SHA256
`12737e7843afaf4fc9100004744c77be5e97d028d11b2874118f0bf00c6b3699`,
`genphy_config_init` at `0x730`. For ID `0x4f51e91b`:

- `0x774`–`0x7b0`: writes ext `0xA012 = 0x00d0` through regs `0x1e`/`0x1f`.
- `0x7b4`–`0x7cc`: waits 100 ms.
- `0x7dc`–`0x804`: reads it back and requires `0xd0`.
- Then clears ext `0x27` bit 15 and sets ext `0xc` bits 2:1.

The binary contains no write to `0xA001` or `0xA003`.

The YT8531 datasheet (copy and SHA256 in the evidence directory) defines ext
`0xA012`. The reset value is `0xc8`: 25 MHz from the reference clock. `0xd0`
means `En_sync_e`=1, `Clk_fre_sel`=125 MHz, source = internal 125 MHz PLL,
and `En_sync_e_during_lnkdn`=0.

Upstream `yt8531_probe()` behaves as follows:

- Without `motorcomm,clk-out-frequency-hz`, it clears `En_sync_e`, which
  disables CLKOUT.
- With `125000000`, it modifies bits 6, 4 and 3:1 and keeps bit 7's reset
  value, which produces exactly `0xd0`.

The Orange Pi Zero3 (H618 + YT8531C) uses that property upstream.

The 2026-11-19 trial DTs never set the property, so Linux disabled CLKOUT
while the MAC was set to use it. A DWMAC software reset cannot complete
while a clock input is missing. This is the leading explanation, but it is
not proven.

### Delay strap difference (traffic, not DMA reset)

Schematic page 19 straps (secondary evidence):

- `RXD0`/`RXDLY` is pulled up to the internal 1.8 V: 2 ns PHY RXC delay.
- `TXDLY` and `PLLOFF` are pulled down.

The vendor driver leaves `0xA001`/`0xA003` at their strap and reset values,
so on the vendor kernel the PHY adds RX delay. Upstream, with
`phy-mode = "rgmii"`, `ytphy_rgmii_clk_delay_config()` clears
`Rxc_dly_en` and the `0xA003` delay fields. That is a second difference from
the vendor timing, independent of DMA reset.

## Sealed candidates

Both derive from sealed `artifacts/builds/a733-gmac210-rxc-diagnostic` with
release `7.2.9-a733-gmac210-trial-00017-g11a1a6836c64-dirty`. Image,
System.map, Module.symvers, config and every other module are byte-identical
to it. Only the DTB and `motorcomm.ko` differ.

`motorcomm.ko` SHA256
`033a7b804f3e1a70040416108577c150d6ff5bfb18d4ab38178071b1ff2922e2` adds
temporary read-only diagnostics:

- `strap diagnostic: a001 a003 a012` at probe, before Linux writes.
- `RXC diagnostic: a001 000c 0027 a012 a003` after `config_init`.

| Bundle | DTB SHA256 | DT change from rxc-diagnostic |
| --- | --- | --- |
| `a733-gmac210-clkout125` | `ea7fb9c4af74df871d030da74e6a277858ada55082663c75e337222d0ac8a0df` | PHY `motorcomm,clk-out-frequency-hz = <125000000>` only |
| `a733-gmac210-clkout125-vendor-delay` | `508965889cc588a824daa18bc280468e8d4887e42a064168411889c27cac3bff` | The above, plus `phy-mode = "rgmii-id"` and PHY `rx-/tx-internal-delay-ps = <1900>/<150>`, reproducing strap `Rxc_dly_en` and `0xA003` reset TX value 1 |

Bundle `SHA256SUMS` digests:

- `a733-gmac210-clkout125`:
  `44ab863af20c8c074fa3e30a0576aeed0c4e33cd34f5c01004f833853ec0c068`
- `a733-gmac210-clkout125-vendor-delay`:
  `5372f76f66f6a6bfbc9e27ea2dc8b3324e1621e8211ca5c36506bc37077f99b9`

The decompiled DTB diffs were checked. Build log:
`artifacts/logs/a733-gmac210-clkout125-build.log`.

## Board plan

The helpers are `artifacts/tmp/a733-gmac210-clkout125-{stage,probe}.sh`;
shellcheck 0.11.0 reports nothing at warning level.

1. Let the USB3 default boot set come up and clear the guard.
2. Stage `a733-gmac210-clkout125` with the stage helper and boot the trial.
3. Run the probe helper in the trial boot, first without a cable.
   - It records the strap and post-configuration PHY registers and the open
     result.
   - It fails hard on `Failed to reset the dma`.
   - With `En_sync_e_during_lnkdn` = 0, CLKOUT may still stop while the link
     is down. If reset still stalls without a cable, repeat with a cable to a
     link partner before changing other variables.
4. If DMA reset passes, test link and traffic. Use `PEER=` for a ping to a
   directly cabled host. Try the `vendor-delay` candidate if traffic fails or
   shows errors.
5. Roll back between candidates. Never promote either candidate
   automatically.

## Open items before integration

- The GMAC210 glue hardcodes the external transmit clock. Upstream it needs
  a binding decision (DT property or compatible data) and a review of the
  MAC-plus-PHY delay split.
- The diagnostic `motorcomm.c` reads are temporary and must not be
  integrated.
- GMAC1 is unused on this board and stays disabled.
- The board has no MAC address source yet; a random address is expected.

## Board validation — 2026-11-22

Board access was restored with direct Ethernet cabling to the host USB 2.0
Realtek `r8152` adapter (`enp0s20f0u1`, 480 Mbit/s USB link, 1000Mb/s Full
physical link to YT8531) and persistent UART capture
`artifacts/logs/uart/a733-uart-20261122T183417.216519Z.{log,raw}` (still live
during capture; no final whole-file digest assigned while recording).

### Diagnostic candidates (A/B proof)

1. **`a733-gmac210-clkout125`** (DTB `ea7fb9c4…`, `phy-mode = "rgmii"`,
   `motorcomm,clk-out-frequency-hz = <125000000>` only):
   - Boot ID `8c53f8e5-770c-4062-a113-24139f0caead`.
   - `strap diagnostic: a001=8120 a003=00f1 a012=00c8` (confirms power-up RX
     delay strap bit 8 on `0xA001`, TX delay `1` on `0xA003`, CLKOUT at 25 MHz
     ref default on `0xA012`).
   - `RXC diagnostic: a001=8020 000c=8000 0027=6810 a012=00d0 a003=00f0`
     (`0xA012=0x00d0` matches vendor; `phy-mode = "rgmii"` cleared `0xA001`
     bit 8 and `0xA003` bit 0).
   - DMA reset passed with zero errors; `end0` reached `1Gbps/Full`.
   - IPv6 link-local ping failed 100% in both directions (10/10 lost each way);
     `ethtool -S end0` reported `mmc_rx_framecount_gb: 3`, `mmc_rx_crc_error: 3`
     (100% RX CRC errors) and host `enp0s20f0u1` received only 1 of 21 TX frames,
     confirming RGMII clock-data phase misalignment.
   - Rolled back cleanly to `7.2.9-a733-usb3-default` (boot ID
     `b34d3202-ef6e-497d-9659-c479b52ade21`).

2. **`a733-gmac210-clkout125-vendor-delay`** (DTB `50896588…`, `phy-mode = "rgmii-id"`,
   `rx-internal-delay-ps = <1900>`, `tx-internal-delay-ps = <150>`):
   - Boot ID `a1c57bcb-f08e-4606-80b8-50bf903db61d`.
   - `RXC diagnostic: a001=8120 000c=8000 0027=6810 a012=00d0 a003=00f1`
     (preserves strapped `0xA001`/`0xA003` and sets vendor `0xA012=0x00d0`).
   - DMA reset passed with zero errors; RX CRC errors dropped to zero.
   - After link settled at `1Gbps/Full`: 20/20 board→host pings (0.358 ms avg),
     30/30 host→board pings (0.318 ms avg), 30/30 full-MTU 1452-byte pings
     (0.395 ms avg), 20/20 pings with EEE active (0.352 ms avg) — all 0% loss.
   - 32 MiB random SHA256-verified SSH stream over `end0` (`4d45dfb659ee6ab6…`,
     27.6 MiB/s) and 128 MiB bidirectional raw IPv6 TCP (356.9 Mbps host→board,
     356.9 Mbps board→host, capped by the host `r8152` USB 2.0 480 Mbit/s link)
     passed with 0 RX errors, 0 RX CRC errors, and 0 TX errors across ~360 MB
     (123,942 RX / 158,308 TX packets; 101,355 interrupts on GICv3 204).
   - Rolled back cleanly to `7.2.9-a733-usb3-default` (boot ID
     `c8033007-9e6a-419b-9edd-2a00de4711f8`).

### Clean integrated build trial (no diagnostic patches)

The experimental glue was replaced with clean integration commit `7b9c308e5deb`
in `kernels/a733-v7.2.9`:

- Dedicated DT binding `Documentation/devicetree/bindings/net/allwinner,sun60i-a733-gmac210.yaml`
  with boolean `allwinner,rgmii-clk-ext`, optional 5-bit `tx/rx-internal-delay-ps`
  (0–3100 ps, 100 ps steps), and optional `mac`/`phy` supplies and `phy` clock.
- Clean `dwmac-sun55i.c` variant support for `allwinner,sun60i-a733-gmac210`
  (MII, RMII, and RGMII internal/external TX clock). No modifications to
  `drivers/net/phy/motorcomm.c`.
- Board/SoC DTS cleanup (`rgmii0` pinmux @ 20 mA, `CLK_GMAC0_PHY`, AXP8191
  `dcdc1`/`dc1sw1`/`dc1sw2`, `phy-mode = "rgmii-id"`, YT8531 125 MHz CLKOUT and
  1900/150 ps internal delays) and modular `STMMAC`/`DWMAC_SUN55I`/`MOTORCOMM_PHY`
  in `sun60iw2_defconfig`.
- Schema validation: `dt_binding_check` and `CHECK_DTBS=y` (`dt-validate 2026.9`
  in `artifacts/tools/dtschema-venv`) passed with zero warnings on both
  `sun60i-a733-orangepi-4-pro.dtb` and `sun60i-a733-orangepi-4-pro-usb2-trial.dtb`.
- Sealed bundle: `artifacts/builds/a733-gmac210-20261122`
  - Release: `7.2.9-a733-gmac210-20261122-00018-g7b9c308e5deb`
  - Image SHA256: `43f7f04e82e842f2e9ce7220dbb038b48f24d7777db7c0df68865553669c385b`
  - DTB SHA256: `46615ff481550ef565eb6743e48f2af286f0e04240bcf44fe23f129d75999de1`
  - `SHA256SUMS` digest: `ed5c31b36c9e5f33868a4ccb87a6a7c8000b4a33d3831f0998fd8851699c1e0f`
- Maintained WIP export refreshed to 20 patches (`expected_tree`
  `20376bb4c786f36e40bfabee9e25f398538a1a1b`) and verified with exact replay
  equality (`check-a733-patch-series.py`).

Guarded hardware trials of `a733-gmac210-20261122` (not promoted; board
restored to `7.2.9-a733-usb3-default` after each trial):

1. **Full traffic trial** (boot ID `e011694b-5c59-47cb-bd33-6fd88444230c`):
   - Verified `GMAC210_CFG` (`0x04508000`) = `0x00011145` (read-only `/dev/mem`).
   - Stock upstream `motorcomm` bound YT8531; `end0` linked immediately at
     `1Gbps/Full` with `EEE status: enabled - active` and **zero link flaps**.
   - Pings: 30/30 host→board (0.312 ms avg), 30/30 full-MTU 1452-byte
     host→board (0.410 ms avg), 30/30 board→host (0.342 ms avg) — all 0% loss.
   - 32 MiB random SHA256-verified SSH transfer directly over `end0`: PASS
     (`fc9aa430acc09a31e158f5f9722361ef2a2e039305a1e25fd93691cc35747043`).
   - 128 MiB bidirectional raw IPv6 TCP over `end0`: 356.4 Mbps host→board /
     357.1 Mbps board→host (host USB 2.0 adapter limited).
   - Final `end0` counters: 178.4 MB RX (122,256 packets), 145.6 MB TX
     (131,740 packets), **0 RX errors, 0 RX CRC errors, 0 TX errors, 0 drops**,
     97,094 interrupts on GICv3 204, watchdog `active`, thermals 55.1–57.6 C.
   - Clean rollback to `7.2.9-a733-usb3-default` (boot ID
     `d4461b47-9775-4539-bda5-f4ae5d17dfc1`).

2. **Unattended boot-time auto-probe trial** (boot ID
   `64f4a991-1c06-4a3c-976f-afc3aae3a44d`, `/etc/modprobe.d/a733-gmac210-trial.conf`
   moved aside):
   - udev auto-loaded `dwmac-sun55i` at `t=25.6 s` and renamed `eth0`→`end0`
     without hanging boot.
   - `ip link set end0 up` reached `1Gbps/Full` with zero flaps; 10/10
     board→host pings passed (0% loss, 0.429 ms avg, 0 RX/TX errors).
   - Clean rollback to `7.2.9-a733-usb3-default` (boot ID
     `4f311bc8-8e87-426d-9e5d-0163e08ad4f9`, OTA trial state cleared, guard
     sector `00 00 00 00`, watchdog `active`).

### Remaining limitations

- Tested over a direct cable to a USB 2.0 `r8152` host adapter (~357 Mbps host
  ceiling); full 1 Gbit/s wire-rate saturation against a native gigabit peer is
  not yet measured.
- No-cable `ip link set end0 up`, router/switch DHCPv4, 10/100 Mbit/s fallback
  traffic, and suspend/resume were not tested.
- Random MAC address on `end0` (no persistent board MAC source wired yet).
- GMAC1 stays disabled (unused on Orange Pi 4 Pro).
- The clean build was validated as a guarded trial only and was not promoted;
  the board remains on the sealed `7.2.9-a733-usb3-default` normal boot set.
- Follow-up validation (no-link DMA reset, 100/10 Mbit/s fallback, live DHCPv4,
  persistent `end0` MAC `b6:6f:62:f1:d9:88`, `gmac1` DT cleanup, and guarded
  promotion of the integrated `a733-bt-20261122` bundle) is recorded in
  [`2026-11-22-a733-platform-bt-dvfs-promotion.md`](2026-11-22-a733-platform-bt-dvfs-promotion.md).
