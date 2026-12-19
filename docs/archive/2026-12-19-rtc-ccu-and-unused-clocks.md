# A733 RTC clock controller, the real unused-clock pass, and plain systemd — 2026-12-19

## Scope

This record covers the last two items of the remaining-workaround inventory in
the [`clk_ignore_unused` record](2026-12-19-clk-ignore-unused-trial.md):

- the `init=/sbin/a733-boot` wrapper, replaced by plain systemd;
- the `a733-serdes-ref-lab` gate, replaced by the RTC clock controller's
  `CLK_HOSC_SERDES0`.

Registering the RTC clock controller showed that the earlier
`clk_ignore_unused` retest had not covered the main and R CCU clocks. That
section corrects it.

Board: Orange Pi 4 Pro. The root UUID `6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf` was
checked before each deployment.

## Plain systemd instead of `a733-boot`

The wrapper only ran the Wi-Fi bring-up before `exec /sbin/init`.
`aic8800-wifi.service` already runs the same script under systemd.

- **Finding.** A one-shot boot with no `init=` came up on the wrong DHCP
  address. udev's `99-default.link` (`MACAddressPolicy=persistent`) gave
  `wlan0` a machine-id MAC (`addr_assign_type` 3) before the service could set
  the SID-derived one. Once the link is up, the address cannot change (EBUSY).
- **Fix.** Add `/etc/systemd/network/10-aic8800-wlan.link`, which matches
  `Driver=aic8800_runtime_sdio` with `MACAddressPolicy=none`. The installer
  now ships it as `scripts/10-aic8800-wlan.link`.
- **One-shot retest.** The board came up on `192.168.50.166` with the SID MAC
  `ce:df:5a:34:fe:7f`.
- **Made permanent.**
  - `/boot/boot.cmd` and `boot.scr` were backed up as
    `*.bak-a733-boot-20261219-173128`. The `init=` argument was dropped and
    `boot.scr` rebuilt with host `mkimage`. Results: `boot.cmd`
    `b408965c93ed1279311d0ec18ad6a1e89f59dab9f9aef555f68655634dc53802`,
    `boot.scr` `896a180282b02020676384fab101ea2b0973b4a239068c312bc052ab8e3c2b5c`.
  - After a normal reboot: PID 1 is systemd, the system state is `running`
    with no failed units, and `hci0`, USB at 5000M/480M and Wi-Fi all work.
    systemd mounts `/tmp`, `/run` and cgroup2 itself.
- **Left on the board.** `/sbin/a733-boot` and `/init` remain but are unused.
  The installer no longer writes them, and `scripts/a733-boot.sh` is deleted.

## RTC clock controller

The A733 data in `ccu-sun6i-rtc.c` registers only through `rtc-sun6i`. That
driver needs the R329 fallback compatible and an interrupt, and
`CONFIG_RTC_DRV_SUN6I` was not set. So `rtc_ccu` never registered, and every
`<&rtc_ccu …>` user was an orphan: the main and R CCU `losc`/`iosc` inputs, the
pin controller and the SerDes reference.

Changes (integration `debug/a733-v7.2.9`, `84e3e7bc4..1fdaea48d`):

- **Device tree.**
  - The RTC node now matches the existing binding: compatible
    `"allwinner,sun60i-a733-rtc", "allwinner,sun50i-r329-rtc"`, the same
    pattern A523 uses for this vendor `rtc-v201` block.
  - It gets `interrupts = <GIC_SPI 196 IRQ_TYPE_LEVEL_HIGH>`, from the shipped
    vendor DTB (`d49dfb0b…`, `rtc@7090000`, `<0 0xc4 4>`), and `bus`, `hosc`,
    `ahb` and `ext-osc32k` clocks.
  - The board feeds it `dcxo26M` like the main CCU.
  - Aliases `rtc0 = &rtc_hym8563; rtc1 = &rtc_ccu;` keep the battery-backed
    HYM8563 as `rtc0`.
- **SerDes.** The board DTS drops its `serdes_ref` node and override, so `ref`
  is the SoC default `<&rtc_ccu CLK_HOSC_SERDES0>`. The lab driver, its
  binding, Kconfig entry and defconfig option are removed.
- **Defconfig.** `CONFIG_RTC_DRV_SUN6I=y`, set by the generator.

### Hardware trials

