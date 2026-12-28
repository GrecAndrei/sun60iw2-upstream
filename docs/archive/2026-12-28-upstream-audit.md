# What upstream has for the A733, part by part, 2026-12-28

## Short summary

"Upstream" is the official Linux kernel. Changes are sent as mails to public lists. Several
mails that belong together are a series; an improved series is sent again as v2, v3 and so on.
A maintainer who accepts one puts it into their own tree. The trees are combined daily in
linux-next. Linus Torvalds takes them during two weeks after each release. 7.4 is out, so new
A733 support appears in 7.5. The first test version, 7.5-rc1, is expected about 3 January 2027.
Most series below wait for it.

**Done for 7.5.** A basic A733 system: clocks, resets, pins, power domains, serial ports, I2C,
SD card, clock chip of the SoC, watchdog, DMA, the power chip (AXP318W, the vendor calls it
AXP8191) and three Radxa Cubie boards.

**Being worked on by others.** The Orange Pi 4 Pro board file, USB 2, USB 3, PCIe, Ethernet, SPI
flash, random generator, display and HDMI, pin voltages, CPU clocks, Wi-Fi and Bluetooth. Do not send our
own versions of these. What is missing there is mostly testing, and we have the board.

**Not posted by anyone we could find.** Thermal sensors, CPU frequency scaling, ciphers
of the crypto engine on this chip, GPU entry, NPU entry, video decoder and encoder, and the
blocks we do not use.

### Best things for us to do, in order

| # | What | Why | Needs |
|---|---|---|---|
| 1 | Test the chip maker's Wi-Fi v6 and Bluetooth v5 drivers, report the results | Exactly our chip and wiring. The Bluetooth author writes that pairing, suspend and use together with Wi-Fi were not tested on hardware. When merged, it replaces our largest private driver | Board; newest versions |
| 2 | Test the next Orange Pi 4 Pro series: board file v5, USB 2 v5, Ethernet v3, and the power domain series | Everything else for this board builds on them. For Ethernet two owners report opposite results, and our setup works | Board; wait for the new versions |
| 3 | Send the A733 thermal sensors | Written, nobody else has it, and CPU frequency scaling should not go in without it | One board test; 7.5-rc1; the A523 series below it |
| 4 | One-line patch: GPU `36.56.104.183` as experimental | The driver's maintainers said they welcome such additions. A similar patch was taken within days | Test the unchanged mainline driver with the open firmware |
| 5 | Answer Pedrosa's question about the A733 CPU clocks and offer to test | Pedrosa is writing this driver, so do not send ours. Nobody has answered since 5 December, and we know that separate clocks work and that a CPU must be parked during a PLL change | Nothing to write the answer; the board to test the driver |
| 6 | Fix the alarm of the HYM8563 clock chip | Real bug for all boards with this chip: programs waiting for an alarm are not told. Small and independent | Board test on a current kernel |
| 7 | Measure the CPU capacities and send them | The author of the SoC file left them out "until measured on A733" | Board; one benchmark at a fixed clock |
| 8 | `Tested-by` for the hardware spinlock series, then the A733 name | The posted fix is the same as ours. It has waited since September | Run the posted patches |
| 9 | `Tested-by` for VP9 decoding, then the A733 decoder | No reply since November; it runs on our board | Run the posted patches; tell the author first |
| 10 | NPU entry for etnaviv | Small table entry and support for two reset lines | Rebase; run the open driver on it |

Items 1 to 3 have the most value. Items 4, 6, 7 and 8 are small. ES8389 v2 and the USB 2 test
report are already sent; only watch for answers.

A `Tested-by` is only honest for the exact posted patches, not for our own code that does the
same thing.

## How to read the tables

- `K123` is series 123 on patchwork.kernel.org, `O123` on patchwork.ozlabs.org. Read them with
  `tools/mailing-lists/mlist.py series 123` or `series ozlabs:123`.
- **Merged 7.4**: in the release. **Merged 7.5**: in Linus' tree after 7.4, checked on GitHub.
  **Next**: in linux-next. **Posted**: on a list, not accepted. **Not found**: see the searches.
