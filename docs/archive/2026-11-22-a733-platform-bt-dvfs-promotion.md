# A733 Orange Pi 4 Pro platform, DVFS/THS, RTC, SPI NOR, Bluetooth, and promotion record, 2026-11-22

## Scope and promoted artifact

This record documents hardware validation and guarded promotion of the integrated
Linux v7.2.9 Orange Pi 4 Pro build incorporating Ethernet, Bluetooth 5.4,
speed-bin DVFS, calibrated thermals, battery-backed RTC, SPI NOR flash, status
LED, persistent Wi-Fi/Ethernet MAC addressing, and boot/service fixes.

- **Board & media:** Orange Pi 4 Pro (Allwinner A733 / sun60iw2, SID `dvfs_ori=0x04` → `vf0400`), SD root UUID `6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf`.
- **Integration kernel tip:** `kernels/a733-v7.2.9` (`debug/a733-v7.2.9`) at `c386d48f2465fc1becbba47dd269e40689ae48a2` (commits `7b9c308e5`, `e192fbcc2`, `b42b5f19a`, `89b99298f`, `c386d48f2`).
- **Maintained WIP export:** 22 patches under `patches/wip/linux-v7.2.9/`, base `v7.2.9` (`5fce161649b4d779d1b76d9fcd52dc77779774b8`), expected tree `11e219947c07f276d5fcb442983c8c9fc63080d7`, clean `git-am` replay `PASS`.
- **Sealed promoted bundle:** `artifacts/builds/a733-bt-20261122`
  - Release: `7.2.9-a733-bt-20261122-00022-gc386d48f2465`
  - Vermagic: `7.2.9-a733-bt-20261122-00022-gc386d48f2465 SMP preempt mod_unload aarch64`
  - Image SHA256: `cbc1dffdf54beefc58ce040fec7907dece844fc7528adee98b78e8f58e758f04`
  - DTB SHA256: `ec84569d0724d92f625b520b3de30d97df5a9b5f0321009c6e74c6650d70f3bd`
  - `SHA256SUMS` SHA256: `74220c0e0f4b91c128862fa2171533ae2b992d932c25254fcd87d0d9d13ec460`
- **UART capture:** `artifacts/logs/uart/a733-uart-20261122T183417.216519Z.{log,raw}` (continuous capture across all trials, promotion, and normal reboot).
- **Retained fallbacks (checksum-verified intact):**
  - `/boot/a733-ota/rollback`: `7.2.9-a733-usb3-default-20261119-00017-g11a1a6836c64`
  - `/boot/a733-preserved-7.1.3`: preserved 7.1.3 fallback pair

## Shipped-binary bugs identified and fixed

1. **THS calibration sign inversion (`drivers/thermal/sun8i_thermal.c`, generated via `generators/generate_thermal.py`):**
   - IDA decompilation of shipped `vmlinux-5.15.147-sun60iw2` (`sun60iw2_ths_calibrate @ 0xae93c0`, `artifacts/re/ubuntu-v5.15.147/vmlinux-arm64.elf.i64`) confirmed `cdata = 2048 - (100 * ft_temp - sensor_temp) / -62`.
   - Prior generated code inverted the numerator (`sensor_temp - ft_temp * 100`), shifting sensor readings +3.5 to +4.9 °C high on this board.
   - Hardware readback of `0x025220a0..0xa8` after fix: `0x07dd07e4`, `0x07e307e4`, `0x000007d9` (exact match to shipped kernel calibration); idle readings shifted from `55.3–58.3 °C` to `51.5–53.7 °C`. Regression test added in `scripts/test-a733-readiness.py`.

2. **CPU OPP non-monotonic undervolt bug & A733 `sun50i-cpufreq-nvmem` speed-bin wiring:**
   - The previous plain `operating-points-v2` table had non-monotonic voltages (`1416 MHz @ 800 mV` on cluster 0, `1704 MHz @ 1000 mV` below `1608 MHz @ 1050 mV`, and `1896–1944 MHz @ 1000 mV` below `1800 MHz @ 1050 mV`), and `generate_defconfig.py` had a typo (`CONFIG_ARM_SUN50I_CPUFREQ_NVMEM` instead of `CONFIG_ARM_ALLWINNER_SUN50I_CPUFREQ_NVMEM`).
   - Added `allwinner,sun60i-a733-operating-points` to `drivers/cpufreq/sun50i-cpufreq-nvmem.c`, `cpufreq-dt-platdev.c` blocklist, and `allwinner,sun50i-h6-operating-points.yaml`, mapping SID `0x4c` (`dvfs_bak ?: dvfs_ori`) across all 10 shipped `vf0100..vf0501` bins with slowest-bin fallback.
   - Passed `dt_binding_check` and `CHECK_DTBS=y` with zero warnings.

