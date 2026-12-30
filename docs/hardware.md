# Hardware declarations

This page records what the current files declare. It does not by itself prove
electrical presence, enumeration, or runtime success — pair it with
[`status.md`](status.md) and the subsystem guides for evidence rules.

## Relevant source files

- Base SoC DTSI: `arch/arm64/boot/dts/allwinner/sun60i-a733.dtsi`
- CPU OPP tables: `arch/arm64/boot/dts/allwinner/sun60i-a733-cpu-opp.dtsi`
- Board DTS: `arch/arm64/boot/dts/allwinner/sun60i-a733-orangepi-4-pro.dts`
- Integration kernel and board default: `../../kernels/a733-v7.4/`, [evidence](archive/2026-12-22-linux-7.4-default.md)
- Rollback kernel: `../../kernels/a733-v7.2.9/`
- Guarded clean-series 7.2.9 board tests: [exact evidence and limits](archive/2026-10-08-linux-7.2.9-hardware-trial.md)
- Hardware-proven fallback: `../../kernels/a733-v7.1.3/` and captured boot bundles
- Lab worktrees (experimental only, not a patch source): `../../kernels/a733-v7.4-lab/`
  and `../../kernels/a733-v7.2.9-usb3/`; the current lab branches are
  `lab/a733-npu-open` (NPU hwdb entry) and `lab/a733-v7.4-npu` (NPU clocked from
  its own PLL)

The generated [`status.md`](status.md) compares key declarations between the
tracked board/SoC DTS and the integration trees on every refresh.

## Current integration boundary

### Always-on / bring-up rails

- R-TWI0 + AXP8191 on the board
- Wi-Fi: BLDO5 (PG SDIO bank) and CLDO1 (PM control), both 1.8 V
  `regulator-always-on`; `mmc1` has `vmmc-supply = <&reg_wifi_vmmc>`, a fixed
  3.3 V always-on rail, so the MMC core takes the slot's voltage range from it
- CPU DVFS: DCDC5 → little cluster (`cpu0`–`cpu5`), DCDC3 → big cluster
  (`cpu6`–`cpu7`); both always-on. `reg_dcdc1` is declared without voltage
  limits (it feeds DC1SW1/DC1SW2 and keeps the bootloader voltage); **do not
  add min/max to it** — a constrained DCDC rail aborted the AXP regulator
  probe when `get_voltage` failed under `apply_uV`
- Undeclared rails keep the bootloader voltage

### Clocks / thermal / cpufreq (SoC + board)

- `sys-24M` is modeled as an independent fixed 24 MHz clock, matching the
  shipping-image DTB. Functional consumers therefore do not implicitly enable
  PLL_REF; main-CCU probe preserves the firmware-selected PLL_REF state. See
  [`guides/reverse-engineering.md`](guides/reverse-engineering.md) for the
  shipped-kernel disassembly evidence. On this board the CCU, R-CCU, RTC CCU
  and CPU PLLs are fed from the 26 MHz `dcxo26M` fixed clock instead
  ([record](archive/2026-12-27-cpu-pll-26mhz.md)).
- CPU clocks use `CLK_CPU_L` / `CLK_CPU_B` from `cpupll_ccu` (mux with
  `CLK_SET_RATE_PARENT | CLK_SET_RATE_NO_REPARENT | CLK_IS_CRITICAL`), and the
  DSU clock `CLK_CPU_DSU`; the board parks each cluster mux on the DCXO while
  its PLL changes
- `operating-points-v2` tables with `opp-supported-hw` and per-grade
  `opp-microvolt-speedN` cells, `nvmem-cells = <&cpu_speed_grade>`, and the
  `allwinner,sun60i-a733-operating-points` compatible handled by
  `sun50i-cpufreq-nvmem` (`sun60i_a733_efuse_xlate()`; unknown grades fall back
  to the slowest). This board is grade `vf0400` (index 3)