- linux-next used: next-20261218 (`1c7085b7b1c1`), locally. Single files were also read from
  next-20261221. "SoC file" is `sun60i-a733.dtsi` there.
- "Tested" for our tree means on this board, as recorded in `docs/archive`. Nothing was run on
  the board for this audit.
- Names of the same thing: A733 = sun60iw2 = sun60i. AXP318W = AXP8191. TWI = I2C. PRCM = R-CCU.
  CE = crypto engine. OWA = S/PDIF. SMHC = MMC. Close relatives are the A523 (sun55i, also A527
  and T527), H616 (sun50iw9) and D1 (sun20i).

## Base system

| Part | Upstream | Evidence | Our tree | Action |
|---|---|---|---|---|
| CPU cores, PSCI, PMU, timer | Merged 7.5 | `87267954416b`, Adriano, v7 K1230850 | same content | none |
| CPU capacities | Not found | Author's v7 text: left out until measured | vendor values, A55 388 of 1024 | **measure and send** |
| Cache description | Not found | SoC file has no cache nodes | not compared | could go with the capacities; needs a source for the sizes |
| GIC | Merged 7.5 | SoC file | tested | none |
| ITS (MSI for PCIe) | Merged 7.5, disabled | SoC file | not described; PCIe uses its own MSI block | none |
| Main CCU, R-CCU (PRCM) | Merged 7.5 | Junhui Liu v7 K1209180, `2a5ae6df088b` to `308e4087bbda`, pull `2944e385122f` | early copy with fixes | replace ours when moving to 7.5; carry our fixes over only if still needed |
| AHB clock tree, MSI-Lite domains | Posted 20 Dec, v1 | D'Silva K1249690; binding acked by Conor Dooley, small remarks by Uwe Kleine-König | tested 28 Dec, DMA needs the domain | report ready, `patches/wip/msi-lite-tested-by/` |
| NSI interconnect | Not found | discussion in K1223004 | one clock | none |
| MBUS / DRAM / DSU frequency | Not found for A733 | A523 CPU clock series has the DSU clock only | none | none |
| PCK-600 power domains | Merged 7.4 and 7.5 | `a46e905cd14a`, `b462a227d854`; init fix `1f72ce5236be` | `f5d731365654` is the same fix | drop ours |
| RTC and its clocks | Merged 7.4 | Brunet, `0a136efc0fc2`, `38d6b194a21c` | plus `842c80098c4d` | one register read first, see details |
| Pin controllers | Merged 7.4, 7.5 | `b891bac4c57b`, `04b93ac5f082`; interrupt banks `c91d61f68440`, `1cce16fb8761` (Mazzini v5) | tested | none |
| Pin bank voltages | Posted, on hold | Chen-Yu Tsai O541796; new version announced | v1 would break this board | test the next version |
| NMI, DMA, watchdog, SID names | Merged 7.4 or 7.5 | `2bbb0e03344b`, `779867c3a530`, `555bbf2ef1d5`, `c61fd1874f0b` | tested | none |
| DMA and SPI nodes | Queued for 7.6 | Brunet K1247172 | tested | none |
| Watchdog node | Queued | Paulo Filho K1243492 | tested | none |
| SID node, calibration and speed cells | Not found | binding has the `sun50i-a64-sid` fallback | tested | comes with thermal |
| UART | Merged 7.5 | binding `beb5c3add70d`; larger 8250 rework v15 K1247119, not in Linus' tree yet | tested on uart0, 1 and 6 | do not send `8ca0ce8c1c9a` |
| I2C | Merged 7.4, nodes 7.5 | `0da2c96cf69d`; A523 fallback | tested | none |
| Thermal sensors | A523: posted v7, reviewed. A733: not found | Kalashnikov K1231874 | three patches ready | **send after the board test** |
| GPADC | A523 merged; A733 not found | A523 fallback fits, no driver change | all 8 channels read | binding line and node, low value |
| LRADC keys | A733 not found | driver has an r329 variant; layout not compared | none | none, no keys on the board |
| PWM | Not found for A733; two rival drivers for relatives | D1 v13 O492867, H616 v12 O531865 | own driver, pin output not tested | see details |
| IR receiver | Binding posted, acked | Tien K1229621; A523 v4 K1135556 | prepared, untested | none, no receiver on the board |
| IR sender | Not found | - | none | none |
| Hardware spinlock | Posted, not merged | Tien K1174640, reviewed by Philipp Zabel, tested on D1 | `780af68c163a`, identical | **`Tested-by`, then the A733 name** |
| Message box | A523 posted v4 | Michals K1250508, changes requested | own driver, tested | offer the A733 on top |
| RISC-V E902 | A523 (E906) posted v4 | same series | own driver, tested | wait for that series |
| CPU PLLs | A523 posted v3; A733 in work, not posted | Przywara K1174132; Pedrosa, 5 Dec | own driver, tested | **answer, offer to test**, do not send ours |
| CPU frequency, speed bins | Not found for A733 | A133 v2 K1214880 changes the same driver | works, tested | after CPU clocks and thermal |
| Suspend | nothing A733 specific | watchdog stop `6213c391ef7a` merged | s2idle tested | none |
| IOMMU | Not found for A733 | binding lets the A523 fall back to the H616 | none; layout not compared | none |
| Wake-up generator, OP-TEE | Not found | - | not needed by us | none |