| Trial | Release | Result |
| --- | --- | --- |
| 1 | `…rtcccu-20261219T153619-00072-gf2d874c12abe` | `rtc1` and `rtc0` registered as intended, then hung at `clk: Disabling unused clocks` |
| 2 | `…rtcccu-20261219T154348-00073-g14783162ae04` (DCXO fix) | same hang |
| debug | `trial/a733-rtcccu-clkdebug` (unmerged) | named the gate, see below |
| 3 | `…rtcccu-20261219T163331-00075-g908cc05dcb2b` | boots; CE self-tests time out, host1 hub fails |
| 4 | `…rtcccu-20261219T164446-00079-g1fdaea48d706` | passes, promoted |

Four faults were found, in this order:

1. **The DCXO enable is not a gate.**
   - Our A733 `osc24M-32k-div` used DCXO_CTRL (`0x07090160`) bit 1 as its
     enable. That bit is the system oscillator enable.
   - On Image A the register reads `0x983FB0F7`: bit 1 is set, and bits 15:14
     are 2, the 26 MHz divider (793) that matches this board's DCXO.
   - `clk_disable_unused` found the divider unused and cleared the bit, which
     stopped the 26 MHz reference.
   - Fix: the divider has no gate (`14783162a`).
2. **`ahb-cpus` must stay on.**
   - A debug kernel printed each clock as the unused pass visited it. The pass
     gated `ahb-cpus` (`0x020025c0` bit 28) and then touched only main-CCU
     registers. It then hung inside `clk_core_is_enabled()` of
     `ext-osc32k-gate`, the first R-domain register read after that.
   - The RTC's own `bus-r-rtc` and `r-ahb` had enable count 1.
   - Booting with `ahb-cpus` kept on (`clk_unused_skip=ahb-cpus`, a debug-only
     argument) got through the pass.
   - Skipping all six IOMMU sys gates instead did not.
   - Fix: `ahb-cpus` is `CLK_IS_CRITICAL`. It is set in
     `generators/data/upstream/ccu-sun60i-a733.c` and regenerated
     (`4d6c39143`).
3. **The crypto engine needs MSI-lite0.**
   - Every self-test timed out with ISR=0.
   - Turning the gates the boot pass had cleared back on with `devmem` and
     reloading `sun60i_ce` made the tests pass. Switching them off one at a
     time showed which ones matter:
     - `ahb-msi-lite0` (`0x5c0` bit 16) off: fails;
     - `mbus-msi-lite0` (`0x5e0` bit 29) off: fails;
     - `bus-msi-lite0`, `bus-msi-lite1` and `mbus-msi-lite2` off: pass.
   - Fix: the binding, driver and dtsi take `msi-ahb` and `msi-mbus` clocks
     (`a39173d9e`, `9fc8420be`, `a7a78a8d6`).
4. **The USB hosts need the MSI-lite2 MBus gate.**
   - host1 failed every descriptor read with `-110`.
   - With `mbus-msi-lite2` (`0x5e0` bit 31) set, rebinding `4200000.usb`
     enumerated the FE1.1s hub. With only that bit cleared it failed again.
   - With `bus-msi-lite2` cleared and the MBus gate set, the hub still
     enumerated.
   - DWC3 SuperSpeed reads ran at 212 MB/s with both MSI-lite2 gates cleared,
     so the DWC3 glue's existing `msi` clock is left alone.
   - Fix: the EHCI/OHCI nodes reference `CLK_MBUS_MSI_LITE2` instead of
     `CLK_BUS_MSI_LITE2` (`1fdaea48d`).

The debug boot also exposed an old bug. The temporary A733 SDIO trace in
`sunxi_mmc_dump_errinfo()` called `clk_get_rate()` from the interrupt handler,
which takes the clock prepare mutex. `908cc05dc` restores mainline's silent
return.

### Results on trial 4

Image `e064693a39bd055514890de12448c397a6d0a699b6dd1db9a75549984aba0427`, DTB
`c1a1179882f3a427929f85d368d731a60e1575e6d04156bdbd64d6a07bf52cb8`.