- THS `@2522000` with `nvmem-cells = <&ths_calibration>`
- Thermal zones: little (sensor 3), big (sensor 0), DDR (1), NPU (2), GPU (4)
- CPU passive trips **70 / 80 °C** (hyst 2 °C), critical **110 °C**;
  cooling-maps on the 80 °C trip to cluster CPUs with `contribution = <1024>`
- GPU/NPU/DDR zones are sensor/critical only until those devices exist as
  coolers

See [`guides/thermals.md`](guides/thermals.md) for config, flash, and
board check steps. The [2026-12-28 sensor record](archive/2026-12-28-sensor-and-dram-readout.md)
covers the five sensors (44-45 °C idle, up to 54 °C under load, interrupts
counted; sensors 0 and 3 may be swapped relative to the vendor tree, with the
same trips for both zones). The [2026-12-22 7.4 record](archive/2026-12-22-linux-7.4-default.md)
covers the 80 °C trip under load and frequency hopping. Absolute accuracy and
long soaks remain unvalidated.

### MMC

- `mmc0` (SD card, `/boot`) and `mmc1` (Wi-Fi SDIO) list only `ahb` and `mmc`
  clocks; only the disabled `mmc2` lists the STORE/MBUS/MSI_LITE gate clocks
- The SD card is no longer the root filesystem: root is on the NVMe drive and
  the card holds `/boot` and the fallback system ([record](archive/2026-12-28-root-on-nvme.md))
- Pin controllers: hardware-managed I/O-voltage domains (auto-hard /
  TYPE_4 layout)

## Feature history before 7.4 (7.2.9)

The current default is 7.4: see its [promotion record](archive/2026-12-22-linux-7.4-default.md)
and the [open BL31 and KVM record](archive/2026-12-22-open-bl31-kvm.md). This section
keeps the 7.2.9 results.

This inventory refers specifically to the sealed
`7.2.9-a733-series-check-00016-g94deac78d3f7` candidate, not every earlier
build. The initial review was host-only; subsequent UUID-verified UART/SSH
inspection confirmed empty USB buses and unbound platform controllers.
The owner powered the board back on; the initial modular USB build remains
host-only. See [the USB investigation](archive/2026-10-09-usb-host-investigation.md).

- **Runtime demonstrated:** SD-root boot, UART/autologin, native SDIO Wi-Fi,
  normal reboot, watchdog feeding/controlled expiry, guarded promotion and
  actual cross-release fallback/restoration. The shutdown reached UART
  `reboot: Power down`; physical rail removal was not measured.
- **Partial evidence:** five thermal sensors return readings and both CPU
  policies use the userspace governor. Absolute temperature accuracy, active
  throttling, safe DVFS transitions, suspend/resume and load protection remain
  unvalidated. AXP8191 is used during boot/recovery; this is not validation of
  every regulator or transition.
- **USB is declared, not demonstrated in this candidate:** both EHCI/OHCI
  pairs and the D1-compatible PHY are enabled in the board/SoC DTS. The sealed
  `.config` enables EHCI/OHCI core and HID, but disables
  `CONFIG_USB_EHCI_HCD_PLATFORM`, `CONFIG_USB_OHCI_HCD_PLATFORM` and
  `CONFIG_GENERIC_PHY`. The upstream matching PHY is `PHY_SUN4I_USB`.
  Decoding the RX byte fragments in the last 7.2.9 UART boot shows USB-core/HID
  registration, but no host-controller/root-bus or peripheral enumeration.
  This does not establish whether a different earlier image had working USB.
  USB mass storage also needs configuration work: `CONFIG_SCSI` is disabled.
- **Ethernet and Bluetooth:** board nodes are enabled, but the candidate has
  `CONFIG_STMMAC_ETH` and `CONFIG_BT` disabled. DTS presence is not usable
  driver support; board wiring and vendor runtime must also be checked.
- **eMMC:** `mmc2` is disabled in the board DTS; hardware presence and a safe,
  non-destructive validation plan must precede enablement.
