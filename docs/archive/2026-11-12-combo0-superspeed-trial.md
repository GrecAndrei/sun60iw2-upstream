# A733 combo0 native SuperSpeed trial — 2026-11-12

## Scope and safety boundary

Linux 7.2.9 integration, not a release migration. The original
`sun60i-a733-orangepi-4-pro-usb3-trial.dts` targets fixed-host Gen1 only.
The tested configuration later became the normal integration-kernel DT;
the board's installed known-good boot payload was not replaced. DP/PCIe
coexistence, Type-C switching and system suspend are unsupported. A compiled
PHY or SuperSpeed root hub does not prove a peripheral link.

The designated root UUID is `6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf`.
Normal and rollback boot payloads, full matching module vermagic, PID1's
15-second watchdog vote/hardware 16-second timeout, and retained Linux 7.1.3
fallback were checked. The OTA guard is next-reset recovery, not a watchdog.
The persistent `a733-uart` console remained running without competing readers.

## Connector wiring

The upper blue Type-A socket connects combo0 SuperSpeed; its USB2 half uses
legacy host0 EHCI/OHCI. The lower plain socket in that stack connects the
DWC3 dedicated USB2 PHY. The other USB2 sockets use the FE1.1s hub on host1.
The board's six-pin Type-C connector is power-only. Combo1 goes to M.2 PCIe.
A USB3-capable peripheral must be plugged into the upper blue socket to prove
an actual 5000-Mbit/s link and storage I/O.

Primary schematic SHA256:
`94870b7c131a551821ed15c3450a221dcab8999099a140b18941048af67cda08`.
The identity lane remap and zero inversion match the shipped DT.

## Binary-derived profile, not copied BSP code

Primary shipped Image SHA256:
`fa1f28e4e6b53dc5976e626d3d104f5ac94255bd2df3e5e676ebba50eab81f9a`.
Primary shipped DTB SHA256:
`d49dfb0b83234aa31f153348a7f6c92098642c780d5939a531f590a30cf97b77`.

`combo0_usb_param_config` at `0xffffffc008ab74f0` takes the
`combo0_configure_usb_dp` branch at `0xffffffc008ab5620`: the shipped DT lacks
`udp-disable`. Do not substitute the separate 170-write USB-only branch.
USB initialization sets owner bit 4 and configuration byte at combo+112 to 1;
DP SSC byte combo+106 remains zero. NONE and NORMAL orientations produce the
same 234-write trace: 231 PMA halfword writes and three wrapper stores.
Lane/type-C remaps are identity; inversion is zero. PMA offsets are bytes,
with 16-bit accesses, not register indices.

RAM-only extraction:
`artifacts/tmp/a733-usb3-profile-extract-20261112.py`.
Facts JSON: `artifacts/logs/a733-usb3-profile-exact-20261112.json`, SHA256
`0a3b5ae581f16c92bad48d7ab292c1c6ec5d01e168550b5bda64d8761a46634c`.
The canonical trace SHA256 is
`e31ddc6ca347e0e68c9c4580041229fbbf82f81bc1dae118fd612c909bdaaafc`,
matching the earlier RAM trace. This is not captured vendor runtime.

The new PHY owns only reset `0x06c01000`, power `0x06c01008`, request
`0x06c0100c`, status `0x06c01900`, DP lane-conversion `0x06c06004`, and PMA
`0x06c80000..0x06c9ffff`. Existing clock providers retain CTRL1 and PIPE-map
ownership. The DP lane-conversion mask is `0xff1`, not combo1 controls; the
exclusive fixture replicates and restores it, with DP consumers disabled.

The SerDes access clock is requested at 100 MHz and reports 92,307,692 Hz.
The upstream oscillator vote reports 24 MHz. The actual PMA reference routing
is unresolved; neither rate may be relabelled as a proven PMA input frequency.

## Lifecycle and source checkpoints

- `c9a82c1bc`: default-off native PHY, explicit native PIPE selection,
  separate trial DT, host reset integration, bindings and actual-C tests.