3. **Bluetooth (`aic8800` + `uart1` + `8250_dw` hardware AFCE):**
   - Shipped `aic8800_bsp.ko` (`aicbt_init_0 @ 0x7cd8`, `aicbt_patch_table_load @ 0x7628`) loads `fw_adid_8800d80_u02.bin` (`0x201940`), `fw_patch_8800d80_u02.bin` (`0x1e0000`), and `fw_patch_table_8800d80_u02.bin` (with `uart_baud=1500000`, `flowctrl=1`, `lpm=0`) over SDIO before Wi-Fi app start. Implemented in `generators/templates/aic8800/drivers__net__wireless__aicsemi__aic8800__fw_protocol.c.in` (best-effort so missing BT blobs never break Wi-Fi).
   - Fixed board `uart1_pins` from incorrect `PK20..PK23` (mux 8) to `PG6..PG9` (mux 2, matching `vendor.dts` `phandle 0x37` and `pinctrl-sun60iw2.c`), removed broken 8250 DMA properties on `uart1`, and wired `PM2`/`PM3` (`reset-gpios`/`device-wakeup-gpios`) in `hci_aic8800.c`.
   - Live register inspection of `0x02501000` revealed `UART1_CPR = 0x00000000` and `UART1_MCR = 0x0b` (`UART_MCR_AFE = 0`): because A733 `uart1..uart6` have 256-byte FIFOs rather than 64-byte FIFOs, `8250_port.c` did not set `UART_CAP_AFE`, causing 245-byte `HCI_OP_WRITE_EIR` (`0x0c52`) to overflow the BT controller RX FIFO. Added `allwinner,sun60i-a733-uart` (`DW_UART_CPR_AFCE_MODE` + 256-byte FIFO) to `drivers/tty/serial/8250/8250_dw.c` and `snps-dw-apb-uart.yaml`.

4. **Additional platform & service fixes:**
   - `s_twi2` (`0x07085000`, `PL10`/`PL11` mux 3) + `haoyu,hym8563` @ `0x51` (`/dev/rtc0`, `CONFIG_RTC_CLASS=y`, `CONFIG_RTC_HCTOSYS=y`, `CONFIG_RTC_DRV_HYM8563=y`).
   - `spi0` (`0x02540000`, `PC2`/`PC3`/`PC4`/`PC12` mux 5, `allwinner,sun55i-a523-spi`) + `jedec,spi-nor` (`XM25QU128C` 16 MiB SPI NOR, modular `CONFIG_SPI_SUN6I=m`, `CONFIG_MTD_SPI_NOR=m`).
   - Green status LED on `PB6` (`gpio-leds`, `[heartbeat]` trigger).
   - Fixed `clk-a733-serdes-usb-bus.c` OF warnings (`of_property_read_bool` → `of_property_present`) and updated `scripts/tests/a733-serdes/kernel-shim.h` (all C ownership tests pass).
   - Cleaned legacy vendor properties from disabled `gmac1` in `sun60i-a733.dtsi`.
   - Fixed `configs/a733-usb-host.service` to accept both `/lib/modules/%v/drivers/...` and `/lib/modules/%v/kernel/drivers/...` module layouts.
   - Added persistent SID-derived locally-administered MAC assignment in `scripts/aic8800-wifi-bringup.sh` when `addr_assign_type == 1` (`ce:df:5a:34:fe:7f` on this board).
   - Enabled `CONFIG_AUTOFS_FS=y`, `CONFIG_BPF_SYSCALL=y`, `CONFIG_CGROUP_BPF=y`, and `CONFIG_I2C_CHARDEV=y`.

## Hardware validation summary

