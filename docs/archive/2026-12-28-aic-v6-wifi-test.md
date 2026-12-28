# The chip maker's posted Wi-Fi driver on the board (2026-12-28)

Series: "AIC8800" v6, Patchwork 1246175 (author Zhirun Liu, AICSemi). Built as an external module against
`7.4.0-a733-v74-00198-ge23e4f0ebd30` without warnings and loaded by hand; our driver was blacklisted for that start.
It uses `/lib/firmware/aic/` from Arch's `linux-firmware-other` 20261124-1 (main firmware dated 2025-12-12); ours uses the
vendor image's firmware (2024-07-03). SDIO at 50 MHz, 3.3 V, for both. The bus-start, sleep and D80 firmware code was read before
loading; the rest was not reviewed.

| TCP, 3 x 6 s each way, Mbit/s | ours | theirs | theirs again | ours again |
|---|---|---|---|---|
| to the board | 40 23 37 | 111 37 50 | 97 104 89 | 20 39 13 |
| from the board | 6 16 7 | 74 81 68 | 74 77 84 | 36 10 6 |
| ping, average | 3.3 ms | 59.9 ms | 3.4 ms | 3.2 ms |

The peer is a laptop on the same access point, so both share the air. The 59.9 ms were not seen again in five more runs
(3.4 to 10.9 ms). Part of the difference can come from the newer firmware; ours was not tried with it.

| Check | Theirs |
|---|---|
| Join WPA2, 5 GHz, VHT80 | yes |
| Reconnect, 3 times | 4.4, 0.3, 0.4 s |
| s2idle, twice | disconnects and is connected again about 4 s after waking |
| Unload and load again | yes |
| Kernel messages | no errors |
| Setting power save | not supported (ours: not supported either) |
| Bluetooth | needs their separate driver (1172845), not tried; ours loads the Bluetooth firmware from the Wi-Fi driver |
| Wi-Fi 6, WPA3 | offered by the driver; the access point has neither |
| Access point, monitor mode | not offered (ours has monitor mode) |

Without any Wi-Fi driver the start takes 90 s longer, because `dhcpcd@wlan0` waits for the interface.

Tools: `artifacts/es8389-pull/wifispeed.py`, module `artifacts/builds/aic-v6/`. A reply for the list is drafted in
`patches/wip/aic8800-v6-test/reply.txt`; not sent.