- `5c7678210`: isolated full-profile readback diagnostics; reset release is
  still forbidden after any parameter mismatch.
- `2f1d5c327`: hardware-backed RX timer holes and mixed-status word ownership.

Initialization rejects active inherited reset/request/ready state, holds the
existing control/ref clock owners, snapshots modified state and uses bounded
readiness checks. Cleanup asserts reset before restoring PMA state and restores
only owned wrapper fields. Uncertain cleanup poisons the instance and retains
access clocks for reset recovery rather than pretending a retry is safe.

## Trial 1: fail-closed PMA readback

Bundle: `artifacts/builds/a733-usb3-20261112`.
Release: `7.2.9-a733-usb3-20261112-00012-g80b54d80424e-dirty`.
Image SHA256: `885ecc815fdad6b34530214707f590923af7f683fbd984d98b8f386a7c114142`.
Trial DTB SHA256: `cf275a54001c7a28a974fa008c14205e9fc3469fcdfc8b0b79e44b755d40997b`.
Build metadata SHA256: `87217450190bf2d3e4f798d4e62c4bb14a9f1ec1d44e0e713cf10bf0fb641716`.
Boot ID: `90638849-3a3a-4490-b213-f708ec503d58`.

The first mismatch was RX0 timer offset `0x10088`. Initialization returned
`-EIO`, verified saved PHY state restoration, and did not bind DWC3/xHCI.
After wrapper removal, all five monitored functional clock votes were zero
and all four legacy USB hosts plus the 480-Mbit/s hub were restored.
The guarded rollback boot was `7c805354-1660-4923-aff7-e32fa7052f23`;
13 known-good modules and boot/fallback hashes were verified before normal reboot.

Evidence: `artifacts/logs/a733-usb3-{probe,recover,rollback-verified}-20261112.log`.

## Trial 2: complete readback map without reset release

Bundle: `artifacts/builds/a733-usb3-r2-20261112`.
Release: `7.2.9-a733-usb3-r2-20261112-00013-gc9a82c1bcea3-dirty`.
Image SHA256: `85e2468e53fcb74908e745adbce1ecfd9d4b7526ee0be11f0fa2ea3499098ebe`.
The DTB is identical to trial 1.
Build metadata SHA256: `82b72c7b2e7dc762618ea18bbef50bc82886e80406b75e457dd84a23276cacb1`.
Boot ID: `5de51bfd-4812-4c84-beab-2f01bf2aaeb9`.

All 231 parameters were attempted under reset; any mismatch still returned
`-EIO` before reset release. Exactly eight timer locations read zero after
nonzero writes: `10088/1008a/10098/1009a` and `10c88/10c8a/10c98/10c9a`.
The corresponding RX1/RX2 timer writes read back correctly. The maintained
profile omits those eight ineffective RX0/RX3 writes, retaining the order of
all 223 remaining binary-derived settings.

The CDB/XCVRC power-override words at byte offsets `0x82/0x8e` read
`0x8700/0x8600` after `0x8200` writes. Their live input bits 10/8 are excluded
from control ownership/readback; programming and restoration preserve them.
All remaining table writes matched. Cleanup again restored the saved PHY
state, released clock votes and restored the four legacy hosts.
Rollback boot ID: `b361259d-d074-44a8-9e89-fd68dd9463d8`; 13 modules,
boot/fallback hashes and watchdog were verified before normal reboot.

Evidence: `artifacts/logs/a733-usb3-r2-{probe,recover,rollback-verified}-20261112.log`.
Adaptation proof: `artifacts/logs/a733-usb3-profile-adaptation-20261112.json`.
The maintained table SHA256 is
`76b44ebb66236c15d5ea9e663497662164d0450ed7e1e8d46777100266dee59d`.

## Host verification

- Actual PHY C under ASan/UBSan: 232 cases, including every partial PMA write,
  readiness timeout, inherited-state guards, volatile input preservation,
  failed restoration and poisoned retries.
- Actual bus-provider C under ASan/UBSan: native and synthetic PIPE selection,
  ownership restoration, locked USB2 reset pulses, host binding order and faults.
