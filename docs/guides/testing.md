# Test guide

Separate static checks from hardware tests.

## Static checks

```bash
python3 scripts/check-repository-layout.py
python3 scripts/validate-factory.py
python3 scripts/refresh-documentation.py
python3 scripts/refresh-documentation.py --check
python3 scripts/test-a733-readiness.py
python3 scripts/check-a733-build.py ../../kernels/a733-v7.4
```

For AIC8800, use the export and check scripts only with a Linux tree you allow
the scripts to modify. Their output is local validation evidence, not a
hardware test result.

## Hardware evidence

Dated captures and their limitations are recorded in the
[2026-10-07 boot/reboot/UART checkpoint](../archive/2026-10-07-readiness-checkpoint.md).
Do not treat that record as validation of a later rebuild.

### Debug UART capture

Use `tools/a733-uart.py` from this project directory. It defaults to the
connected adapter's persistent `/dev/serial/by-id/` path and 115200 8N1:

```bash
python3 tools/a733-uart.py listen
python3 tools/a733-uart.py console --reconnect
```

`listen` opens the UART read-only and never transmits. `console` is interactive
and `--reconnect` keeps waiting if the adapter disappears; press Ctrl-] to
exit. Both save timestamped event logs and the exact RX byte stream under
`../../artifacts/logs/uart/`. Console logs include TX byte counts but omit
transmitted contents so typed credentials are not persisted. Install the
local, adapter-specific access rule from the project root with
`sudo tools/setup-a733-uart-access.sh`; it grants the invoking user access and
prevents ModemManager from probing this debug port.

For a background process manager with piped stdin, provide the terminal that
`console` requires, without echoing injected input or sending startup bytes:

```bash
script --quiet --flush --return --echo never \
  --command 'python3 -u tools/a733-uart.py console --reconnect' /dev/null
```

Keep that process open; its stdin accepts console bytes. UART capture alone
is **not** an authenticated shell. Wait for a shell prompt and verify `id` and
`tty` before treating it as command access.

### Development-only UART root autologin

`configs/a733-serial-getty-autologin.conf` is the opt-in drop-in used on the
lab board. Install it **on the board** as
`/etc/systemd/system/serial-getty@ttyS0.service.d/60-a733-development-autologin.conf`,
then run `systemctl daemon-reload` and restart `serial-getty@ttyS0.service`.
It persists across boots and bypasses login only on `ttyS0`; it neither clears
the root password nor disables SSH authentication. Physical UART access grants
root: do not use this configuration on an untrusted or production device.
Remove the drop-in, reload systemd, and restart the getty to restore login.

### Offline guarded update

When the board has no network path, shut it down and mount the SD card's
partition (the card behind `/boot`, UUID `6d825ed9-...`) on the host. The system
itself lives on the NVMe drive since 2026-12-28; the card keeps `/boot` and the
fallback system ([record](../archive/2026-12-28-root-on-nvme.md)). First run
read-only preflight (the mount may be read-only):

```bash
sudo scripts/deploy-a733-ota-offline.sh \
  --root /mnt/sun60i-a733-rootfs --device /dev/sdX --check-only
```

Only after preflight succeeds, mount it read-write and stage the update with:

```bash
sudo scripts/deploy-a733-ota-offline.sh \
  --root /mnt/sun60i-a733-rootfs --device /dev/sdX
```

Replace `/dev/sdX` with the whole SD device. The script checks the known root
UUID, partition 1 start sector, mount source, current trial marker, and module
vermagic, firmware, regulatory database, and the built Image's embedded config.
It saves the current boot set and matching rollback modules, stages
the new Image/DTB/modules, then arms the one-boot OTA guard. Unmount the card
cleanly before returning it to the board. Supply `--rollback-modules DIR` when
no unambiguous matching pair can be found. A release match is necessary, not a
proof that an arbitrary module was built from the same source: prefer the saved
build bundle and its hashes. Validation now derives the full expected vermagic
from the retained arm64 Image's embedded config, so two modules agreeing with
each other but lacking `mod_unload` are rejected. A retained Image without readable
embedded config, with RANDSTRUCT, or with MODVERSIONS needs separate original-build
validation rather than guessed compatibility.

When rebuilding a rollback pair, use the original kernel source revision and the
retained Image's extracted config. Keep every code/ABI option identical; disabling
automatic Git suffixing solely to reproduce the exact retained release is a
metadata change, not permission to relabel modules from an unrelated build.
Both OTA installers copy the matching `modules.order`, `modules.builtin`, and
`modules.builtin.modinfo` for the new release, and snapshot the rollback
release's copies from `/lib/modules/ROLLBACK_RELEASE` (or `--rollback-metadata DIR`);
empty stubs are rejected. `scripts/install-a733-modules.py` does the same for a
full module-root package. If you install modules by hand, install those three
files from the release's original build too and rerun `depmod -a RELEASE`. Do not
fabricate empty builtin metadata. Verify dependency resolution with
`modprobe --show-depends aic8800_fdrv` (or `aic8800_sdio` on the 7.1.3 fallback);
this prints the load plan without loading or unloading the running driver.
Do not replace the captured rollback Image/DTB with a newly rebuilt old source
unless that replacement has independently passed hardware testing.

Trial and rollback release strings must differ. Dirty builds at the same Git
revision otherwise share a release string, so build each trial with a recorded,
unique `LOCALVERSION` as described in [building.md](building.md).

