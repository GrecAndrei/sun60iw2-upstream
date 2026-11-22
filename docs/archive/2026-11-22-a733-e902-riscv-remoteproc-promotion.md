# 2026-11-22 Allwinner A733 XuanTie E902 RISC-V RemoteProc, Dual-Bank Msgbox, Upstream LED Triggers, and Promotion

## 1. Scope & Primary Binary Evidence

This record documents end-to-end bring-up, hardware validation, and guarded promotion
of the Allwinner A733 (`sun60iw2`) embedded **T-Head XuanTie E902 (32-bit RV32EMC)**
coprocessor under standard upstream Linux `remoteproc`, `mailbox`, and VirtIO `rpmsg`
(`rpmsg-tty`) subsystems on the Orange Pi 4 Pro, **without modifying the board
bootloader (`boot0`, `BL31`/`monitor.fex`, or `U-Boot`)**.

### Shipped Orange Pi 4 Pro Boot Firmware Audit (IDA Pro + Disassembly)

Primary binaries inspected from the board's exact boot package
(`artifacts/builds/u-boot-a733-reliable-repro-a/`):
- `monitor.fex` (BL31): SHA-256 `8af16b86ae8e2eff634a3ebca76a8cdf3c10b3540387573d46c3d785545b2632`
- `scp.fex` (vendor ARISC): SHA-256 `07e6b97628101963e7944e012948c4bdf721f914bad347acd7dfbde89db42749`

Findings verified in `monitor.fex` (loaded at `0x48000000`) and `scp.fex` (linked at `0x40004000`):
- `sub_4800C3B8` (`sunxi_security_setup`): opens `R_TZMA` (`0x07003000..0x07003008 = 0`, making
  SRAM A2 Non-Secure) and `R_SPC` ports 0–2 (`0x07002004/14/24 = 0xffffffff`). Live silicon
  read/write read-back on the Orange Pi 4 Pro confirmed Non-Secure EL1 can read and write
  `E902_STA_ADD_REG` (`0x07032204`, tested `0x40004000 -> 0x40004004 -> 0x40004000`) and
  `R_CPUCFG + 0x08` (`0x07050008`) with stock BL31 and zero SErrors.
- `sub_4800AE88` (`arisc_startup`, SMC `0x8000ff10`): copies `scp.fex` to ARM physical
  `0x00044000` (usable 192 KiB of SRAM A2: `0x00044000..0x00073FFF`), writes `0x00010003`
  to `R_CCU + 0x21c`, writes `0x40004000` to `0x07032204`, sets bit 0 of `0x07050008`
  (E902 core reset release), and enables `R_CCU + 0x210` bit 31.
- `sub_480019F0` / `sub_48001BF4` / `sub_48001B18`: confirmed the dual-bank hardware message
  box register layout (`CPUX` local bank `0x03004000` GIC SPI 0, `CPUS` remote bank
  `0x07094000`, `RD_IRQ_EN` `+0x20`, `RD_IRQ_STA` `+0x24`, `MSG_STA(ch)` `+0x60 + 4*ch`,
  `MSG_FIFO(ch)` `+0x70 + 4*ch`, 4 channels, 8-word FIFOs).
- `scp.fex` disassembly + live readback (`0x07021010 = 0x1`, `0x07021014 = 0x0`): `scp.fex`
  is pure RV32EMC (16 GPRs `x0..x15`), never enables `R_WDG` (`0x07021000`), and polls
  msgbox while Linux runs.
- `sub_4800854C` (`pwr_domain_on`) brings up ARM CPUs 1–7 directly without `scp.fex`,
  and Linux `axp20x` handles `poweroff` over `s_twi0`. However, `sub_48008110`
  (`psci_system_reset`, priority `129`) delegates reset to `scp.fex` over msgbox channel 3.
  Therefore, `drivers/watchdog/sunxi_wdt.c` was updated for `allwinner,sun60i-a733-wdt`
  with `wdt_srst = 0x08` and `restart_priority = 192` so Linux `reboot` always resets
  cleanly through hardware `WDT0` (`0x02050000`) even when the E902 is halted or running
  user firmware instead of `scp.fex`.

## 2. Architecture & Upstream-Aligned Kernel Changes

- **Integration commits (`kernels/a733-v7.2.9`, `debug/a733-v7.2.9`):**
  - `48bdaf138` — `arm64: allwinner: a733: add XuanTie E902 remoteproc, dual-bank msgbox, and WDT0 reboot priority`
  - `a476c017e` — `remoteproc: sun60i-e902: fix kick message lifetime, use knows_txdone, and enable standard LED triggers`