- Image/modules/DTBs compiled; 19 matching modules in each sealed bundle.
- Three changed binding schemas and compiled trial DT validated with dt-schema.
- Repository layout and factory validation passed (55/55); AIC8800 skeleton
  module/Bluetooth compile check passed.

No storage peripheral was present in trials 1–2. No SuperSpeed link, storage
throughput, Gen2 behavior, coexistence, suspend or successful PHY readiness
is established by those trials.

## Maintained export checkpoint

Source-project export commit `3db8f2d` reconstructs kernel tip
`2f1d5c327df052e04c13f9dccad243732dc8c32a` from signed release base
`5fce161649b4d779d1b76d9fcd52dc77779774b8` (`v7.2.9`).
All 19 patches replayed cleanly with exact final tree
`2924c215fe55f4acdc34a31b049fa818d8f21f48`. The replay itself was not built
or hardware-tested; the separately sealed trial builds are the artifact-specific
evidence. This remains a WIP export, not an upstream-ready active series.

## Trial 3: staged, functional probe deferred at overnight closeout

The owner requested stopping for the night and shutting down the SBC before
the third functional probe. No additional PHY bring-up was attempted.

Bundle: `artifacts/builds/a733-usb3-r3-20261112`.
Release: `7.2.9-a733-usb3-r3-20261112-00014-g5c7678210228-dirty`.
Image SHA256: `048e17c21f7f9989951aa592bac3168e5e71039c6a5f28f73f86db68deb90af6`.
The DTB is identical to trials 1–2.
Build metadata SHA256: `7472ac83676c3e2038e35f9b877b9544b43a8e94fdd9a9b9073dd0e5a09582f6`.

Guarded staging and trial boot completed. The recovery coordinator initially
refused its legacy-host precondition because this fresh trial had not undergone
module preparation; it made no recovery changes. The closeout instead verified
the target root UUID, trial command line, absent DWC3 module and unbound native
wrapper before requesting the guarded rollback reboot.

Staging log: `artifacts/logs/a733-usb3-r3-stage-20261112.log`.
Recovery precondition log:
`artifacts/logs/a733-usb3-r3-closeout-recover-20261112.log`.
Unprobed rollback log:
`artifacts/logs/a733-usb3-r3-unprobed-rollback-20261112.log`.

The next functional step remains a fresh guarded trial of this sealed bundle:
prepare matching modules, probe the native PHY, verify readiness and both xHCI
root buses, then prove an actual 5000-Mbit/s peripheral link and read-only I/O.
No successful PHY readiness or USB3 peripheral operation is claimed.

Initial closeout evidence hashes:
`artifacts/logs/a733-usb3-closeout-evidence-20261112.sha256`.
The persistent UART capture is
`artifacts/logs/uart/a733-uart-20261112T185837.821631Z.log`
(with the adjacent `.raw` stream); it remains live and is not assigned a
final whole-file hash while recording.

### Verified recovery before shutdown

Rollback boot ID: `26069136-463b-4fbd-aab2-e62591827c0b`.
The running known-good release was
`7.2.9-a733-host0-20261011T124926-00006-g17bba91987fe`.
The recovery verifier passed all 13 module hashes and full vermagic, normal
Image/DTB and preserved fallback checks, absent OTA pending marker, cleared
guard-sector magic, and active 15-second PID1/16-second hardware watchdog.
Temperatures were 48.3–49.5 C. Evidence:
`artifacts/logs/a733-usb3-r3-closeout-rollback-verified-20261112.log`.

The authorized `systemctl poweroff --no-block` completed. UART recorded the
designated root filesystem remounted read-only, all filesystems unmounted,
and `[85.169984] reboot: Power down`. The board was left shut down, with the
UART reader still running. The trial was not promoted; the verified normal
boot payloads remain installed for the next power-on.
Poweroff request log:
`artifacts/logs/a733-usb3-r3-closeout-poweroff-20261112.log`.

## Trial 3 functional run — 2026-11-19

