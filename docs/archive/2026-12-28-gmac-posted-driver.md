# Jerome Brunet's Ethernet driver on the board (2026-12-28)

Series: "net: stmmac: Add support for Allwinner A733 GMAC210" v3, Patchwork 1172571. The driver was built unchanged as a module for
`7.4.0-a733-v74-00205-g1eb5cf3c6f9f`. A helper module gave the `gmac0` node the properties of the posted binding in memory: four
interrupts, the clock names, and delays of 2160 ps (transmit) and 1800 ps (receive), which are the 12 and 10 steps of the vendor.
The other end is a laptop on a direct cable.

| Driver, transmit clock | To the board | From the board | 20000 pings of 1400 bytes |
|---|---|---|---|
| ours, external | 945 | 940 Mbit/s | 0 lost |
| v3, internal | 946 | 938 | 0 lost |
| v3 after five down/ups | 945 | 940 | 0 lost |
| v3, clock output of the PHY off (`0xa012` = `0x90`) | 945 | 939 | 0 lost |
| v3 after s2idle | 945 | 939 | 0 lost |
| internal, receive clock inverted, no MAC delays, PHY 0 / 1950 ps | 945 | 940 | 0 lost |

## The transmit clock

The MAC works with its internal transmit clock. Alastair D'Silva reported on the list that this board stalls with it and needs the
external one (`allwinner,rgmii-clk-ext`); that was not seen here, also not with the delays of D'Silva's patches. The vendor
selects the external clock and the schematic shows the line from the PHY's CLKOUT, so
`2026-11-22-gmac0-transmit-clock.md` took it as required. It is only one of two choices. The failed DMA reset in the 2026-11-19
trials came with the external clock selected and CLKOUT switched off by the PHY driver.

## The size of a delay step

The delays can be changed while the link is up. The MAC's receive delay was stepped through its 32 values, with the receive clock
normal and inverted (bit 4 of `0x04508000`). Inverting it is a shift of half a period, 4 ns at 125 MHz. `#` is no loss, `+` more than
half received, `.` less, blank nothing:

```
RX phy    0 inv 0 |             ..++++++++...      |
RX phy    0 inv 1 |+++++...                        |
RX phy  900 inv 0 |       .#############+          |
RX phy  900 inv 1 |#+.                             |
RX phy 1800 inv 0 |     +#############+.           |
RX phy 1800 inv 1 |                                |
RX phy 1900 inv 0 |        .#########+             |
RX phy 1900 inv 1 |                        ++######|
RX phy 2800 inv 0 |+#############.                 |
RX phy 2800 inv 1 |                    +###########|
RX phy 3700 inv 0 |++...++++..                     |
RX phy 3700 inv 1 |                 ++++++++++..   |
```

The window moves by 18 to 20 steps, so a step is about 200 to 220 ps. That fits the 180 ps of the posted series and rules out the
100 ps of our old driver. The steps are not all the same size. Measured with the YT8531's own delay (nominally 150 ps a step), a MAC
step would be about 260 ps, so the steps of the YT8531 are probably smaller than their nominal value. Rows taken right after a bad
setting can look worse than they are; the settings that matter were repeated with 11520 packets each.

With 1.9 ns from the PHY and no delay in the MAC nothing is received, unless the receive clock is inverted.

Scripts and raw results: `artifacts/logs/gmac-delay-20261228/`. The reply for the list is in `patches/wip/a733-gmac-tested-by/`,
not sent.

## Our kernel

Our own changes to `dwmac-sun55i.c` and our binding are gone; the kernel carries the five patches of the series with their author.
The board file uses the posted binding, without the external clock and without the PHY's 125 MHz output, which our old driver needed
to get the MAC out of reset.

Installed and promoted: `7.4.0-a733-v74-00212-gbcc7cfb66ddb`, Image sha256
`d3fac94d3dcf4d56065aa9d30cffc28c5c8feffda3c105744671ea8c7fc50011`. Measured on it: 945 / 940 Mbit/s and 0 of 20000 pings lost, the
same after switching the port on three times with no link, and 945 / 939 Mbit/s after s2idle.
UART: `artifacts/logs/uart/a733-uart-20261228T180610Z-gmacv3.log`.

Not tested: 10 and 100 Mbit/s, wake on LAN, and `gmac1`, which has no connector on this board. Its interrupts are taken from the posted
patches.