## Power

| Part | Upstream | Evidence | Our tree | Action |
|---|---|---|---|---|
| AXP318W core and regulators | Merged 7.5 | Brunet and Przywara v9 K1224316: `d339479e1aa7`, `62958826e493`, `d0ba303a2bb4` | own AXP8191 driver, tables now equal | drop ours when moving |
| Power-off through this chip | Merged 7.5 | same series; the I2C driver there can transfer in atomic context | older patch that moves it to sleepable context | do not send |
| Supply names and limits of the board | Posted with the board file | K1239589 | few supplies declared | see Orange Pi 4 Pro below |

## Storage, USB, PCIe, network

| Part | Upstream | Evidence | Our tree | Action |
|---|---|---|---|---|
| SD card, SDIO | Merged 7.4 and 7.5 | binding `8dc697aabf7c`; fixes `bf6cce6e32a7`, `d7279bd2c3e0`, `45107d3ee09c` | tested | compare our 124 changed lines after the move |
| eMMC (SMHC3) | Binding withdrawn until a driver exists | K1197575 | socket is empty here | none |
| UFS | Not found | - | none | none, not on this board |
| SPI flash | Posted v3 | D'Silva K1226212; Golle: the supply is CLDO5, not BLDO1 | read-only tested | test the next version |
| USB 2 PHY | Posted v4, reviewed | Pedrosa K1238198 | D1 compatible, tested | none |
| USB 2 hosts and nodes | Posted v4, v5 announced | D'Silva K1249693, K1249694 | tested; our report is on the list | **test v5** |
| USB OTG, USB-C | Not found for A733 | only musb fixes | no OTG | none |
| USB 3 | Posted v2 | D'Silva K1226299; Greg KH wants it split by subsystem | works at 5 Gbit/s | do not send; test the next version |
| SerDes / combo PHY, PCIe | Posted v2, to be rewritten | D'Silva K1226285; Škrabec: it is a Cadence Torrent | own drivers; PCIe never run | do not send ours |
| NVMe | generic driver, nothing to do | Škrabec reports about 640 MB/s on a Cubie A7A | never run | none |
| Ethernet MAC | Posted twice | D'Silva v2 K1226138, Brunet v3 K1172571 | 1 Gbit/s tested | **report our clock setup** |
| Ethernet PHY YT8531 | in mainline | no fix for the resume error found | `58f64751669f`, not reproduced on a new kernel | reproduce first |
| Wi-Fi AIC8800D80 | Posted v6 | Yanli Yang K1246175 | own draft, daily use | **test theirs, never send ours** |
| Bluetooth AIC8800D80 | Posted v5 | Yanli Yang K1172845 | own draft, tested | **test theirs** |

## Crypto