- **Ethernet edge cases** (boot ID `833cac6b-2244-4488-ab81-828795cceb0a`, `a733-gmac210-20261122`, and repeated on promoted `a733-bt-20261122`):
  - No-link `ip link set end0 up` (host `enp0s20f0u1` down, `Link detected: no`): `UP_RC=0`, zero DMA reset errors; immediate `1Gbps/Full` on carrier return.
  - 100Base-T Full (`0.661/0.615 ms`), 10Base-T Full (`2.918/2.845 ms`), and 1000Base-T Full recovery (`0.469/0.440 ms`): 15/15 bidirectional 1452B full-MTU pings at every speed, 0% loss, 0 CRC errors.
  - Live `dnsmasq` DHCPv4 lease (`10.77.77.60/24`) + 15/15 bidirectional 1472B full-MTU IPv4 pings: 0% loss, 0 CRC errors.
  - Persistent `end0` MAC (`b6:6f:62:f1:d9:88`) verified across reboots via `systemd` `99-default.link`.
- **DVFS & active thermal cooling** (boot ID `04be1dbe-c4d6-4e21-ab52-071813bee6a9`, `a733-complete-20261122`):
  - `policy0` (A55 x6, `axp8191-dcdc5`): stepped through all 9 `vf0400` OPPs `408–1800 MHz` (`800/800/800/800/840/880/920/960/1000 mV`), exact readback, `54.7–55.4 °C`.
  - `policy6` (A76 x2, `axp8191-dcdc3`): stepped through all 12 `vf0400` OPPs `408–1992 MHz` (`800/800/800/800/800/820/840/870/920/970/1000/1050 mV`), exact readback, `55.4–56.0 °C`.
  - Cooling throttle test: `cooling_device0` state `4` throttled `1800 MHz (1000 mV) → 1392 MHz (840 mV)`; `cooling_device1` state `6` throttled `1992 MHz (1050 mV) → 1512 MHz (820 mV)`; release restored full clocks/voltages cleanly. Brief `schedutil` test scaled both clusters down to `800 mV` (`1200/1392 MHz`).
- **Bluetooth 5.4** (boot ID `acfe31bb-91d0-4ea4-9a72-e276bbaf2f9e`, `a733-bt-20261122`):
  - `UART1_MCR = 0x2b` (hardware AFCE active); `aic8800_boot_sdio` loaded BT patch `Jul 11 2024 10:38:54 - git 73d2ce5`.
  - `HCIDEVUP(0)` succeeded (`flags=0x5` UP+RUNNING), 83/83 HCI commands/events, 0 RX/TX errors, factory BD_ADDR `90:7A:DA:76:65:C2`, manufacturer `2875` (AICsemi), `hci_version=13` (BT 5.4).
  - Live over-the-air BLE scan received 169 HCI events and discovered 12 nearby BLE devices (RSSI `-68` to `-97 dBm`).
- **RTC, SPI NOR, LED, Wi-Fi, USB2+USB3, Watchdog** (trial `acfe31bb` + promoted normal boot `8d639f0c-0d2f-4c6d-92fd-0ae41e8f3dee`):
  - `/dev/rtc0` (`rtc-hym8563 1-0051`) persisted time across reboot and restored system clock at boot via `hctosys` (`xin32k` 32768 Hz active).
  - `/dev/mtd0` (`spi0.0`, 16 MiB) read-only JEDEC ID `204118` (`XM25QU128C`) + valid SFDP.
  - `green:status` LED active with `[heartbeat]` trigger.
  - `wlan0` kept persistent SID MAC `ce:df:5a:34:fe:7f` and consistent DHCP IP `192.168.50.166` across reboot.
  - `a733-usb-host.service` auto-started on boot (`active`), all 6 USB buses + Terminus 4-port hub + UTMI handoff up.
  - `end0` reached `1000Mb/s Full`, 15/15 full-MTU pings on trial and 5/5 on normal boot, 0 CRC errors.
  - Guarded promotion via `/usr/local/sbin/a733-ota-commit.sh` verified all hashes, cleared guard sector to `00 00 00 00`, preserved `a733-ota/rollback` and `a733-preserved-7.1.3`, and passed normal reboot (`8d639f0c-0d2f-4c6d-92fd-0ae41e8f3dee`, watchdog `active`).

## Remaining limitations

- Full 1 Gbit/s Ethernet saturation against a native gigabit peer remains untested (host test peer is a USB 2.0 `r8152` adapter capped near 357 Mbps).
- Audio (`twi7`/`es8388` + `i2s4` + `bldo2`), Display/HDMI/GPU, PCIe, eMMC (`mmc2`), and suspend/resume remain out of scope / not yet enabled.
- `spi-nor` logs a harmless `supply vcc not found, using dummy regulator` notice, and `sun6i-spi` / `uart1` run cleanly in PIO mode without DMA channels.
- The 22-patch export remains WIP and is not a submission-ready upstream patch series.