Promotion checks the trial checksums and installed module hashes, then syncs the
normal Image/DTB pair **before** clearing the raw guard. A rollback boot restores
the retained pair before clearing the guard, including after an interrupted
promotion. The guard selects rollback on the **next reset**; it is not a watchdog.
Without a separately armed and validated watchdog, a hung kernel still requires
a supervised manual reset.

For the next attempt, retain UART access and verify login, the system root (NVMe,
with the SD card behind `/boot`), Wi-Fi, rollback, and clean shutdown first. The
defconfig selects the `schedutil` governor; the board's [2026-12-22
record](../archive/2026-12-22-linux-7.4-default.md) covers frequency hopping and
stress under the 80 °C trip, and the [2026-12-27 PLL record](../archive/2026-12-27-cpu-pll-26mhz.md)
the 26 MHz DCXO fix. Static checks do not establish safe DVFS transitions or
power-off.

### DWC3 USB 3.1 controller

The SerDes driver (`phy-sun60i-a733-serdes.c`) owns the subsystem control
register: it provides the DWC3 bus gates as clocks, the DWC3 USB2 PHY reset,
combo PHY 0 as the SuperSpeed PHY, and combo PHY 1 as the PCIe lane. The USB2
PHY is programmed while held in reset and released at the end of its
`phy_init`, which DWC3 calls before its core soft reset. No delayed UTMI
handoff, CCU UTMI/PIPE override or DWC3 core change is involved. The SerDes
reference clocks come from the RTC CCU: `ref` is `CLK_HOSC_SERDES0` and
`combo1-ref` is `CLK_HOSC_SERDES1`; the old `SUN60I_A733_SERDES_REF_LAB` gate is
gone. PCIe/NVMe over combo PHY 1 works on the board (see the
[PCIe record](../archive/2026-12-23-pcie-nvme-driver.md) and the
[NVMe root record](../archive/2026-12-28-root-on-nvme.md)).

For a hardware trial, check with UART capture:

- `sun60i-a733-serdes` and `sun60i-a733-dwc3-usb2-phy` probe; DWC3 reports
  no `DCTL.CSFTRST` timeout and both xHCI root hubs register;
- a SuperSpeed device in the blue socket enumerates at 5000M under
  `6a00000.usb`;
- a USB2 device in the white socket directly below the blue one (same stacked
  connector) enumerates at 480M under `6a00000.usb`, cold-plugged at boot and
  hot-plugged. A USB2-only device in the blue socket instead lands on host0
  (`4101000.usb`), because that socket's USB2 pins are wired to host0;
- the other white sockets (hub behind host1, `4200000.usb`) still work;
- reboot, then s2idle entry and resume with and without a SuperSpeed device.

The trial record for this design is
[2026-12-19 USB3 SerDes rewrite](../archive/2026-12-19-usb3-serdes-rewrite.md).

### s2idle with RTC wake

The board RTC (HYM8563, `rtc0`) has minute alarm resolution, and the RTC core
rounds such alarms **down**. `rtcwake -s 8` therefore usually programs a
minute that has already passed, and the board sleeps until another wake
source fires. Use a minute-aligned alarm at least one full minute ahead:

```bash
t=$(( ($(date +%s) / 60 + 2) * 60 ))
rtcwake -m freeze -t "$t"
```

Before suspending, enable the console as a fallback wake source with
`echo enabled > /sys/class/tty/ttyS0/power/wakeup`. Keep a UART capture
running: a character sent on the console then wakes the board without a power
cycle. For per-device suspend tracing, enable dynamic debug with
`echo 'file drivers/base/power/main.c +p' > /proc/dynamic_debug/control`.
Check `/sys/power/suspend_stats/{success,fail}` afterwards.

### Development watchdog tests

With the exact watchdog-enabled Image/DTB and matching modules validated, use
`tools/a733-watchdog-expiry.py --expire --timeout 16` **on the board** for a
controlled timer expiry. This is an explicit reset test: sync first, preserve
a coherent backup, and capture UART throughout. The helper refuses the wrong
root UUID, pending OTA trials, systemd ownership, active state, and nowayout.
It leaves the fd open and withholds heartbeats; if the timer does not reset the
board, it attempts disarm and reports failure. SSH disconnection alone is not
proof: verify a fresh UART boot, changed boot ID, root UUID, and recovered health.

For normal operation, the opt-in `configs/a733-systemd-watchdog.conf` belongs
at `/etc/systemd/system.conf.d/60-a733-watchdog.conf`. Back up any existing file,
verify the installed hash, and run `systemctl daemon-reexec`. Check manager
properties and `/sys/class/watchdog/watchdog0/{state,timeout}`; observe an
unchanged boot ID over several intervals, then verify persistence across reboot.
The requested 15-second runtime timeout rounds to 16 seconds on this hardware.
It does not cover firmware or early kernel boot before PID 1 arms the device.
Do not infer hard-lock or watchdog/OTA-fallback validation from a fed runtime
soak or a standalone expiry test. Dated results and limitations are in the
[recovery follow-up](../archive/2026-10-07-recovery-followup.md).

Every hardware result must identify:

1. Source revision and generated-output state.
2. Exact Image and DTB used (checksum or immutable copy preferred).
3. Board variant and power/boot media.
4. Complete serial or console log.
5. Commands, observed result, and failure details.

Do not update permanent documentation from a recollection of a boot. Store the
test record first, then refresh the generated status report.