| Part | Upstream | Evidence | Our tree | Action |
|---|---|---|---|---|
| Random generator (CE v5) | Posted v2, changes requested | D'Silva K1226161, K1226165; Przywara: wait for 7.5-rc1 and plan for ciphers | works | review the next version |
| Ciphers and hashes | Not found for A733 | H6 and H616 get additions: K1206831, K1245338 | all pass the kernel's self-tests | offer after the random generator |
| MD5, SM, RSA and others | Not found for A733 | - | as our crypto records say | low value |

## Display, sound, video

| Part | Upstream | Evidence | Our tree | Action |
|---|---|---|---|---|
| Display engine DE3.5, TCON, HDMI and PHY | RFC, stopped | D'Silva K1226168; Škrabec wants to finish their own rework first | 4K60 tested | send nothing; offer tests |
| Simple framebuffer | Refused | K1224137 | none | none |
| HDMI sound | Not found | not part of K1226168 | tested | after the display work |
| DSI, eDP, LVDS, RGB, DisplayPort | Not found for A733 | D1 LVDS and fixes only | none | none |
| TV output | not in the chip's vendor device tree | - | none | none |
| I2S | Binding merged 7.5 | `75e4f38f2c96` | r329 fallback plus own changes, tested | node with the board sound, later |
| ES8389 codec | ours posted, v2 | K1254939, state new | tested | **watch for answers** |
| S/PDIF | A523 merged; A733 not found | driver has the A523 | none | none |
| DMIC | Binding merged 7.5 | `afb974df932a` | none | none |
| Built-in audio codec | the chip has none in the vendor device tree | A100 codec posted K1249063, other chip | none | none |
| Video decoder | A733 not found; VP9 posted | Škrabec K1224041 no replies, K1206285 merged | tested up to 4K | **`Tested-by`, then A733** |
| Video encoder | Not found for any Allwinner chip | generic H.264 encoder API posted, Kocialkowski K1099279 | H.264 works | too early |
| G2D, rotate, deinterlacer | Not found for A733 | fixes for older chips only | none | none |
| Camera CSI, ISP | Not found for A733 | A31, D1 work only | none | none |

## Accelerators, small parts, boards

| Part | Upstream | Evidence | Our tree | Action |
|---|---|---|---|---|
| GPU BXM-4-64 `36.56.104.183` | Not found | not in the driver's list; similar patch K1247872 accepted | works with patched Mesa | **one-line patch** |
| GPU node, power order | Not found for A733 | binding knows `img,img-bxm-4-64` | tested | after the entry and the domains |
| NPU, etnaviv | A733 not found; T527 entry accepted | K1199932 | probes; daily use is the vendor's library | **table entry and resets** |
| LED controller | Binding merged 7.5 | `9ca627e352fc`, A100 fallback | not used | none |
| Board LED, fan | LED in K1239589; no fan connector support found | - | LED tested | none |
| HYM8563 clock chip | in mainline, alarm bug | details below | `97c6f2a6c30f` | **send a fix** |
| Cubie A7A, A7S, A7Z | Merged 7.5 | `05186677bce8`, `fcb1d7216142`, `bfe1c1a87372` | - | none |
| Orange Pi 4 Pro | Posted v4, v5 is ready at the author | D'Silva K1239589, binding acked by Rob Herring | own board file | **test v5** |
| defconfig | Not found | - | own | none |

## Firmware (not Linux)

| Part | State | Action |
|---|---|---|
| U-Boot, A733 base | Yixun Lan v3 O488127, partly accepted | none |
| U-Boot, SPL and board | D'Silva, 26 patches O533459, no replies | test later; no write to the boot area without the owner |
| RAM training | D'Silva v2 O539962, no replies | read before continuing our own |
| AXP318W in U-Boot | O535328: 1 and 2 accepted, 3 waits for the RAM series | none |
| U-Boot pin voltages | A523 v2 O531707. Pedrosa found wrong registers in D'Silva's branch | compare with ours |
| TF-A | D'Silva on the Trusted Firmware Gerrit: 55200 (A733), 55202, 55204, 55205, 55197 open; 55201, 55203 abandoned | review with our PPU, timer and stack findings |

## Details