| Area | Result |
| --- | --- |
| Boot | `running`, no failed units, no WARNING/BUG; `clk: Disabling unused clocks` at 1.22 s |
| RTC | `rtc0` = `rtc-hym8563 1-0051`, `rtc1` = `sun6i-rtc 7090000.rtc`; `hwclock` matched `date` |
| Clocks | `hosc-serdes0`, `ahb-cpus`, `ahb-msi-lite0`, `mbus-msi-lite0`, `mbus-msi-lite2` enabled with users |
| USB3 | Kingston at 5000M, 216 MB/s direct read; `0x06c00008` = `0x00030010` |
| USB2 | FE1.1s hub on host1 at 480M |
| Crypto | all 20 `sun60i-ce` self-tests passed; `/dev/hwrng` from `4603000.crypto-trng` |
| Other | Wi-Fi with the SID MAC, `hci0`, ES8389 capture, E902 start/stop, SPI NOR read, thermal, DVFS tables, GPADC, three PWM chips |
| s2idle | minute-aligned `rtcwake -m freeze -t` with the Kingston attached woke at the alarm; afterwards 195 MB/s, `0x00030010`, hub present, 49 passed self-tests, hwrng working |
| Reboot | normal reboot came back with the same results; the OTA health check had promoted the release |

The CE timeouts logged during that suspend (ISR=0x1) are the known hwrng reads
while interrupts are suspended.

`Failed to request TX/RX DMA channel` from `sun6i-spi` and `failed to request
DMA` from `dw-apb-uart 2501000` also appear on Image A, so they are not
regressions. They now appear at 8 s instead of 20 s, because the deferred-probe
stall is gone.

## Correction to the `clk_ignore_unused` retest

On Image A the main and R CCUs could not register before `clk_disable_unused`.
They list the never-probing RTC node as a clock supplier, so fw_devlink held
them and their consumers until the deferred-probe timeout. Evidence:

- the HYM8563 registered at 11.38 s on Image A and at 1.05 s with the RTC
  controller;
- a debug build of Image A's exact source (`trial/a733-imageA-clkdebug`,
  unmerged; the DTB is byte-identical to Image A's) printed no gated clock at
  all in the unused pass;
- Image A's `clk_summary` left `hdmi-sfr`, `timer0`, the `ahb-*` and the
  MSI-lite gates enabled with no users.

So the earlier retest showed only that removing `clk_ignore_unused` was
harmless while no CCU clock was in the pass. Trial 4 above is the first boot
in which the CCU clocks really went through it.

## Evidence

| File | Content | SHA256 |
| --- | --- | --- |
| `artifacts/logs/uart/a733-uart-noinit-20261219T152105Z.log` | plain-systemd one-shot boots and the normal reboot | `799095d58185022d077cfd7aa343d150a9484551f74abce6305c46df54c9ffe1` |
| `artifacts/logs/uart/a733-uart-rtcccu-20261219T153722Z.log` | trial 1 hang | `e24a2c673ba8765c41dca84e131ed23cd31b9ba566a1ebbcdb7ad410c41d5d5d` |
| `artifacts/logs/uart/a733-uart-rtcccu2-20261219T154510Z.log` | trial 2 hang | `9525878ce37e13dda6a16077439e4e6a032affac9b924858a88c6cab93db687e` |
| `artifacts/logs/uart/a733-uart-clkdbg-20261219T155233Z.log` | first debug pass (69 gated clocks) | `e604f7a9cf1144c4e6e06b3ee01433912c735ff9066e7feaf6e9af6a6de1b279` |
| `artifacts/logs/uart/a733-uart-clkdbgA-20261219T161351Z.log` | Image A source with the debug pass | `d44d47fb2b9ea7ae9e0b47a319ec521106ba99082e530a2ea9837d59f9ee9d3f` |
| `artifacts/logs/uart/a733-uart-clkdbg2-20261219T161929Z.log` | IOMMU gates skipped, still hung | `987826bb4ff6621eb58281b865884d50b9cba9cd9ee5390e0307ab6a629859fc` |
| `artifacts/logs/uart/a733-uart-clkdbg3-20261219T162504Z.log` | per-visit trace ending at `ext-osc32k-gate` | `3b770eef9ae3933bfcf7eedf873d63b3f67adc9c6e6b0b6828370d1cb69f0f47` |
| `artifacts/logs/uart/a733-uart-clkdbg3-skipcpus-20261219T163004Z.log` | `ahb-cpus` skipped, pass completes | `e09f6cb9bce79caa97587f53cb270fa24052b942bee104a859ef4f474f303d80` |
| `artifacts/logs/uart/a733-uart-rtcccu3-20261219T163624Z.log` | trial 3 boot and CE timeouts | `1f88d1d1d1e482f59d8e60420402fa8912045f8b4580a0fa2129d953309d5518` |
| `artifacts/logs/uart/a733-uart-rtcccu4-20261219T164507Z.log` | trial 4 boot, s2idle and reboot | `ebf6e1efe0e35aa627274e54afa233bc00ef542c36906aece813a35fd8fc949f` |
