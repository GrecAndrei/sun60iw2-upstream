# Test guide

Separate static checks from hardware tests.

## Static checks

```bash
python3 scripts/check-repository-layout.py
python3 scripts/validate-factory.py
python3 scripts/refresh-documentation.py
python3 scripts/refresh-documentation.py --check
python3 scripts/test-a733-readiness.py
python3 scripts/check-a733-build.py ../../kernels/a733-v7.2.9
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

When the board has no network path, shut it down and mount the SD root partition
on the host. First run read-only preflight (the mount may be read-only):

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
The pair-only installer does not currently copy kernel module-index input files.
Install matching `modules.order`, `modules.builtin`, and `modules.builtin.modinfo`
from each release's original build into its `/lib/modules/RELEASE/` directory
and rerun `depmod -a RELEASE` if they are absent. Do not fabricate empty builtin
metadata. Verify dependency resolution with `modprobe --show-depends aic8800_sdio`;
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

For the next attempt, retain UART access and verify login, SD root, Wi-Fi,
rollback, and clean shutdown first. The default userspace CPU governor avoids
automatic schedutil scaling, but policy limits and thermal cooling can still
change frequency. Do not stress the CPUs or switch governors until two valid
cpufreq policies, calibrated plausible temperatures, and regulator readings have
been captured. Static checks do not establish safe DVFS transitions or power-off.

### Opt-in native USB2 kernel fixture

The integration kernel contains `sun60i-a733-orangepi-4-pro-usb2-trial.dts`.
The normal board DTS remains unchanged. Enable the four default-off options
`SUN60I_A733_SERDES_USB_BUS_LAB`, `SUN60I_A733_SERDES_REF_LAB`,
`SUN60I_A733_COMBO0_CONTROL_LAB` and
`SUN60I_A733_COMBO0_CONTROL_LAB_WRITE_TRIAL` only in a guarded trial build;
USB core and runtime PM must be built in. Use the trial DTB, not the normal
board DTB, with the exact Image and all matching modules.

The startup transaction requires native xHCI bound, all four named legacy
hosts rebound after their shared-PHY setup, and an active USB2 root hub with
no enumerated children. The guarded coordinator keeps that root awake before
the final legacy bind. The provider does not resume a suspended root or wait
for busy device locks: either case safely skips the transaction. This is not
an unattended-boot or suspend/resume contract.

Under nonblocking xHCI/root-hub device locks, the kernel hands UTMI back to
the real PHY, then asserts/releases USB2 reset twice with 20 ms **released**
between assertions. Enumeration is excluded across the complete transaction.
Only the reset-release field changes during the pulses; readback errors latch
failure, restore that field and verify its restoration. There is no userspace
MMIO reset helper in the integration. A physically attached but not enumerated
device is the intended startup target; already-enumerated children are refused.

Run the actual-C ownership harness from the integration tree with the maintained
shim directory as its argument:

```bash
python3 tools/testing/a733-utmi-handoff-test.py \
  ../../projects/sun60iw2-upstream/scripts/tests/a733-serdes
python3 tools/testing/a733-combo0-control-lab-test.py
python3 tools/testing/a733-combo0-probe-lab-test.py
```

Retain UART and the normal/rollback boot set throughout. Quiesce the four
legacy hosts before removing the native wrapper, verify restored fields and
zero functional clock votes, restore the hosts, then reboot through rollback
and normal health verification. SuperSpeed/PMA initialization, DP/PCIe
coexistence, suspend, hot replacement and repeated-boot reliability remain
outside this fixture's validated scope. Exact results are in the
[reset-isolation record](../archive/2026-11-12-usb-reset-isolation.md).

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
