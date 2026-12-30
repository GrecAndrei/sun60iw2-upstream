# A733 Wi-Fi SDIO bring-up

Orange Pi 4 Pro soldered AIC8800 on SMHC1 (`mmc1`). Integration tree:
`kernels/a733-v7.4`, the board default; 7.2.9 and the 7.1.3 boot set are fallbacks. Driver and board helpers are documented in
[`../aic8800.md`](../aic8800.md).

## Established wiring and software state

- SDIO uses `PG0`–`PG5` on SMHC1, mux value 2.
- BLDO5 (PG) and CLDO1 (PM) at 1.8 V, both `regulator-always-on`.
- `mmc1` has `vmmc-supply = <&reg_wifi_vmmc>`, a fixed 3.3 V always-on rail
  (the MMC core takes the slot's voltage range from it); no `vqmmc-supply`.
  Bring-up is high-speed only until UHS is re-enabled deliberately.
- `WL_REG_ON` is PM1 (active high → active-low reset in `mmc-pwrseq-simple`),
  with vendor 50 ms post-assert and 100 ms power-off delays.
- A733 SMHC v5p3 timing matches vendor 400 kHz defaults (CMD drive 180°,
  DAT 90°, NTSR sample 0, `CSDC=3`, HS400 cleared in `EDSD`).
- Main PIO: `SUNXI_PINCTRL_AUTO_POWER_SWITCH` + `SUNXI_PINCTRL_SUN60_LAYOUT`
  (TYPE_4). Do not use D1 `NEW_REG_LAYOUT` or A523 `ELEVEN_BANKS` on the
  main controller.
- Only the disabled `mmc2` lists the STORE/MBUS/MSI_LITE gate clocks; `mmc0`
  and `mmc1` have just `ahb` and `mmc` (see `sun60i-a733.dtsi`). The board's SD
  card holds `/boot`; the root filesystem is on the NVMe drive since
  2026-12-28.
- Systemd is PID 1 on the Arch rootfs. On the current kernel udev autoloads
  the in-tree AICSemi `aic8800_fdrv` module from the SDIO modalias and
  `aic8800-wifi.service` is skipped (its `ConditionPathExists=!`); that
  service only runs for the 7.1.3 fallback. Optional `wpa_supplicant@wlan0` /
  `dhcpcd@wlan0` drop-ins order after it. Ship `/lib/firmware/regulatory.db`
  or monitor channel sets fail with `-EINVAL`.

## Validated ladder (stop at the first failure)

1. **Rails / REG_ON** — BLDO5/CLDO1 at 1.8 V; PM1 high after pwrseq.
2. **SDIO enum** — `mmc1: new high speed SDIO card`; functions
   `c8a1:0182` (boot) and `c8a1:0082` (runtime).
3. **Firmware handoff** — dmesg: `firmware started`, then `wlan0` (no `-110` / probe deadlock).
4. **netdev** — `wlan0` present after module load (udev on current kernels,
   `aic8800-wifi.service` on the 7.1.3 fallback).
5. **Station** — `iw` / `wpa_supplicant` scan and associate.
6. **Monitor** — `wifi-monitor.sh 6` (or `iw dev wlan0 set type monitor`
   then set channel/freq). Confirm with `tcpdump -i wlan0 -c 20 -n -e`.
   There is **no** `iw … interface add mon0` support.
7. **Inject** — `wifi-inject-probe.py wlan0`; expect non-blocking sends and
   rising `tx_packets` / possible `tx_dropped` under queue pressure.

If the module was not found, `/root/wifi-up.sh` probes the slot again.

## Current diagnostic baseline

Use a wall / PD supply (≥3 A). After a normal systemd boot:

```text
aic8800_boot_sdio ... firmware started
aic8800-wifi: wlan0 UP
```

If CMD5 still times out (`int=00000104 status=000001e6`), check rails,
PM1, and TYPE_4 pinctrl before loading modules. Do not load AIC modules
until the SDIO card enumerates.

## Vendor control reference

Orange Pi release 1.0.6 Ubuntu,
SHA-256 `0b5f284f943d7d19f7a00c317f396931b0e8e7e9d593922c342699f09ab9340b`.
Shipped DTB + `aic8800_bsp.ko` define the power/rescan sequence (50 ms after
PM1, then MMC redetect, wait for `c8a1:0182`). Phone USB power is not enough
for RF bring-up.
