# AIC8800 factory MAC address instead of the SID script — 2026-12-19

## Scope

This record covers the last MAC workaround in the remaining-workaround
inventory of the [`clk_ignore_unused` record](2026-12-19-clk-ignore-unused-trial.md).
Before this change, the AIC8800 driver fell back to a random address and
`aic8800-wifi-bringup.sh` replaced it with a locally administered address
hashed from the SoC SID (`ce:df:5a:34:fe:7f`). A udev link file
(`10-aic8800-wlan.link`) kept systemd from replacing that address.

Board: Orange Pi 4 Pro. The root UUID `6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf` was
checked.

## Evidence

- **The chip has a factory address.** Bluetooth already reported the factory
  BD_ADDR `90:7A:DA:76:65:C2` (see the
  [2026-11-22 record](2026-11-22-a733-platform-bt-dvfs-promotion.md)).
- **The shipped vendor driver reads the Wi-Fi address from the chip.**
  `aic8800_fdrv.ko` from the board's vendor 5.15 module tree (SHA256
  `933dddb411782514af2499a9aa60e376bfc77bb74a324a993eb25efc64e120e3`):
  - it imports `get_custom_mac_address`, the Allwinner BSP address manager;
  - when that has no address, `rwnx_send_get_macaddr_req` sends message
    `0x73` (115) and waits for `0x74` (116). The disassembly loads both
    constants at `0xe4c` and `0xe68`.
  - The vendor source agrees: a `u32 get = 1` request and a six-byte
    `mm_get_mac_addr_cfm` reply.
  - The numbering also matches the three task-MM IDs our driver already used
    (36, 105 and 123).
- **On the board** the request returns `90:7a:da:76:65:c1`, one below the
  Bluetooth address.

The BSP address manager has no mainline equivalent. The chip's own efuse is
the board-independent source.

## Changes

Integration `debug/a733-v7.2.9`, `2e42f8c91..435fdaa32`. Generator source and
output are in repository commit `6141f06`.

- `wifi: aic8800: read the factory MAC address from the chip`:
  - add `aic8800_protocol_get_mac()`;
  - the netdev takes a firmware-node address first, then the efuse address,
    and a random one only when both are missing, with a warning.
- `wifi: aic8800: report the disconnect when closing an associated link`:
  - closing the interface removed the firmware VIF without a disconnect
    indication, so cfg80211 kept `current_bss`;
  - `rmmod` then warned in `_cfg80211_unregister_wdev()`;
  - close now reports a locally generated disconnect. Exactly one of close
    and the firmware indication reports it, under `state_lock`.
- `scripts/aic8800-wifi-bringup.sh` no longer assigns a MAC.
- `scripts/10-aic8800-wlan.link` is deleted, and the installer removes it
  from existing installs. With a permanent address, udev's default
  `MACAddressPolicy=persistent` leaves the interface alone. On a board with a
  blank efuse, it gives the random fallback a stable per-machine address.

## Hardware results

The kernel stayed `7.2.9-a733-rtcccu-20261219T164446-00079-g1fdaea48d706`
(Image `e064693a…`). The two modules were rebuilt against it with `M=`
(vermagic unchanged) and copied over the release's in-tree and `extra`
copies:

- `aic8800_core.ko`
  `37202b689dcb69ef61f9723900949ceab4be2ec9d7f22f81f0d7d6334c38c030`;
- `aic8800_sdio.ko`
  `5acc55da4466f998b7ecd2cd6ea2483b8a45f9c812546a6d19f1987bf3eef7aa`.

The previous modules, link file and bring-up script are backed up in
`/root/aic-mac-backup/` on the board.

| Test | Result |
| --- | --- |
| Clean boot, MAC change only | `wlan0` `90:7a:da:76:65:c1`, `addr_assign_type` 0, associated, DHCP `192.168.50.176` |
| Clean boot, both changes | same; no kernel warning |
| `ip link set wlan0 down` while associated | no warning; reassociated after `up` |
| `rmmod aic8800_sdio` while associated | no warning (the old module warned in `_cfg80211_unregister_wdev`) |
| Boot with the new script and no link file | `running`, factory MAC, gateway ping, no warning |

Hot module reloads are not a valid test on this chip. After `rmmod`, even the
old modules time out during the bootloader firmware upload (`-110`); a reboot
recovers.

The board's DHCP address changed from `192.168.50.166` to `192.168.50.176`
with the new MAC.

Evidence:

| File | Content | SHA256 |
| --- | --- | --- |
| `artifacts/logs/uart/a733-uart-wifimac-20261219T170024Z.log` | boot with the MAC change | `d8c86770c0cdacb3c940e6274c5d2984f1bc6058fea461b387bcc4d066ce4ccd` |
| `artifacts/logs/uart/a733-uart-wifimac2-20261219T170225Z.log` | boot with both changes | `b93d196c0ce8c86de6943f37bc8ea863299f0ee232a81fa3a0e2dedc9987a7c5` |
| `artifacts/logs/uart/a733-uart-wifimac2-teardown-20261219T170416Z.log` | link down/up and `rmmod` while associated | `46808fb3b892fbeb6ab47989099b60f6272bdbc28d27f5bb39bef6f249a9c531` |

## Remaining

- The next OTA kernel ships these modules normally. Until then the board
  carries them as manual copies inside the `…-00079` module tree.
- `aic8800-wifi.service` still loads pinned modules by path and reloads the
  regulatory database. Module autoload should replace it.
- Ethernet (`end0`) has no MAC source; systemd keeps its random address
  stable per machine.