### Wi-Fi and Bluetooth

Our chip answers as SDIO `c8a1:0182` in the boot loader and `c8a1:0082` afterwards. That is the
AIC8800D80 both series are for.

- **Wi-Fi v6** (17 December). Lachlan Hodges criticised the locking. Conor Dooley found the
  binding incomplete and the sign-offs wrong. Jiali Chen reports that probing fails at SDR104
  because of writes to 0xf0, 0xf8 and 0xf1, and offered a fix.
- **Bluetooth v5** (24 September). Firmware over SDIO, then a UART at 1.5 Mbaud. Krzysztof
  Kozlowski had complaints about the binding. The author says that HCI, pairing, suspend and
  coexistence were not tested on hardware.

Useful to report: probe at our bus speed, firmware versions, throughput, suspend, pairing, and
both at the same time. Compare with our records where our own driver had the same trouble.

### Orange Pi 4 Pro board file

Reviewing v4 against the V1.3.2 schematic gave these errors: ports G, H, J and M are on 1.8 V
supplies (BLDO5, CLDO5, BLDO2, CLDO1), but v4 names 3.3 V ones. BLDO3, BLDO4 and BLDO5 have
the names of their neighbours. **The author has already found and fixed all of this for v5**
(their reply of 11 December), so no mail is needed.

The register values fit the schematic. Golle decoded them per bank on 25 December, and ours are
the same: G, H, J and M at 1.8 V, D, F and L at 3.3 V.

One item is not in that list: v4 calls DCDC8 `vdd-dram`. On the schematic all four resistors
behind DCDC8 are marked "NC" (not fitted), and VDD-DRAM comes from DCDC2. It is only a wrong
name; the value of 1.8 V matches what the chip reports. Mention it if v5 still has it.

### Ethernet clock

The MAC can take its transmit clock from the PHY (external) or make it itself (internal).

| Who | Setting | Result |
|---|---|---|
| D'Silva | external | works, internal stalls |
| Golle, V1.3.2 board | external | nothing is sent; internal works, about 900 Mbit/s |
| We | external, PHY clock output fixed to 125 MHz and kept on, MAC delays 1200 ps out and 1000 ps in, PHY delays 150 ps and 1900 ps | works both ways on a 1 Gbit/s link; 357 Mbit/s measured, the limit of the USB adapter at the other end |

We have not tried the internal clock. Our revision is taken from the schematic, not read from
the board. Brunet (17 December) finds that this chip needs about 4 ns in total on the receive
side and asks how the device tree should express it. Useful report: our delays, the board
revision printed on the board, and one run of each setting with the posted driver.

Paulo Filho's storm fix for the MAC interrupt is probably not needed. Maxime Chevallier pointed
them to an older fix in the network tree.

### AHB clocks and MSI-Lite power domains

D'Silva's series puts the crypto engine, DMA and both MACs below `ahb-msi-lite0`, and makes
MSI-Lite 0 to 2 power domains, each with a bus and an MBUS clock. This fits what we measured on
19 December: the crypto engine fails without `ahb-msi-lite0` and without `mbus-msi-lite0`, and
the USB 2 hosts fail without `mbus-msi-lite2`. The bus gates of MSI-Lite 0 and 2 themselves made
no difference. These measurements are useful review data. Chen-Yu Tsai and Uwe Kleine-König only
discussed whether the driver may be unbound.

`ahb-store` (`0x5c0` bit 24) is critical in our tree and not upstream. The series above makes it
a parent instead. Check it when testing.

### CPU clocks and frequency

Pedrosa is writing the A733 CPU clock driver and asked on 5 December whether it should have one
clock per CPU domain or keep the PLL, divider and mux separate. A first version with one clock runs
the A76 cores at 416 MHz on a Cubie A7Z. Nobody answered on the list. The A523 driver by Przywara (v3, 25 September) is the model
to follow. Open review points there: the header must be named like the compatible, and clock
numbers must start at 0 or 1.

