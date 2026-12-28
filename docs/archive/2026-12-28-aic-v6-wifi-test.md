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
| Bluetooth | needs their separate driver (1172845), see below; ours loads the Bluetooth firmware from the Wi-Fi driver |
| Wi-Fi 6, WPA3 | offered by the driver; the access point has neither |
| Access point, monitor mode | not offered (ours has monitor mode; added below) |

## Their Bluetooth driver

`btaic` v5 with one added line, a compatible for this board's device tree node. It loads its firmware ("AIC8800D80 revision 7
Bluetooth firmware ready"), but the HCI reset over the UART times out (-110) every time: as posted, after a rebind, after a
reload, without low power, and on a freshly reset chip. Our `hci_aic8800` gets no answer either after `btaic` loaded the chip, so
the problem is on the loading side. The cause was not found. `btaic` and the Wi-Fi driver both match SDIO `c8a1:0082` function 1;
with `btaic` bound, no `wlan0` appears.

## Our additions

On `feature/a733-v7.4`: the series, then "wifi: aic: load the Bluetooth firmware too", "wifi: aic: add monitor mode and frame
injection" and "wifi: aic: restore the monitor channel after system sleep".

| Check | Result |
|---|---|
| Wi-Fi and Bluetooth together after a normal start | yes; the first HCI reset times out, the second works |
| Bluetooth LE scan while Wi-Fi is in monitor mode | about 8 devices |
| Monitor on channels 1, 6, 11, 36 and 100 (80 MHz) | management, control and data frames, no unreadable headers |
| Injected probe requests | answered by access points on channels 1 and 11 |
| Injection flood, 5000 frames | all sent, 0 dropped |
| Malformed injected frames | refused |
| 15 fast switches between monitor and station | no errors |
| s2idle while connected | default route back after 11 s |
| s2idle in monitor mode | first version: nothing received until a channel was set again; fixed, 431 frames in 4 s before and 93 after on channel 1 |

## Installed

Kernel `7.4.0-a733-v74-00205-g1eb5cf3c6f9f`, installed with `deploy-a733-ota.sh` (its first run from the SSD system) and promoted
after its health check. Image SHA-256 `f1420ba9cd215c1e08664da7da5319c62beec36aebd2af3a81f9db1719d80b13`. The step before, `00204`
(without the sleep fix), is the retained rollback; `00198` with our old driver keeps its modules. Wi-Fi, Bluetooth, monitor mode
and injection were checked again on it. Serial log: `artifacts/logs/uart/a733-uart-20261228T172153Z-aicv6-final.log`.

Speed on `00204`/`00205`: mostly 60 to 95 Mbit/s each way.

## Open: short hangs

5 of about 130 transfers of 2 to 3 s moved almost nothing (0 to 3 Mbit/s). In the one that was recorded nothing was lost for good,
but the round trip took 250 to 960 ms for 3 s, on both ends. Neither side was scanning during later runs, which had no hang. The peer
laptop is on the same access point by Wi-Fi with power save on, so the driver, the laptop and the access point are all possible.
A transfer against a wired peer would tell. Traces: `artifacts/logs/aic-v6-20261228/`.

Without any Wi-Fi driver the start takes 90 s longer, because `dhcpcd@wlan0` waits for the interface.

Tools: `artifacts/es8389-pull/wifispeed.py`, module `artifacts/builds/aic-v6/`. A reply for the list is drafted in
`patches/wip/aic8800-v6-test/reply.txt`; not sent.
