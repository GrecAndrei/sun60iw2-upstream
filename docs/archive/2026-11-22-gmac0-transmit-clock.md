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
