# Cleanup branch board tests — 2026-12-27

All 29 commits of kernel branch `cleanup/a733-v7.4`, based on
`4f477a2808c4` of `feature/a733-v7.4` and ending at `a16fd98207c9`, were built,
staged and booted one by one on the Orange Pi 4 Pro through the guarded OTA
trial script.  The board root UUID was checked as
`6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf` for every trial; every trial was
promoted only after the Wi-Fi/DHCP/route health check.

## Scope and artifacts

The cleanup worktree is `artifacts/worktrees/a733-cleanup`; the per-commit
review table is `artifacts/cleanup-trials/REVIEW.md`, the machine-readable
boot records are `artifacts/cleanup-trials/results.jsonl` and the targeted
test records are `artifacts/cleanup-trials/targeted.jsonl`.  UART logs are in
`artifacts/logs/uart/` (names and SHA-256 values are in the JSONL records)
and kernel logs in `artifacts/cleanup-trials/logs/`.  Each release has the
full matching module tree pre-staged under `/lib/modules/<release>`; the
feature branch `feature/a733-v7.4` was not modified.

The final tree was left on the board after the last cold-start test.

## Commits and basic boot results

| # | Commit | Subject | Release | Image | Boot ID |
| --- | --- | --- | --- | --- | --- |
| 01 | `8c9b1d9bfa7a` | pmdomain: sunxi: simplify the A733 domain hierarchy | `7.4.0-a733-v74-00139-g8c9b1d9bfa7a` | `b10cd349a0bb…` | `7f9d004c…` |
| 02 | `d4c53ccd4e1a` | thermal: sun8i: simplify the A733 support | `7.4.0-a733-v74-00140-gd4c53ccd4e1a` | `0687ca75744f…` | `170cb5fe…` |
| 03 | `b3c48b8d3205` | drm/imagination: clean up the A733 power sequence | `7.4.0-a733-v74-00141-gb3c48b8d3205` | `665695f3867b…` | `51e58dbe…` |
| 04 | `7d6d55f2aadf` | watchdog: sunxi: leave the A733 to its A523 fallback | `7.4.0-a733-v74-00142-g7d6d55f2aadf` | `588d9e3a13b2…` | `2ad8af74…` |
| 05 | `fe9660728a6e` | firmware: psci: drop the Orange Pi 4 Pro check | `7.4.0-a733-v74-00143-gfe9660728a6e` | `1c6e2744426a…` | `49b0e554…` |
| 06 | `5232bd0dde1c` | clocksource: sun4i: drop the check for a missing event handler | `7.4.0-a733-v74-00144-g5232bd0dde1c` | `4679c26426f8…` | `e8f96108…` |
| 07 | `1af7d661583d` | mfd: axp20x: treat the AXP8191 like the other PMICs | `7.4.0-a733-v74-00145-g1af7d661583d` | `c1a5de32bd33…` | `1ff50233…` |
| 08 | `0e8a0cb5253b` | crypto: sun60i-ce: fold duplicated code | `7.4.0-a733-v74-00146-g0e8a0cb5253b` | `4133ddf0c957…` | `c32d136b…` |
| 09 | `51ec70dcad82` | crypto: sun60i-ce: unregister the TRNG before stopping the engine | `7.4.0-a733-v74-00147-g51ec70dcad82` | `293ed2d4b71c…` | `5801a808…` |
| 10 | `92d90db760f4` | phy, mailbox, remoteproc: rewrite the A733 comments | `7.4.0-a733-v74-00148-g92d90db760f4` | `ba38f644741e…` | `0753ee74…` |
| 11 | `a584d0ba80ed` | arm64: dts: allwinner: orangepi-4-pro: rewrite the comments | `7.4.0-a733-v74-00149-ga584d0ba80ed` | `600dbde19001…` | `959f1f7b…` |
| 12 | `917ab1b2b203` | Bluetooth: hci_aic8800: fix a double free and the shutdown order | `7.4.0-a733-v74-00150-g917ab1b2b203` | `4aed1b1dd34a…` | `7d712644…` |
| 13 | `6e08e242c497` | arm64: dts: allwinner: orangepi-4-pro: describe the Wi-Fi supply | `7.4.0-a733-v74-00151-g6e08e242c497` | `24db2f815c8c…` | `b470f060…` |
| 14 | `8e8622949632` | mmc: sunxi: clean up the A733 support | `7.4.0-a733-v74-00152-g8e8622949632` | `f7bcb89cfeaa…` | `1f2bac44…` |
| 15 | `4471b4731d6d` | wifi: aic8800: use the kernel coding style | `7.4.0-a733-v74-00153-g4471b4731d6d` | `ff2c6591cef3…` | `ab900e0f…` |
| 16 | `ebb793f8c276` | wifi: aic8800: remove unused code and simplify the SDIO probe | `7.4.0-a733-v74-00154-gebb793f8c276` | `a8dce842f050…` | `b857e9b3…` |
| 17 | `59f2329c2b9e` | phy: allwinner: a733: fold the split files | `7.4.0-a733-v74-00155-g59f2329c2b9e` | `495763c7b6d1…` | `91a6bbe9…` |
| 18 | `67b0886b4c3a` | arm64: dts: allwinner: a733: drop the PowerVR lab device tree | `7.4.0-a733-v74-00156-g67b0886b4c3a` | `8d915e6ec7d0…` | `c3bf982d…` |
| 19 | `8a72152a6257` | remoteproc: sun60i-e902: describe the memory in a table | `7.4.0-a733-v74-00157-g8a72152a6257` | `15e8548f38c9…` | `ce56a324…` |
| 20 | `d37cf5d29c95` | clk, cpufreq: sunxi: shorten the A733 additions | `7.4.0-a733-v74-00158-gd37cf5d29c95` | `b89a037ed3c3…` | `07d429d7…` |
| 21 | `976664a15b3f` | clk: sunxi-ng: a733: wrap the long lines of the CPU PLL driver | `7.4.0-a733-v74-00159-g976664a15b3f` | `f714b5f4775d…` | `d15f46e8…` |
| 22 | `de8f5c56d10b` | net: phy: motorcomm: only accept GMII before a MAC attaches | `7.4.0-a733-v74-00160-gde8f5c56d10b` | `003967ebd984…` | `d1ee4c76…` |
| 23 | `074523a897f6` | arm64: configs: sun60iw2: drop the headings and the minimal config | `7.4.0-a733-v74-00161-g074523a897f6` | `1545fb9cdfec…` | `b8da8c44…` |
| 24 | `6fa2c51ac5f9` | clk: sunxi-ng: a733: simplify the CPU PLL driver | `7.4.0-a733-v74-00162-g6fa2c51ac5f9` | `31bcaf969bbd…` | `303f0a32…` |
| 25 | `36e8b223c6d9` | a733: explain the hardware details in comments | `7.4.0-a733-v74-00163-g36e8b223c6d9` | `3b83dc19e4a3…` | `50f4c310…` |
| 26 | `db21b5ddd0b1` | wifi: aic8800: report a local disconnect at once | `7.4.0-a733-v74-00164-gdb21b5ddd0b1` | `2c5201086728…` | `dd3ef113…` |
| 27 | `277ee139e217` | wifi: aic8800: retry boot writes after a lost confirmation | `7.4.0-a733-v74-00165-g277ee139e217` | `bfff513a7dfe…` | `51360d62…` |
| 28 | `846279f64152` | bluetooth: hci_aic8800: retry reset while firmware loads | `7.4.0-a733-v74-00166-g846279f64152` | `d0bc0a629005…` | `6c5a5b14…` |
| 29 | `a16fd98207c9` | arm64: dts: allwinner: a733: correct the HYM8563 comment | `7.4.0-a733-v74-00167-ga16fd98207c9` | `7375f00c3145…` | `f0a8a754…` |