What we can add: separate clocks work in our driver up to 1992 MHz, and the CPU has to be on another
clock while its PLL changes. Pedrosa already uses the 26 MHz crystal. Answer sent by the
owner on 2026-12-28, with an offer to test: `patches/wip/a733-cpu-clock-reply/`. Order: clocks,
thermal, then operating points. The operating points set supply voltages, so they need their own
careful review.

### GPU

The driver supports `33.15.11.3`, `36.52.104.182` and `36.53.104.796`. Alessio Belle (Imagination)
wrote in December what is expected of an experimental entry. Icenowy Zheng named `36.56.104.183`
as one that the community has tested and that might qualify. Pedrosa's one-line patch for another
GPU was accepted in four days. The firmware file for ours is not in linux-firmware, which is
allowed for experimental entries. Our own tests used a patched kernel driver, so first run the
driver with only this line added.

Our 10 ms idle delay is a separate matter: related work by Baihui Liang (K1230435, K1196188), no
patch with that change found.

### NPU

Ours reports model 0x9000, revision 0x9202, customer 0x1000003b. The T527 entry is for revision
0x9003, customer 0x10000016, so it does not match. Brunet's v2 K1236145 (hold the core in reset
while suspended) is accepted and changes the same code as our `b629d8ab8b55`. Unknown: whether
Mesa can use this NPU. Without that the entry has little value.

### HYM8563 alarm

`hym8563_irq()` clears the alarm flag but never calls `rtc_update_irq()`. So the interrupt
happens, the board can wake, and a program waiting on `/dev/rtc0` gets nothing. This was read in
next-20261218; in Linus' tree the file has no such call either. No fix was found in Patchwork
titles for "hym8563" and "haoyu" or in linux-sunxi mails. The patch would be the last lines
of the handler in our `97c6f2a6c30f`. Test with the kernel's `rtctest`; the alarm only has minutes.

### RTC crystal bit

Upstream's `osc24M-32k-div` clock can clear bit 1 of `0x07090160`, which our records call the
enable of the main crystal. Many A733 boards run linux-next, so harm is not proven. Our second
trial still hung because of another clock. Read that bit once on a mainline kernel. If it is 0
and the board runs, drop our patch.

### Drivers where a relative is close

| Part | Comparison | Result |
|---|---|---|
| PWM | our register offsets against both posted drivers | equal to the D1 driver (0x20, 0x40, 0x80, 0x100 + 0x20 n). The H616 differs (0x40, 0x60 + 0x20 n) |
| Message box | our offsets against the A523 driver | equal for the bank we use (0x20, 0x24, 8 messages, 4 channels); the other processors are wired differently |
| E902 | - | different core, memory and reset than the A523's E906 |
| Hardware spinlock | our records | same as the A31 |
| GPADC | our device tree | works with the A523 driver as it is |
| Video decoder | our tests | same registers as the H616 for VP9 |

So the A733 PWM belongs on the D1 driver. No version after the review of April was
found. Offer help there before writing anything. Our own output on a pin has not been measured.

### Video

VP9 (K1224041) has no replies. We ran it on this board, on top of our 7.4 tree. New since then:
Yang Siyuan, 23 December, wants a 64 byte line stride in cedrus (K1251759). That can matter for
us; its text was not read. The encoder has to wait: there is no accepted kernel interface for
H.264 encoders of this kind.

### What to drop from our tree when it moves to 7.5

Our CCU, R-CCU, AXP8191, PCK-600 fix, I2S, watchdog and SID names, and the two DE33 display
changes. After the posted series are merged also USB, Ethernet, SerDes, Wi-Fi and Bluetooth.

## Corrections to older documents

The old files were not changed.

- [2026-12-26 survey](2026-12-26-upstream-survey.md): the AXP8191 is posted and merged as AXP318W.
  The file already says so further down, but its list "not posted by anyone" still has it.
- Same file: TF-A support for the A733 is not only on Škrabec's branch. It is under review on the
  Trusted Firmware Gerrit, change 55200. Send our findings there.
- Same file: "four ES8389 fixes"; the series sent as v2 has three.
- Same file: the crypto ciphers "on top of mainline's driver" need the maintainers' answer first.
  Przywara asks for a plan that shares code with `sun8i-ce`.