The identical sealed trial 3 bundle was checksum-verified and restaged without
promotion. Boot ID: `4b09bcda-ca6a-4c53-bc04-417fda71adc8`.
The kernel-owned sequence reached `A733_USB3_PHY ready status=00000111`;
DWC3 and its xHCI child bound both native root buses. The four legacy USB2
hosts and the 480-Mbit/s `1a40:0101` hub were restored. The ordered UTMI
handoff changed `00230010` to `00030010`, followed by two kernel-owned USB2
reset pulses. Six root buses were present.

A Kingston DataTraveler 3.0 (`0951:1666`) on the upper blue Type-A port
enumerated at **5000 Mbit/s** on the native `6a00000.usb` xHCI child
(`usb2/2-1`). With the disk and partitions unmounted and read-only, two
64 MiB direct reads took 0.503 s and 0.476 s (127 and 134 MiB/s), both with
SHA256 `2142c2b01b40202d8c4e4f1be41bc2f93844622bedd743ca46e54a7d8df20aab`.
The reads produced no new kernel messages. No media writes were performed.

This proves a Gen1 peripheral link and read I/O on this exact Image/DTB, not
Gen2 (the root hub's advertised 10000 Mbit/s is not a peripheral link),
writes, DP/PCIe coexistence, suspend, or enablement in the normal boot.

Evidence: `artifacts/logs/a733-usb3-r3-{preflight,stage,probe,storage}-20261119.log`
and `artifacts/logs/uart/a733-uart-20261119T185225.601668636Z.{log,raw}`.

Recovery quiesced the four legacy hosts before native-wrapper removal.
UART reported `A733_USB3_PHY restored cold state` and control restoration
`00000000,0000000f,0000000f`; the five monitored functional clock enable and
prepare counts returned to zero. All four legacy hosts were rebound before
the guarded rollback reboot.

Rollback boot ID `ccf42a65-850e-43dd-89f1-d71b394f2a97` passed the known-good
Image/DTB and fallback checks, 13 module hashes and full vermagic, cleared OTA
state, and the runtime watchdog before rebooting to normal.
Evidence: `artifacts/logs/a733-usb3-r3-{recover,rollback-verified}-20261119.log`.

Normal boot ID `b0922b55-5e96-483c-b094-3ef54439ac6d` passed the same checks
with no OTA command-line flags and the legacy USB host service active. The
board was left on the known-good normal boot with UART capture running.
Evidence: `artifacts/logs/a733-usb3-r3-normal-verified-20261119.log`.
Log checksums: `artifacts/logs/a733-usb3-r3-evidence-20261119.sha256`.

## Unattended warm boot — 2026-11-19

The `a733-usb3-auto1-20261119` bundle used integration
`2f1d5c327df052e04c13f9dccad243732dc8c32a` and the same trial DTB. It built
`USB_XHCI_HCD`, `USB_XHCI_PLATFORM`, `USB_DWC3`, `USB_DWC3_OF_SIMPLE`,
`USB_DWC3_GENERIC_PLAT`, and `SUN55I_PCK600` into the Image. Legacy hosts
remained modules loaded by the watchdog-gated host service. All 13 matching
modules and their full vermagic were verified before reboot. No coordinator,
manual bind, USB power-policy override, or userspace register access was used.

| Payload | SHA256 |
| --- | --- |
| Image | `05ecde4be5fec61cdd5222b078eca47b5c5b1c56bfbcb2e798a2fbfcbc54e434` |
| Trial DTB | `cf275a54001c7a28a974fa008c14205e9fc3469fcdfc8b0b79e44b755d40997b` |
| Build metadata | `19a6a156f2c5d956a5fa563cb22ce4cf135dd4cdc5a369b07b673bca8935cbe5` |

Boot ID `89a6c3dd-fa21-4955-b7c9-e6be5dfca50b`: the PHY reached `00000111`
at 11.18 s, xHCI registered both root buses before PID 1, and the Kingston
enumerated at 5000 Mbit/s. The four legacy controllers bound and host1's
`1a40:0101` hub enumerated at 480 Mbit/s. Two unmounted read-only 64 MiB
direct reads matched the trial 3 digest with no new kernel messages.

The ordered UTMI handoff and USB2 reset markers were absent; the native
USB2 root was runtime-suspended when inspected. The previous CCF worker
would only use a root already active by the time the legacy hosts bound,
so SuperSpeed I/O alone was insufficient to pass the trial. Integration
`ab1d4803be5dd7ea53e0ca452c5e45fde6eb1a35` requests asynchronous runtime
resume with a temporary vote for the pending handoff and still refuses
MMIO unless the required devices are active and the USB2 root is empty.

Rollback (`c4f604f9-623e-4c4b-a3b0-684f9c9d37bc`) and subsequent normal boot
(`3eb12cc2-0e39-408d-ae6e-a24203d5c3cf`) passed the known-good payload,
13 module hashes/full vermagic, guard state and watchdog checks. The normal
boot and preserved 7.1.3 fallback were not changed. UART and evidence hashes:
`artifacts/logs/uart/a733-uart-20261119T185225.601668636Z.{log,raw}` and
`artifacts/logs/a733-usb3-auto1-evidence-20261119.sha256`.

### Runtime-PM fix: guarded warm boot

`a733-usb3-auto2-20261119` used integration
`ab1d4803be5dd7ea53e0ca452c5e45fde6eb1a35`, the same built-in config
options and trial DTB, and a verified matching 13-module set.

| Payload | SHA256 |
| --- | --- |
| Image | `5adb90edca0081e7945e04690d14f36a79c89a547e916cbc00f1c603862cc77e` |
| Trial DTB | `cf275a54001c7a28a974fa008c14205e9fc3469fcdfc8b0b79e44b755d40997b` |
| Build metadata | `932fec673a0865ec6585a1b46e598aec7edc6af7e6bac29405a83c89130776b8` |

Boot ID `22136317-f46c-4f60-8dc4-ba127e7d3733`: PHY ready (`00000111`)
at 11.181 s, xHCI registered both roots at 11.276–11.330 s, and the
Kingston linked at 5000 Mbit/s at 12.009 s. The kernel switched the UTMI
mux with all four legacy controllers bound at 37.357 s
(`00230010 -> 00030010`, `hosts=f`) and completed two reset pulses at
37.389 s. The host1 hub linked at 480 Mbit/s. After the handoff the
native USB2 root autosuspended again. No coordinator, manual binding,
or userspace USB power-policy override was used.

Two unmounted read-only 64 MiB direct reads took 0.457 s and 0.509 s,
both with SHA256
`2142c2b01b40202d8c4e4f1be41bc2f93844622bedd743ca46e54a7d8df20aab`
and no new kernel messages. The watchdog remained active and the
known-good normal Image was unchanged. Evidence:
`artifacts/logs/a733-usb3-auto2-evidence-20261119.sha256` and the UART
capture above.

The Kingston disconnected at 93.576 s and re-enumerated on `2-1` at
5000 Mbit/s at 110.580 s. After reconnection, two more unmounted read-only
64 MiB direct reads matched the boot-time digest with no new kernel messages
(`artifacts/logs/a733-usb3-auto2-hotplug-storage-20261119.log`).

The USB2-only `090c:1000` stick enumerated at 480 Mbit/s on upper blue
through legacy EHCI (`4101000.usb`, `5-1`) at 174.423 s. Moved to the
lower socket, it enumerated through native xHCI (`6a00000.usb`, `1-1`)
at 214.215 s, also at 480 Mbit/s. Two read-only 8 MiB reads on each path
matched SHA256
`e6ac84fad83c8c367ead393916fcf9dab55d8e8b28c6172f0621b6307970de36`.
Host1's hub stayed enumerated at 480 Mbit/s throughout.

### Guarded cold boot and default DT

The same `auto2` Image and DTB were restaged from verified normal boot
`2682cc5b-6b7e-4f37-9876-c391082d23b8`. UART recorded `reboot: Power down`
after the filesystems were unmounted. The next Linux boot used the guard
trial (`2f0b4fd8-d8d4-46a6-9587-444b2ae15009`): PHY ready at 11.188 s,
Kingston at 5000 Mbit/s at 12.021 s, UTMI handoff at 36.112 s and two reset
pulses complete at 36.144 s. All four legacy controllers bound and the
host1 hub was still at 480 Mbit/s. Two direct read-only 64 MiB reads
matched the warm-boot digest without new kernel messages.

Integration commit `11a1a6836c64218cc221777ab78dcd779ff22679` makes that
fixed-host USB3 profile the normal DT. A clean ARM64 build with
`sun60iw2_defconfig` reproduced the trial DTB byte-for-byte and verified
the built-in native USB/SerDes stack and modular legacy hosts. The
separately built USB2-only fixture still reports `maximum-speed =
"high-speed"`. At that point only the build default changed; the
installed boot payloads and preserved 7.1.3 bundle were unchanged.

### Default deployment — 2026-11-19

Before staging the default build, the `auto2` cold trial was reset into
the retained USB2 boot set (`54b7c641-02f0-4c71-9cdb-4bc7dc6fb706`);
the following normal boot was `6737f8cc-fbb5-4c6d-ba0d-93c4622de110`.
The retained Image and DTB, all 13 recovery modules and their full
vermagic, and the cleared guard were verified on the designated SD card.
The preserved 7.1.3 Image, DTB and Wi-Fi modules matched their known
hashes. UART capture stayed attached throughout.

The default bundle, `artifacts/builds/a733-usb3-default-20261119/`, was
built from a clean checkout of `11a1a6836c64218cc221777ab78dcd779ff22679`
with `sun60iw2_defconfig` and AArch64 GCC 16.2.0 (`Image dtbs modules`).
Its release is `7.2.9-a733-usb3-default-20261119-00017-g11a1a6836c64`;
the full vermagic appends `SMP preempt mod_unload aarch64`. The final DTB
is byte-identical to the `auto2` trial DTB.

| Payload | SHA256 |
| --- | --- |
| Image | `9ab6e3c69fb49f176871e78f30f81471296238a917f96f47d277e24343a41e22` |
| DTB | `cf275a54001c7a28a974fa008c14205e9fc3469fcdfc8b0b79e44b755d40997b` |
| Build metadata | `32c0910943f3f99fb95c92cf2f1e6d7cd89475a9616d72c5e2bf272bee573c1c` |
| Bundle manifest | `aabd37ba0fa30f9491eb207403f7fa1167c2e0c6ef84e64947b58ca99df13487` |

The guarded default boot (`8a5de43a-5387-4f5a-a685-0b7bacf0f97f`) reached
the serial login and SSH. The board verified all 13 modules and their
full vermagic. Kingston `0951:1666` enumerated through native xHCI at
5000 Mbit/s; two unmounted direct reads of 64 MiB took 0.472 s and
0.506 s and matched the earlier digest with no new kernel messages.
Host1's USB2 hub `1a40:0101` enumerated at 480 Mbit/s. All four legacy
controllers bound, the UTMI handoff ran at 35.145 s with `hosts=f`, and
two reset pulses completed at 35.181 s. The watchdog remained active.

After explicit promotion, normal boot `2052d252-f1b0-4b97-b0f0-22053ceb8b60`
reached serial login and SSH with no OTA boot arguments. Both installed DTB
copies, the Image and all 13 modules matched the sealed build. The pending
file was absent and the raw guard marker was clear. Kingston and the USB2 hub
again linked at 5000 and 480 Mbit/s, respectively, with the handoff, reset and
watchdog active. The former USB2 boot set and modules remain available for
recovery; the preserved 7.1.3 Image, DTB and Wi-Fi pair were hash-verified
without booting 7.1.3 again.

UART and SSH captures: `artifacts/logs/a733-usb3-default-20261119-evidence.sha256`
(manifest SHA256 `c0229dac16b1a46879a32097c17e614165875b0370ac76770579476fa37e8890`).