For every commit the basic checks passed: `uname -r` matched the release,
root UUID was the SD root, OTA pending marker was clear, `/boot/Image` and
`/boot/dtb/allwinner/sun60i-a733-orangepi-4-pro.dtb` matched the built
hashes, `/sys/class/net/wlan0` reached `COMPLETED` on `ASUS_5G`, hci0 reported
`AIC8820`, no systemd unit failed and `dmesg -l err` was empty.

The DTB hash was `915843ae901dc22e7d57d667e5dc800a696d3fea4f3450d88daa65f44be2bccd`
from commit 13 onward (the Wi-Fi supply change); commits 10–11 and 18, 24–25,
28–29 kept the DTB byte-identical where expected.  The final release is
`7.4.0-a733-v74-00167-ga16fd98207c9` with Image
`7375f00c314562416a3375393a2d0bf06f2fac9e193b0852da6fe9394ac10276`.

## Targeted hardware checks

- **01–06** — PM domains and supplies matched the 00141 baseline; thermal
  zones were sane with a 4-core load; GPU probe/unbind/rebind and s2idle
  worked; the watchdog fallback expired after 16 s and reset the board (new
  boot ID, systemd watchdog restored); `mem_sleep` was `[s2idle]`; the
  clocksource was `arch_sys_counter` with a 3.0001 s measured interval.
- **07 (AXP8191)** — all 14 previously configured rails had identical
  voltage/limits/use counts; the 29 newly registered rails stayed at
  bootloader voltages (only `rtcldo` used); AXP8191 registers 0x00–0x55 were
  86/86 identical before/after; GPU/Wi-Fi/BT/thermal/CPU/USB were healthy
  after regulator late-init.  `systemctl poweroff` logged `reboot: Power down`
  and the board became unreachable; the owner re-powered it and the cold boot
  passed on the same release/Image.