- **Display/GPU, audio, PCIe and RTC timekeeping:** the candidate disables
  `CONFIG_DRM`, `CONFIG_SOUND`, `CONFIG_PCI` and `CONFIG_RTC_CLASS`.
  Existing RTC clock-provider support does not establish RTC timekeeping.
- **Wi-Fi follow-up:** the draft netdev falls back to a random MAC when
  platform address lookup fails; persistent/factory addressing is unresolved.

Evidence: sealed bundle `.config` under workspace
`artifacts/builds/a733-series-rtc-fixed-7.2.9/tree/`, final restored runtime
log, and `artifacts/logs/uart/a733-uart-20261008T192044.011228Z.log` (RX byte
fragments must be decoded before searching across serial chunk boundaries).
See the linked hardware trial for exact payload hashes and bounded tests.

The [sealed default deployment](archive/2026-11-12-combo0-superspeed-trial.md#default-deployment--2026-11-19)
supersedes the older USB evidence above: the upper blue Type-A port reached
5 Gbit/s and passed read-only storage I/O. The GMAC0
[transmit-clock record](archive/2026-11-22-gmac0-transmit-clock.md#board-validation--2026-11-22)
and the [2026-11-22 platform, Bluetooth, DVFS, and promotion record](archive/2026-11-22-a733-platform-bt-dvfs-promotion.md)
record the subsequent hardware validation and guarded promotion of
`7.2.9-a733-bt-20261122-00022-gc386d48f2465` (1 Gbit/s + 10/100 Mbit/s + no-link
+ DHCPv4 Ethernet, Bluetooth 5.4 over UART1 with hardware AFCE and live BLE scan,
A733 `sun50i-cpufreq-nvmem` `vf0400` DVFS + cooling throttle, fixed THS
calibration, `HYM8563` RTC persistence, read-only `XM25QU128C` SPI0 NOR flash,
`PB6` heartbeat LED, persistent `wlan0`/`end0` MACs, and USB2+USB3 coexistence,
with rollback and 7.1.3 fallbacks preserved). The
[2026-11-22 XuanTie E902 RISC-V remoteproc, msgbox, and LED trigger promotion record](archive/2026-11-22-a733-e902-riscv-remoteproc-promotion.md)
records the subsequent guarded promotion of
`7.2.9-a733-e902-v2-20261122-00024-ga476c017e705` (XuanTie E902 RV32EMC
remoteproc + dual-bank `sun60i-msgbox` + SRAM A2 VirtIO RPMsg `/dev/ttyRPMSG0`
at 18,494 msgs/s / 54.1 µs avg RTT, 10/10 start/stop cycles, hardware WDT0
reboot priority without `scp.fex`, standard upstream LED triggers, and
upstream-ABI root CLI/Python wrappers `a733-riscv`/`a733-led`, with
`a733-bt-20261122` rollback and 7.1.3 fallback preserved). The
[2026-12-06 s2idle root-cause and promotion record](archive/2026-12-06-s2idle-root-cause-and-promotion.md)
records the subsequent guarded promotion of `7.2.9-00037-gb8af981e6b9f`:
s2idle suspend/resume is now hardware-validated (8 s and 27 s RTC-wake
trials across the 16 s WDT0, ~600 ms resumes, 0 errors, on both normal and
PVR-lab DTBs), superseding the "suspend/resume unvalidated" note above for
this exact artifact set. The earlier candidates' limitations remain
historically accurate for those artifacts.

The [2026-12-19 `clk_ignore_unused` trial](archive/2026-12-19-clk-ignore-unused-trial.md)
booted the same release once without that argument: the validated blocks worked,
but an s2idle attempt lost the board. That record holds the vendor clock-flag
comparison, the next-session plan and the remaining-workaround inventory.

The [2026-12-19 USB2 autoload record](archive/2026-12-19-usb2-autoload.md)
replaces the watchdog-gated USB2 bind service with ordinary module autoload
on the 2026-12-13 release (three guarded trial boots and one final boot) and
re-proves USB3 on it: 5000 Mbit/s link, ~200 MB/s direct reads, a 2.97 GB
checksum-verified read, and hotplug.

The [2026-12-19 USB3 SerDes rewrite record](archive/2026-12-19-usb3-serdes-rewrite.md#hardware-results-image-a)
replaces the USB laboratory drivers, the UTMI handoff and the DWC3 core change
with a SerDes PHY/clock/reset driver and a reworked USB2 PHY. On
`7.2.9-a733-usb3-20261219T000002-00068-g91b9fd7fedf5` the blue socket reached
5000M (~200 MB/s reads), and DWC3 USB2 on the white socket below it enumerated
at 480M both hot- and cold-plugged, with no handoff. host0, the legacy hub and
Wi-Fi also passed, and so did s2idle with RTC wake, with and without a
SuperSpeed device attached. The apparent s2idle hangs earlier that day came
from 8-second `rtcwake` tests: the HYM8563 has minute alarm resolution, and the
RTC core rounds such alarms down.

The [`clk_ignore_unused` retest](archive/2026-12-19-clk-ignore-unused-trial.md#retest-and-removal--2026-12-19-later)
booted that release with unused clocks disabled. USB3, s2idle with a
SuperSpeed device attached, audio, E902, DVFS, Bluetooth, hwrng, SPI NOR and
the RTC all worked, so the argument was removed from the board's boot script
and the installer template.

The [2026-12-19 RTC clock controller record](archive/2026-12-19-rtc-ccu-and-unused-clocks.md)
corrects that retest: on that release the CCUs probed only after
`clk_disable_unused`, so none of their clocks were gated. Registering the RTC
clock controller (SerDes `ref` from `hosc-serdes0`, HYM8563 kept as `rtc0`)
made the pass real. It exposed four faults: the DCXO enable bit, `ahb-cpus`,
the crypto engine's MSI-lite0 clocks and the USB hosts' MSI-lite2 MBus gate.
`7.2.9-a733-rtcccu-20261219T164446-00079-g1fdaea48d706` fixes them and passes
USB3, the hub, crypto self-tests, s2idle and a reboot. The same record covers
the switch from the `a733-boot` wrapper to plain systemd.

The [2026-12-19 AIC8800 factory MAC record](archive/2026-12-19-aic8800-factory-mac.md)
replaces the SID-hash MAC script: the driver asks the chip for its efuse
address (`90:7a:da:76:65:c1`), as the shipped vendor driver does, and reports
the disconnect when an associated link closes.

The [2026-12-19 crypto engine s2idle record](archive/2026-12-19-ce-s2idle-timeouts.md)
stops the TRNG timeouts that the non-freezable hwrng thread caused during
s2idle: `sun60i-ce` refuses tasks between its system suspend and resume.

The
[2026-12-06 DMA, audio, and GPADC validation record](archive/2026-12-06-dma-audio-gpadc-validation.md)
records the guarded promotion of `7.2.9-00040-g5530a41f3054`: sun6i-dma is
now functional (A733 per-channel IRQ registers at pchan `+0x34`/`+0x38` and
35-bit LLI addressing), ES8388 audio over I2S4/TWI7 passes real-time
playback and capture at 48 kHz and 44.1 kHz including full-duplex and
post-s2idle, GPADC0 reads all 8 channels, and eMMC `mmc2` is disabled as an
optional module socket unpopulated on the tested board (superseding the
"no usable driver support" implications for these blocks above; the older
candidates' notes remain historically accurate for their artifacts).

The
[2026-12-12 ES8389 codec and PWM record](archive/2026-12-12-es8389-codec-and-pwm.md)
corrects the audio claim above: the TWI7 codec is an **ES8389** (chip ID
`0x83/0x89`), so the 2026-12-06 "ES8388 audio" result covered I2S4/DMA
timing only (captures were all-zero). With the mainline `es8389` driver
and an MCLK refcount fix, `7.2.9-a733-trial-20261212T220737-00031-gcdf2fba581c4`
passes a codec-internal 1 kHz DAC→ADC loopback, s2idle, and the platform
regression set; analog jacks remain unverified. The same record adds the
`pwm-sun20i` driver for `pwm0`/`pwm1` (register- and sysfs-level checks on
`7.2.9-a733-trial-20261212T221616-00035-g41db842d7db8`; pin waveform not
yet observed). Analog jacks and PWM pin output are classified
**implemented, not hardware-tested**.

The [2026-12-13 hardware spinlock record](archive/2026-12-13-hwspinlock.md)
adds the 32-lock `hwlock@3005000` (sun6i-compatible) with a mainline
`sun6i_hwspinlock` clock/reset lookup fix; all 32 locks pass on
`7.2.9-a733-trial-20261212T223116-00040-g56a501019e7e`.
The [2026-12-13 R-domain PWM record](archive/2026-12-13-r-pwm.md) adds
`r_pwm@7023000` on the same driver (32/32 register-level checks across all
three controllers on `7.2.9-a733-trial-20261212T223635-00042-gf9b2a3ed0658`;
pin output implemented, not hardware-tested).
The [2026-12-13 TWI5/TWI8/TWI9 record](archive/2026-12-13-twi5-8-9.md)
adds three more I2C controllers (pinmux, adapter and clean-NAK sweep on
`7.2.9-a733-trial-20261213T152743-00043-g50aad248dae0`; no slave device
tested; SCL decodes to 300/300/75 kHz, below the DT targets).
The [2026-12-13 UART6 record](archive/2026-12-13-uart6.md) enables
`uart@2506000` on `PI6`/`PI7` (internal-loopback data path, IRQ and pinmux
ownership on `7.2.9-a733-trial-20261213T153409-00044-g7a8e5065d2fa`; pads
and external devices not tested).
The [2026-12-13 crypto engine record](archive/2026-12-13-crypto-engine.md)
adds the `sun60i-ce` driver for `crypto@4603000` (AES-ECB/CBC; a 2,500-case hardware-vs-software cross-check on
`7.2.9-a733-trial-20261213T155422-00051-gb694752efe65`; other modes and the
TRNG are not implemented). The [2026-12-13 crypto hash record](archive/2026-12-13-crypto-hash.md)
adds MD5, SHA-1 and SHA-2 hashes (a 3,314-case cross-check on
`7.2.9-a733-trial-20261213T160651-00053-g6782911ee0ca`; HMAC is not implemented).
The [2026-12-13 crypto TRNG record](archive/2026-12-13-crypto-trng.md) adds the engine's
TRNG as a `hwrng` (function and basic statistics only; entropy quality is not
characterised and no entropy is credited).
The [2026-12-13 crypto CTR record](archive/2026-12-13-crypto-ctr.md) adds `ctr(aes)`; the
engine takes the counter from the IV address; the cross-check caught a wrong
counter. The self-tests were not compiled into these three trials.
The [2026-12-13 crypto XTS record](archive/2026-12-13-crypto-xts.md) adds `xts(aes)`
on the engine's separate AES unit and enables the full kernel crypto
self-tests: all eleven engine algorithms pass them on
`7.2.9-a733-trial-20261213T164548-00057-g6d9afe507501`, plus a 3,614-case
cross-check.
The [2026-12-13 crypto HMAC record](archive/2026-12-13-crypto-hmac.md) runs the
`hmac` template over the engine hashes (all six pass the self-tests on
`7.2.9-a733-trial-20261213T170026-00058-gd66af9dfeb1e`). It uses the standard
hash export format and the engine's state byte order, established on the
board.
The [2026-12-13 crypto GCM record](archive/2026-12-13-crypto-gcm.md) adds
`gcm(aes)` (self-tests pass on
`7.2.9-a733-trial-20261213T173219-00059-g97942c6e94af`); it documents the
measured AAD word-alignment rule of the engine.
The [2026-12-13 crypto DES record](archive/2026-12-13-crypto-des.md) adds
ECB/CBC DES and 3DES (self-tests pass on
`7.2.9-a733-trial-20261213T174450-00060-g7ec3c2dd5cdf`).
The [2026-12-13 crypto SM4 record](archive/2026-12-13-crypto-sm4.md) adds
ECB/CBC SM4 (self-tests pass on
`7.2.9-a733-trial-20261213T175441-00061-g44ff75891a5f`); the
[SM4 CTR record](archive/2026-12-13-crypto-sm4-ctr.md) adds CTR (needs an
engine reset after each operation; `…T184238-00062-g0dc6b3e03064`).
The [2026-12-13 AES mode sweep](archive/2026-12-13-crypto-modes.md) found OFB
and CFB1 modes on the engine but adds nothing, because the kernel has no
software OFB/CFB to test them against or consume them.
The [2026-12-18 asymmetric/PRNG record](archive/2026-12-18-crypto-asym-prng-spec.md)
measures the engine's RSA/ECC unit, PRNG and DRBG with a lab-only raw-task
interface and adds no driver. RSA, ECC (including ECDSA sign/verify and EC
ElGamal) and SM2 (sign, verify, encrypt core, key exchange) are mapped, but they are
slow, leak scalars through timing, and the verifiers are unsafe: ECDSA verify
accepts `(0, 0)` and SM2 verify rejects valid signatures with `r + s ≥ n`. The
PRNG is fully specified as a SHA-1 chain stepped by a 15-bit LFSR (byte-exact
model); the DRBG writes nothing.

The [2026-12-23 audio jack record](archive/2026-12-23-audio-jack.md) covers the first
listening test on 7.4: headphone output works with the channels the right way round, and
the headset microphone records speech on the right channel, with clicks that follow Wi-Fi
traffic. An optional capture filter removes most of them while Wi-Fi is quiet. One of five
cold starts in that session did not come up; it ended before BL31, cause unknown.

The [2026-12-23 HDMI record](archive/2026-12-23-hdmi-first-contact.md) covers a lab module
that read the HDMI controller ID, hotplug and the EDID of a TV. A second lab module then showed
a [1080p60 test picture](archive/2026-12-23-hdmi-first-picture.md). A third showed an
[image from memory](archive/2026-12-23-display-engine-first-image.md) through the display engine.
The [DRM driver record](archive/2026-12-23-hdmi-drm-driver.md) covers the real driver: a 1080p60
console on HDMI at boot that survives s2idle and replugging the cable. The
[4K record](archive/2026-12-23-hdmi-4k-sound-video.md) adds 3840x2160 at 60 Hz, HDMI sound and 4K video.

PCIe and the M.2 slot work with an NVMe drive, also after s2idle, see the
[record](archive/2026-12-23-pcie-nvme-driver.md).

The [IR receiver](archive/2026-12-26-ir-receiver.md) is prepared for a module on header pin 7; none was found on the board.

The [2026-12-30 NPU record](archive/2026-12-30-npu-etnaviv-teflon.md) covers etnaviv
and Mesa's Teflon running MobileNet v1 on the NPU: bit-identical to the CPU result,
3.95 ms against 77.97 ms, on release `7.4.0-a733-v74-00212-gbcc7cfb66ddb` with a
module carrying the GC9000 rev 9202 hwdb entry.

The [2026-12-28 AICSemi Wi-Fi driver record](archive/2026-12-28-aic-v6-wifi-test.md) covers the
switch to the chip maker's posted driver, with Bluetooth, monitor mode and injection, and the installed
release `7.4.0-a733-v74-00205-g1eb5cf3c6f9f`.

The [2026-12-27 AIC8800 boot retry record](archive/2026-12-27-aic8800-boot-retry.md)
adds retries for a lost SDIO write confirmation and for the HCI reset that races the
Bluetooth patch upload. The first trial used replacement modules on the existing
00137 build; a guarded OTA trial then booted the feature branch release
`7.4.0-a733-v74-00141-gcd86f3a62615` on trial and normal reboots with Wi-Fi and
Bluetooth working. It also records that the board has no HYM8563 backup cell:
cold starts set its voltage-low flag until NTP synchronization writes `rtc0`.

Other December records:

- [Linux 7.4 migration, video decoder, GPU and NPU](archive/2026-12-22-linux-7.4-video-gpu-npu.md) — the first 7.4 runs and the vendor NPU numbers.
- [Display and HDMI survey](archive/2026-12-22-display-hdmi-survey.md) — offline survey of the display blocks.
- [Mainline U-Boot first boot](archive/2026-12-22-mainline-u-boot.md) and [installed on the board](archive/2026-12-22-mainline-u-boot-installed.md) — BL33-only over vendor boot0 and BL31; the card was later moved to the open chain.
- [Open DRAM training](archive/2026-12-23-open-dram-training.md) and [USB boot rehearsal](archive/2026-12-26-usb-boot-rehearsal.md) — our own RAM training and SPL rehearsals in the emulator; superseded by D'Silva's SPL installed on 2026-12-29 ([README](../patches/wip/uboot-a733-dldo1/README.md)).
- [Code cleanup](archive/2026-12-26-code-cleanup.md) and [cleanup branch board tests](archive/2026-12-27-cleanup-branch-board-tests.md) — the 29 cleanup commits tested one by one.
- [CPU clocks ran 26/24 too fast](archive/2026-12-27-cpu-pll-26mhz.md) — the 8.3% overclock fixed on 2026-12-27.
- [PRCM and PWM clock check](archive/2026-12-27-prcm-pwm-clocks.md) — other users of the 24 MHz placeholder after the DCXO fix.
- [GPIO header map](archive/2026-12-23-gpio-header.md) — internal pulls only; no signal was observed at a header pin.
- [Pin voltage modes and chip revisions](archive/2026-12-28-pin-voltage-modes.md) — Rev A and Rev B differ; the posted fix is for another revision.
- [Jerome Brunet's Ethernet driver](archive/2026-12-28-gmac-posted-driver.md) — his v3 replaced ours; the internal transmit clock works, 945/940 Mbit/s.
- [The system runs from the NVMe drive](archive/2026-12-28-root-on-nvme.md) — root on the SSD since 2026-12-28; the card holds `/boot` and the fallback.
- [Temperature sensors and RAM timings](archive/2026-12-28-sensor-and-dram-readout.md) — sensors read; the simulator RAM table is wrong, do not flash it.
- [H.264 encoder, VP9 decoding and the screen over Wi-Fi](archive/2026-12-28-video-encoder-vp9-screen.md) — the video engine on 2026-12-28.
- [What upstream has for the A733](archive/2026-12-28-upstream-audit.md), [what else to send](archive/2026-12-26-upstream-survey.md) and [which fixes are still worth sending](archive/2026-12-26-upstream-fixes.md) — upstream status and the mail pile.

## Trees

| Tree | Role |
|---|---|
| `projects/sun60iw2-upstream/` | Reviewable source |
| `kernels/a733-v7.4/` | Integration source and board default; evidence linked above |
| `kernels/a733-v7.2.9/` | Previous integration tree, kept as fallback |
| `kernels/a733-v7.1.3/` | Preserved hardware-proven fallback |
| `kernels/a733-v7.4-lab/`, `kernels/a733-v7.2.9-usb3/` | Lab worktrees, experimental only; not authority for upstream choices |

## Hardware-validation rule

A declaration becomes a validation claim only when a captured test identifies
the exact Image/DTB, source revision, serial or console output, and result.
Store evidence outside permanent prose or in a dedicated test record; refresh
`status.md` afterward so source/artifact provenance remains visible.