- **DT bindings (passed `dt_binding_check` and `CHECK_DTBS=y` with zero new warnings):**
  - `Documentation/devicetree/bindings/mailbox/allwinner,sun60i-a733-msgbox.yaml`
  - `Documentation/devicetree/bindings/remoteproc/allwinner,sun60i-a733-rproc.yaml`
- **Drivers:**
  - `drivers/watchdog/sunxi_wdt.c`: `allwinner,sun60i-a733-wdt` hardware `wdt_srst` + restart priority `192`.
  - `drivers/mailbox/sun60i-msgbox.c`: dual-bank A733 mailbox controller (`CONFIG_SUN60I_MSGBOX=m`), 4 bidirectional channels, brief atomic FIFO-space wait.
  - `drivers/remoteproc/sun60i_e902_rproc.c`: XuanTie E902 remoteproc driver (`CONFIG_SUN60I_E902_RPROC=m`, `auto_boot = false`). Halts the E902 core (`0x07050008` bit 0 = 0) before loading firmware, verifies `E902_STA_ADD_REG` read-back before releasing reset, partitions the 192 KiB usable SRAM A2 (`0x00044000..0x00073FFF` ↔ E902 `0x40004000..0x40033FFF`) into `64 KiB` firmware + `8 KiB` `vdev0vring0` + `8 KiB` `vdev0vring1` + `112 KiB` `vdev0buffer` coherent DMA pool (avoiding E902/DDR bus read ordering hazards), and uses persistent `vq_msgs[]` with `knows_txdone = true` + `mbox_client_txdone()`.
- **Standard upstream LED triggers:** enabled `CONFIG_LEDS_TRIGGER_{TIMER,ONESHOT,HEARTBEAT,CPU,ACTIVITY,DEFAULT_ON,NETDEV,PANIC}=y` for `green:status` (`PB6`).
- **Bare-metal RV32EMC firmware (`tools/e902-firmware/`):** freestanding C + RV32E startup stub built with `clang --target=riscv32 -march=rv32emc_zicsr -mabi=ilp32e` and `ld.lld`. Exposes `.resource_table` (`RSC_TRACE` → `trace0` + `RSC_VDEV` `VIRTIO_ID_RPMSG` with `VIRTIO_RPMSG_F_NS`) and announces `"rpmsg-tty"` on endpoint `0x400` (`/dev/ttyRPMSG0`).
- **Upstream-ABI root CLI & Python helper (`tools/a733-ctl/`):** `a733-riscv`, `a733-led`, and `a733_ctl.py` — thin userspace wrappers strictly over `/sys/class/remoteproc/remoteproc0`, `/dev/ttyRPMSG0`, `debugfs/trace0`, and `/sys/class/leds/green:status`.

## 3. Exact Artifacts & Hardware Validation

- **Board / boot media:** Orange Pi 4 Pro (8 GiB LPDDR5, Rev 1.3.2), SD root `/dev/mmcblk0p1` UUID `6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf`
- **Sealed promoted bundle:** `artifacts/builds/a733-e902-v2-20261122`
  - Release: `7.2.9-a733-e902-v2-20261122-00024-ga476c017e705`
  - `Image` SHA-256: `71c91a36c9dbe0d28b6e159ce085f4b1d8b695201388bc0a3deced0b707e8017`
  - `sun60i-a733-orangepi-4-pro.dtb` SHA-256: `e4dc4e0126a2aff53a0abfb44fc927fb0ac3bc089fe5eadecd463a71ee3daa40`
  - `SHA256SUMS` SHA-256: `b99cd963447a6c6c8ccea54a5add6377ec477e09f68234100e4e074db7e176dd`
- **E902 RV32EMC firmware (`/lib/firmware/a733-e902.elf`):**
  - SHA-256: `28421262195b9afe879a872804d960a28eab7156883983902cde22101f8e4f5f` (15,272 bytes, `ELF32 RISC-V`, flags `0x9 RVC RVE`, entry `0x40004000`, zero `x16..x31` registers)
- **UART capture log:** `artifacts/logs/uart/a733-uart-20261122T183417.216519Z.{log,raw}`