- **08–09 (crypto)** — the full hardware-versus-software `cetest` cross-check
  reported 7419 cases, 0 failures after fixing the test's XTS-only IV check
  (`tools/a733-ce-test/cetest.c`, source commit `fe4e6db`; the initial 231
  failures were false positives because the software reference `xts-aes-ce`
  advances the request IV while the generic template and `sun60i-ce` leave it
  unchanged; all ciphertext and round-trip checks passed).  `/dev/hwrng`
  worked before and after `rmmod`/`modprobe`; reading it after unload returns
  `No such device` safely; no warnings.
- **10–11, 25, 29** — comment-only commits; the source comparisons matched
  after stripping comments/whitespace, and the built DTBs were unchanged.
- **12, 27–28 (Bluetooth)** — adapter power off/on, `rmmod`/`modprobe`
  `hci_aic8800` (hci0 recreated), and LE scanning all worked; no oops, double
  free or warnings.  With the laptop's Intel Bluetooth adapter (BlueZ 5.88,
  `70:32:17:75:9F:F8`) the host paired with the board `90:7A:DA:76:65:C2`
  (`Pairing successful`, host `Paired: yes`, `Bonded: yes`).  After the board
  adapter was powered off and on, a host ACL connection completed
  (`Connect Complete`, status Success).  The board image has no BlueZ daemon
  or SDP server, so the host's SDP search gets L2CAP PSM 1 `Connection
  refused - PSM not supported` and disconnects; this is expected and not a
  pairing or controller fault.  Unloading `hci_aic8800` while the host ACL
  connection was active, then `modprobe`, recreated hci0 with no oops,
  warning or double free.  Evidence is in
  `artifacts/cleanup-trials/logs/29-bt-host-pair.log`,
  `29-btmon-reconnect.txt` and `29-bt-board-active-unload.log`.  The retry
  commits were clean on a normal boot; their
  fault-injection evidence is the feature-branch module test in
  [the AIC8800 retry record](2026-12-27-aic8800-boot-retry.md), not a module
  rebuilt from the cleanup tree.
- **13–14 (MMC)** — `wifi-vmmc` fixed regulator appeared (use 2, 3300 mV),
  mmc1 reported 4-bit high-speed at 3.3 V and both SDIO functions probed;
  the 32 MiB SD-root file SHA-256 matched after `drop_caches`; the `rescan`
  sysfs attribute was absent; s2idle resumed with Wi-Fi connected.
- **15–16 (AIC8800)** — firmware reached `firmware started`, Wi-Fi joined and
  scanned (6–8 BSS), throughput was about 5–9 MB/s up and 12 MB/s down;
  debugfs `control` was removed and only trimmed `stats` remained; driver
  unload/reload returned Wi-Fi/SSH with ping and same boot ID; s2idle passed.
- **17 (PHY)** — both USB PHY drivers bound, xHCI USB2/USB3 root hubs and the
  EHCI hub were present; no USB errors (no USB3 device was attached).
- **18 (PVR DT)** — default DTB byte-identical to commit 17; GPU support
  remained available from commit 03.
- **19 (E902)** — remoteproc0 booted `a733-e902.elf`, created `/dev/ttyRPMSG0`
  and the rpmsg-tty channel, then stopped cleanly.
- **20–21, 24 (CPU PLL)** — both CPU policies kept the baseline OPP lists;
  all 21 frequency points set `cur == set` and the active cluster PLL equal
  to set×1000; active PLL/cur matched the 00141 baseline.
- **22 (YT8531)** — YT8531 bound on MDIO (phy_id `0x4f51e91b`) with RGMII;
  `s2idle` resume passed with no PHY/EOPNOTSUPP errors.  The Ethernet port
  was down because no cable was connected.
- **23 (defconfig)** — all 268 non-comment options were unchanged and
  `sun60iw2_minimal_defconfig` was deleted; boot clean.
- **26 (Wi-Fi disconnect)** — connected station → monitor channel 6 →
  station → rejoined (`COMPLETED`), ping ok, same boot ID, no cfg80211
  warning.
- **29 / final cold start** — final commit powered off through the generic
  AXP path (`reboot: Power down`, unreachable), the owner re-powered it, and
  the cold boot passed on the same release/Image with the SD root, cleared
  pending marker, Wi-Fi `COMPLETED` and no failed units.

## Limits and findings

- GPU tests were headless (no compositor or display); GL/Vulkan draw was not
  exercised.
- Bluetooth pairing was tested with the laptop adapter; the board has no
  BlueZ daemon/SDP server, so host profile/SDP discovery is unavailable.
- No Ethernet cable and no USB3 device were attached; only probe, PHY
  binding, and suspend/resume were tested.
- The cleanup commit messages 01–26 still carry `Claude-Session:` trailers;
  strip those before any upstream submission.  Rewriting commit messages
  changes release strings/boot artifacts, so re-verify hashes if the branch is
  rewritten.
- Source-repo validation after the documentation and `cetest` test fix:
  `check-repository-layout.py` PASS; `validate-factory.py` 17/17 PASS;
  `refresh-documentation.py --check` current.