- [`aic8800.md`](../aic8800.md) describes our driver as an upstream draft. The chip maker has posted a
  Wi-Fi driver since July and a Bluetooth driver since September.
- The hardware spinlock record calls our fix an upstream candidate. It was posted on 27 September
  by Nguyen Minh Tien.
- [2026-11-22 Ethernet record](2026-11-22-gmac0-transmit-clock.md): the external clock is not the
  only working setting. Golle runs the internal one on a V1.3.2 board.
- `wip/mfd-axp20x-use-sleepable-poweroff-handler.patch` is no longer needed: `i2c-mv64xxx` in
  linux-next has atomic transfers, which the power-off uses. Power-off with that code was not
  tested here.
- patchwork.linuxtv.org: only the web pages have a bot check. Its API answers.

## Search coverage

Every "not found" was searched twice with different words.

- **First pass**, 47 groups of names: texts of all linux-sunxi mails of 18 months, titles in the
  matching Patchwork projects for 12 months, and all titles with a733, sun60i, sun60iw2, a523,
  sun55i, Orange Pi 4 Pro and Cubie A7 in 31 projects (151 series).
- **Second pass**, 42 groups with other words: linux-sunxi texts of 12 months (7149 mails) and
  titles of 15 months.
- Also: source of next-20261218, commit subjects on GitHub, the Trusted Firmware Gerrit, the file
  list of linux-firmware.

| Not found | Words of the second pass, besides the names in the first |
|---|---|
| Thermal | `0x02009800`, `thermal-sensor@200`, `a733-ths`, sun8i thermal |
| CPU clocks, frequency | `pll-cpu`, `cpu-ccu`, `cpus-ccu`, `cpupll`, speed-grade, speed bin, `operating-points-v2-allwinner` |
| Capacities, caches | `next-level-cache`, `capacity-dmips`, `cache-unified` |
| GPU | `36.56`, `BXM-4-64`, rogue, `gpu@1800000`, imagination add |
| NPU | `0x9202`, VIP9000, VIPNano, `vivante,gc`, `npu@` |
| Video | cedrus, `video-codec@`, encoder, stateless encod, `VE_AVC_ENC` |
| HYM8563 | hym8563, haoyu, `rtc_update_irq` |
| Ciphers | `sun60i-ce`, `crypto@3040000`, `a733-crypto`, sun8i-ce |
| UFS, IOMMU | `ufshc`, `ufs@`, `iommu@`, iommu-v20, sun50i-iommu |
| G2D, deinterlacer, camera | g2d, sun8i-rotate, mixer2d, sun50i-di, sun6i-csi, sun6i-isp, `mipi-csi2` |
| DSI, eDP, LVDS | `dsi@`, combo-dphy, edp, lvds, displayport |
| LRADC, IR sender, LEDs | lradc, r329-lradc, adc keys, irtx, WS2812, ledc |
| DSU, DRAM, NSI, OP-TEE | dsufreq, `PLL_DSU`, dmcfreq, devfreq, optee, `tee@`, bl32 |
| USB-C, OTG | typec, usb-role-switch, dr_mode, musb |

What the second pass changed: it found the reply that fixes the board file, the reason why the
CPU capacities are missing, and K1251759. It turned no "not found" into "posted".

### Limits

- Only linux-sunxi was searched by mail text. Other lists were searched by title. A patch that
  went only to linux-kernel (MFD and regulator, for example) and has no telling title is missed.
- lore.kernel.org's web pages and lists.denx.de were not read, because they do not want robots.
- Patchwork often leaves a patch at "new" after it was merged. Merged states were checked by
  commit where a commit is given. "Accepted" without a commit is the maintainer's reply.
- Work in private or company repositories does not show.

### Open questions

1. Which revision is printed on our board?
2. Does Ethernet work here with the internal transmit clock?
3. Is bit 1 of `0x07090160` set on a mainline kernel?
4. Does the plain mainline GPU driver run with only the new entry?
5. Can Mesa use this NPU at all?
6. Does the PHY resume error still happen on a current kernel?
7. Does the 64 byte stride matter for the A733 decoder?