### Trial 1 Fault Discovery & Automatic Guarded Recovery
- Initial trial `a733-e902-20261122` (`48bdaf138`, boot ID `cf5e4e61-b42a-43aa-a163-35a9a2f6b0d2`) booted E902 on first try (`misa=0x40101014`, `mvendorid=0x000005b7`), created `/dev/ttyRPMSG0`, and answered live commands at ~58 µs, but caught a real bug during the 1,000-msg burst test: passing a stack-local `u32 msg` pointer to `mbox_send_message()` with `txdone_poll` overflowed `MBOX_TX_QUEUE_LEN` and dereferenced an expired stack slot in `txdone_hrtimer`.
- The `panic=10` + WDT0 priority-192 restart cleanly reset the board while E902 was running `a733-e902.elf` (proving hardware reboot without `scp.fex`), and the OTA guard automatically rolled back to `a733-bt-20261122`.

### Trial 2 (`a733-e902-v2-20261122`) Full Pass & Promotion
- **Guarded OTA trial boot ID:** `51b52410-c673-40ab-854b-9562872979e5`
  - **E902 CSR readback via `trace0` & `/dev/ttyRPMSG0`:**
    `misa=0x40101014` (`RV32EMC`), `mvendorid=0x000005b7` (T-Head), `marchid=0x00000000`, `mimpid=0x00000000`, `mhcr=0x00000000`, `DRIVER_OK vring0=0x40014000 vring1=0x40016000 gfeatures=0x00000001`.
  - **Live commands (`a733-riscv send`):** `add 1337 42 -> sum=1379`, `mul 12345 6789 -> prod=83810205`, `echo` exact match, `ping -> pong 1 cycles=...`.
  - **2,000-message RPMsg burst benchmark (`a733-riscv bench 2000`):**
    **2000/2000** round-trips in **108.14 ms** (**54.1 µs avg, 37.9 µs min, 102.7 µs max, 18,493.7 msgs/s**), `4,026` hardware GICv3 SPI 0 `3004000.mailbox` IRQs, **0 errors/warnings/Oops**.
  - **Lifecycle stability:** **10/10** consecutive `a733-riscv restart` + live `mul` computation cycles passed (`prod=1000` through `prod=10000`).
  - **Upstream LED triggers (`a733-led`):** verified `on`, `off`, `blink 150 150` (`timer`), `oneshot`, `netdev wlan0` (link/tx/rx), `cpu0`, `activity`, and `heartbeat` restoration.
  - **Python API (`a733_ctl`):** verified `RiscvCore().send("add 2026 733") -> "sum=2759"` and `StatusLed().status()`.
  - **Coexistence:** WDT `active` (`16 s`), THS `48.6–49.8 °C`, DVFS `1008 MHz`, RTC `2026-11-22 21:54:32 UTC`, Wi-Fi `wlan0` `192.168.50.166`, Bluetooth `hci0`, SPI NOR `spi0.0` (`16 MiB`), USB `a733-usb-host.service` `active`.
- **Promotion & live-E902 normal reboot:**
  - Promoted via `/usr/local/sbin/a733-ota-commit.sh`: `/boot/Image` (`71c91a36…`) and `/boot/sun60i-a733-orangepi-4-pro.dtb` (`e4dc4e01…`) verified; OTA guard sector `65520` cleared (`00 00 00 00`); `/boot/a733-ota/rollback` (`a733-bt-20261122`) and `/boot/a733-preserved-7.1.3` checksum-verified intact.
  - Triggered normal `reboot` **while `remoteproc0` was running `a733-e902.elf`**; hardware WDT0 reset cleanly without BL31 hang.
  - **Normal reboot boot ID:** `997ed825-ecf2-4439-a8b8-2f54d52b9898` — guard sector `00 00 00 00`, `a733-riscv start` + `info` + `bench 500` (**500/500 in 29.55 ms, 59.1 µs avg, 16,918.5 msgs/s**), `a733-led` `heartbeat`, WDT/BT/SPI-NOR/USB/RTC/Wi-Fi all healthy.

## 4. Known Limitations

- Repurposing the E902 replaces the vendor `scp.fex` ARISC firmware once `remoteproc0` is started; system suspend-to-RAM (S3) remains unsupported and out of scope.
- Both E902 code (`64 KiB`) and VirtIO RPMsg pools (`128 KiB`) are intentionally kept in on-chip SRAM A2 (`0x00044000..0x00073FFF`) rather than DDR DRAM to avoid A733 E902/DDR bus read-ordering glitches.
- The 25-patch export under `patches/wip/linux-v7.2.9/` remains a WIP integration export and not a submission-ready upstream series.
