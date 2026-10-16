# Direct-socket USB2 functional trial — 2026-10-15

For the later successful high-speed enumeration and read-transfer result, see
[the 2026-10-16 UTMI handoff investigation](2026-10-16-direct-usb2-utmi-handoff.md).
The failed-trial descriptions below are historical, not the current result.

Following the [matched SerDes gate result](2026-10-15-serdes-gate-comparison.md),
the owner requested continued work toward functioning USB hosts. The next
isolated candidate permits normal DWC3 initialization after the recognized
identity, retaining the tested SerDes gates and existing experimental USB2 PHY.
SuperSpeed remains disabled; no PMA/lane or speculative CCU modifier writes
are added.

## Exact candidate

Experimental source `a54ff10d03de` on `3df3282f99aa`: only the identity-only
abort is removed, and its lab predicate renamed for the retained cached-ID
log. The hardened SerDes provider is byte-identical. The patch export
`artifacts/tmp/a733-direct-u2-full-init-20261015.patch` passed reverse checking.
This is not a change to the maintained integration kernel or WIP series.

- Release: `7.2.9-a733-direct-u2-20261015-00018-ga54ff10d03de`.
- Full vermagic: release plus `SMP preempt mod_unload aarch64`.
- Image SHA256:
  `3c1768716ecd1dd8eb97b0445e0716f2077c19a63636cdac33b80af237309118`.
- DTB SHA256:
  `48fd6920240a0d7996a014e4c7dc9a3ef46e340a900ecf564503f753e5b61e6c`.
  This is exactly the gate-enabled identity trial DTB, capped at high-speed.
- Bundle: `artifacts/builds/a733-dwc3-direct-u2-20261015/`.

Full Image/modules/DTBs, AIC8800 checks, copied snapshot revalidation, all
module vermagics and package hashes passed. The complete fresh backup and
normal USB2/fallback/guard checks passed again before deployment. Promotion
remains suppressed; the retained normal boot set was not replaced.

## Controlled probe boundary

The guarded helper verifies exact payloads, active watchdog, attempted raw
marker, root UUID and high-speed DT limit. It refuses mounted/swap USB media,
sets attached USB disk/partition software read-only, quiesces all four legacy
HCDs before the existing PHY's shared calibration writes, and bounds module
loads/sysfs probing. It restores host1 then host0 explicitly. On probe failure
it removes the wrapper before restoring HCDs; uncertain cleanup requests
next-reset recovery rather than claiming physical restoration.

## Outcome

Boot `7df92e1d-e537-49d5-b347-d808fd597ec5` passed exact-bundle/module
preflight. All four legacy HCDs were quiesced. The core read recognized
`33313130` but then timed out in `dwc3_core_soft_reset` (`-110`); no DWC3/xHCI
binding or direct-socket enumeration was claimed. Wrapper removal completed,
and explicit host1/host0 rebind restored all four roots and the attached USB2
hub. Final temperatures were about 50–51 C. Clean exit and rollback were
requested, followed by verified rollback and normal reboot.

## Bounded USB2-release follow-up

The shipped `combo_usb2_clk_set` at `0xffffffc008ab4930` conditionally sets
resource-0 offset-8 bit 4 during USB PHY init, after the earlier bus gate
setup. Exact Image SHA256 and the load/offset/OR/AND/select/store instruction
words are pinned by `artifacts/tmp/a733-usb2-release-host-tests-20261015.py`.
Secondary source labels this a USB2 PHY reset release; its necessity for the
soft-reset timeout remains a hypothesis until a new trial.

Isolated checkpoint `a71b89451` adds an explicit lab-only
`allwinner,release-usb2-reset` property. It first enables and checks bus gates,
then sets bit 4, saves/restores that additional owned field and retains
cleanup-failure poisoning. The property is rejected without gate enabling;
no frequency, voltage, selector, PMA/lane or auxiliary CCU changes are added.
Actual provider-C execution passed the existing 56 hardened cases plus 16
inherited-bit4 lifetimes and a failed-restoration/retry-poisoning case, under
ASan/UBSan. W=1, strict checkpatch and binding-document checks passed. These
are software tests, not physical sequencing proof. An initial test-wrapper
macro spelling failure was corrected and retained separately.

Release-bit4 trial boot `9b31db2f-4580-4448-a80f-a685fc4dfc66` used
`7.2.9-a733-u2-rst4-20261015-00019-ga71b89451762`, Image SHA256
`c9f19658454a9d72e39e3dd6891ca14aa85db1e112139c47fbeb367b20b2294c` and
DTB SHA256 `c014fbc3971de9ca5b53ce23996f75806a6bfd87234a0e3d6bc270a7c0d66662`.
UART readback was `00030010` and GSNPSID remained `33313130`; nevertheless
DCTL core soft reset again timed out (`-110`). Thus the additional bit is
not sufficient in this cohort. All four legacy HCDs and the USB2 hub were
restored, temperatures remained about 51 C, and clean rollback/normal reboot
was requested and verified. Probe and recovery logs are
`artifacts/logs/a733-usb2-release-{functional-probe,failed-probe-recovery,rollback-to-normal}-20261015.log`.
SSH disconnect status 255 after a requested reboot is not itself a failed
recovery; the UART marker and following boot identify the actual transition.

## Configured-host reset-path investigation

The shipped Image's `dwc3_core_soft_reset` at `0xffffffc00883c500` first checks
current role at structure offset `0x36c`, then separately checks configured
mode at `0x368`. The corrected shipped probe decompilation stores the
`usb_get_dr_mode()` result at decimal offset 872 (`0x368`). For configured
host, its alternate branch pulses bit 31 of GUSB3PIPECTL(0) and
GUSB2PHYCFG(0), waits 1–2 ms, clears both, then waits 50 ms; it does not issue
DCTL.CSFTRST. The newer comparison BSP source lacks this exact branch, so it
must not be used as a substitute for the shipped binary.

Experimental checkpoint `16923e6cd` tests that reset path only for the A733
wrapper parent, fixed host mode, and high-speed limit. Non-DT, other parent,
peripheral mode and non-high-speed paths retain ordinary behavior. The same
sealed release-bit4 DTB is reused; the SerDes provider and USB2 PHY source
are unchanged. The branch is temporary generic-core instrumentation, not
maintained support or an upstream-ready workaround. It adds no reference-clock,
PMA/lane, voltage or frequency programming. Actual extracted-C execution
passed 33 reset-path/fence/timeout cases under ASan/UBSan; strict diff
checkpatch, W=1 core compilation, full Image/modules/DTBs, AIC8800 check,
and exact forward/reverse patch replay passed.

The sealed candidate is `7.2.9-a733-host-rst-20261015-00020-g16923e6cd78e`,
Image SHA256 `565ca36352ec30387212b01d9053f554a321ce52ec48a027a0720f2dbe922083`,
with the identical release-bit4 DTB. Its first probe logged
`A733_HOST_PHY_RESET mode=1 hw=2 role=0`, passed DWC3 core initialization,
and entered xHCI setup. However the inherited userspace helper requested
recovery after 10 seconds. xHCI subsequently reported `can't setup: -110`
during shutdown. Since native xHCI setup allows two separate 10-second
reset/readiness waits, that run is confounded by premature recovery; it is
not clean proof of which xHCI handshake failed. No functional root bus,
peripheral enumeration or traffic is established. UART shows clean reset
into rollback and verified return toward the normal boot.

A same-image/DTB recheck raises only `LOAD_dwc3`'s userspace allowance to
45 seconds; all other module and sysfs cleanup limits remain 10 seconds.
Actual extracted userspace callback tests verify that selection. Focused
xHCI dynamic-debug output is enabled before the platform HCD loads, without
new hardware settings or kernel changes.

The same-image recheck, boot `fee8a173-94eb-4135-bca5-2139d328ae37`,
completed naturally within its 45-second allowance. Dynamic debug logged
`Resetting HCD` at 56.265 s, then `can't setup: -110` at 69.704 s; neither
`Wait for controller to be ready for doorbell rings` nor `Reset complete`
appeared. In this exact kernel's `xhci_reset`, the former follows successful
CMD_RESET handshake, so this localizes the failure to CMD_RESET clearing,
not later controller readiness. DWC3 was bound but its xHCI child did not
bind; no functional direct-port root bus or transfer was established.
Wrapper removal and all four legacy HCD/hub restoration completed normally.

Recovery then verified normal boot `ecaed0f4-2e24-4612-ba50-52dc7c13bcd4` on
`7.2.9-a733-host0-20261011T124926-00006-g17bba91987fe`: exact normal Image/DTB,
13 module hashes/full vermagic, preserved 7.1.3 Image, cleared pending marker
and raw guard, and the active 16-second watchdog. Temperatures were about
49–50 C. No trial was promoted. Recovery and diagnostic logs are
`artifacts/logs/a733-host-reset-native-wait-{recheck,recovery,rollback-to-normal}-20261015.log`
and `artifacts/logs/a733-host-reset-final-recovery-clock-baseline-20261015.log`.
The latter's initial supplemental-clock check rejected a sysfs module entry;
the preceding sealed boot/module verification had passed. A sysfs module
entry is not equivalent to a bound device, so the read-only supplemental
check was corrected to require no controller binding rather than no module
entry. No hardware setting was changed by that correction.

The current evidence does not justify bypassing xHCI reset. Further work
must establish the actual SerDes functional/reference-clock and PHY contract;
GSNPSID accessibility and successful software-framework ownership tests do
not establish those clocks or PHY operation. The maintained kernel/PHY
implementation and known-good boot set remain unchanged.

## Read-only reference-clock follow-up

The recovered normal baseline returned these clock-control words via
read-only mappings of the already-active CCU/RTC apertures (no inactive
SerDes/PMA accesses):

- CCU `0x030013c0`: `00000000` (SerDes configuration clock control).
- RTC `0x0709016c`: `00000500` (DCXO output gates).
- CCU `0x03001360` and `0x03001364`: both `00000000`.

The shipped DT supplies `serdes-clk`, `dcxo-serdes0-clk` and
`dcxo-serdes1-clk`; its DCXO provider is RTC CCU, not R-CCU. Shipped clock
objects `dcxo_serdes0_clk` at `0xffffffc0096811e8` and `dcxo_serdes1_clk`
at `0xffffffc009681298` contain masks `0x10`/`0x20` and register offset
`0x16c`. The configuration-clock object at `0xffffffc009674a40` contains
gate word `80000000` and offset `0x13c0`. The pinned offline contract script
is `artifacts/tmp/a733-serdes-reference-contract-offline-20261015.py`;
readback is in `artifacts/logs/a733-recovered-clock-words-readonly-20261015.log`.
The RTC bit 4 here is a different register from SerDes offset-8 bit 4.

These are baseline observations, not in-probe clock readbacks or frequency
measurements. The current lab provider only votes its two access clocks;
it does not implement the shipped functional/reference-clock contract.
Clock ownership, failure rollback and interaction with the shared RTC block
must be established before extending the trial. Reference votes alone are
not presumed sufficient, and no PMA/lane sequence was deployed.

## Existing-clock DT-only prerequisite trial

The integration RTC CCU already exports `CLK_HOSC_SERDES0`, with the
shipped bit-4/offset-`0x16c` gate and an oscillator parent. The main CCU
already exports `CLK_SERDES_PHY` at `0x13c0`. No new clock or RTC driver is
needed to exercise these votes. Experimental binding checkpoint `6177713ab`
and DT checkpoint `2597f7a16` append configuration/reference clocks after
`system`, `msi` and the existing SerDes access/reset prerequisite in the
wrapper's bulk-clock list. The configuration assignment requests the
shipped 100 MHz from the existing 600 MHz fixed-factor parent; it does not
request a PLL rate change. The unchanged wrapper already gets/prepares,
unwinds and releases its complete bulk-clock list.

Bundle `artifacts/builds/a733-dwc3-ref-clocks-20261015/` deliberately retains
the preceding `16923e6cd` Image and every module byte, release and full
vermagic. Its replacement DTB SHA256 is
`1fe7172418ebe62e5cea48f63683a59547bb310ea6bff6004ba0719652cbc9f3`.
`SOURCE-PROVENANCE.json` separates Image/module origin from DT-source tip.
Flattened comparison proves only five wrapper properties changed: clocks,
clock-names and the three configuration-clock assignment properties. Exact
forward/reverse patch replay, DT compilation, binding-document checks and
wrapper DT validation with the full kernel reference schemas passed. The
first schema-only invocation lacked the child DWC3 reference schemas; it
was not an actual DTS failure. Checkpatch required separating binding and
DT commits; the generic new-file MAINTAINERS advisory was explicitly
excluded for the isolated laboratory DT. A byte-text decoder error and a
read-only staging-copy error were corrected before sealing; original failed
logs remain retained.

Preflight requires zero software owners and disabled inherited configuration
and SerDes0 reference gates before the controlled probe. Read-only CCU/RTC
snapshots and CCF summaries will be captured around the trial. Clock votes
are not treated as measured waveforms or a completed PHY implementation.
No PMA/lane table, CCU key/modifier workaround or CPU/voltage experiment is
added. The assigned configuration divider can remain changed after module
cleanup; hard rollback and a fresh baseline check are required rather than
claiming physical restoration from balanced CCF counts.

The DT-only attempt aborted in preflight, before legacy-host quiescing or
DWC3 loading: `hosc-serdes0` was absent from the live CCF summary. The first
helper reported `KeyError`; it now reports an explicit missing-clock error.
Read-only inspection confirmed `/sys/bus/platform/devices/7090000.rtc`
exists but has no bound driver, with compatible `allwinner,sun60i-a733-rtc`.
The existing RTC CCU definition alone therefore does not register this clock
on this build. Recovery verified rollback payload hashes, cleared the guard
and requested normal reboot. The owner subsequently restarted the board;
fresh preflight verified the known-good host0 release, expected root UUID,
watchdog, preserved fallback payloads and USB2 baseline. No functional-port
result was obtained from the DT-only attempt.

## Isolated reference-gate bridge candidate

Experimental commits `e26579157`, `74cb58780` and `eca632fd4` add a separate,
default-off laboratory gate provider and DT variant rather than pretending
the absent RTC driver registers its CCU. It exclusively claims physical
word `0x0709016c`, checks a reported 24 MHz oscillator parent and a cold bit 4,
and registers the standard CCF gate helper for that bit. Probe registration
does not write the word. Other RTC/calendar fields are not initialized;
system suspend is rejected. Exclusive resource claiming rejects an already
claimed RTC word, but is not a general RTC coexistence/retention contract.
No PMA/lane programming or xHCI-reset bypass is introduced.

Twelve actual extracted-C probe tests passed with host resource/registration
mocks and ASan/UBSan. Eleven UML real-framework cases passed, including a
standard-gate shared-vote/unrelated-field test (test commit `892e2031e`).
That UML case does not execute the ARM64 platform probe or physical RTC IO.
W=1 object compilation, strict source/DT checkpatch, binding-document checks,
full build, full-reference sealed-DTB validation and forward/reverse patch
application checks passed. Existing `/soc` and wrapper DTC warnings remain;
these results are not hardware or electrical-clock validation.

Sealed bundle `artifacts/builds/a733-dwc3-ref-bridge-20261015/` has release
`7.2.9-a733-ref-bridge-20261015-00025-geca632fd4705` and full vermagic
`7.2.9-a733-ref-bridge-20261015-00025-geca632fd4705 SMP preempt mod_unload aarch64`.
Image SHA256 is
`00d99804d0834ce67134753e535ca4ebc30330b41b6e39b6d5dbb74dcde30dab`;
DTB SHA256 is
`e0e392932ad7a3115ebd0ca46f9e5b09ccaa86f6f391a3a05fb779a33091bb1a`.
Unlike the preceding DT-only cohort, this is a rebuilt kernel/module set.
Guarded staging and exact-bundle preparation passed after fresh baseline
and USB2 preflight. The controlled probe still failed xHCI CMD_RESET:
`Resetting HCD` at 54.785223 seconds, followed by `can't setup: -110` at
68.165283 seconds. GSNPSID was `33313130`; no xHCI child remained bound.
This does not establish root-bus operation or traffic on the direct port.

Preflight readbacks were configuration word `0x030013c0=00000000` and RTC
word `0x0709016c=00000500`, with zero CCF owners. After the failed xHCI
probe, before wrapper removal, CCF reported one prepare/enable vote for
both clocks, configuration rate 92307692 Hz (not the requested 100 MHz),
and reference rate 24000000 Hz. RTC read `00000510` and returned to
`00000500` after wrapper removal, with both CCF votes returning to zero.
These are software-reported rates and register samples, not measured
waveforms.

**Diagnostic-address correction:** the helper sampled `0x030013c0` for
configuration, but both sealed and shipped DTs map the main CCU at
`0x02002000`. Offset `0x13c0` therefore resolves to `0x020033c0`.
The zero samples at the former address are not CCU configuration evidence;
the earlier inference of rejected writes is withdrawn. The same error also
affects the main-CCU baseline samples listed above at `0x03001360` and
`0x03001364`. RTC samples are unaffected. A corrected helper derives the
address from the live DT and verifies the expected mapping. The original
cold configuration-gate assertion was therefore ineffective, though CCF
ownership checks passed. A fresh guarded recheck is needed for valid
in-probe configuration readback; no speculative CCU writes are justified.

Failure cleanup restored all four legacy HCDs and the USB2 hub. The explicit
recovery helper captured inventory, restored hosts and emitted
`A733_DIRECT_U2_PHY_EXIT_AND_USB01_RESTORED_REBOOT_TO_ROLLBACK` before SSH
closed on reboot (exit 255 is not by itself a recovery failure). Final
rollback and normal-boot verification are pending. Evidence is retained in
`artifacts/logs/a733-ref-bridge-{functional-probe,failed-probe-recovery}-20261015.log`
and the persistent UART capture. No trial has been promoted.

### Same-bundle corrected-address recheck

Fresh normal-boot preflight verified the host0 release, fallback hashes,
guard-clear state and USB2 recovery before restaging the identical bridge
bundle. The helper derived `0x020033c0` from the live DT. Cold readbacks were
configuration `00000000` and RTC `00000500`, with no CCF owners. On xHCI
failure, before wrapper removal, readbacks were configuration `81000005`
and RTC `00000510`, with one prepare/enable vote each. After removal they
were configuration `01000005` and RTC `00000500`, with zero votes. Thus the
sampled configuration and reference gate bits did change; configuration
mux/divider fields persisted until reboot. No rejected-write claim remains.
CCF still reported 92307692 Hz and 24000000 Hz, not measured frequencies.

GSNPSID was `33313130`. `Resetting HCD` appeared at 53.753565 seconds and
`can't setup: -110` at 67.128848 seconds. No `Reset complete` or successful
xHCI child appeared. All four legacy HCDs and the `1a40:0101` 480-Mbit/s hub
were restored. Evidence is in
`artifacts/logs/a733-ref-bridge-recheck-{prepare,probe,recovery}-20261015.log`.
Rollback payload hashes and the preserved 7.1.3 fallback verified, the
guard was cleared and normal reboot completed. Fresh preflight and USB2
recovery checks passed on the known-good host0 release, with watchdog active.
See `artifacts/logs/a733-ref-bridge-final-recovery-clock-chain-20261015.log`.
The same-image trial remains unpromoted.

The recovered baseline's read-only parent capture reports `pll-ref` at
22153846 Hz, `pll-periph0-4x` at 2215384600 Hz, and the clock named
`pll-periph0-600M` at 553846150 Hz. The trial divider value 5 divides by six,
consistent with the reported 92307692 Hz. PLL_REF word `0xf8675f00` is
unchanged firmware configuration; using the current driver's factors gives
96/104 times the declared 24 MHz input. A 26 MHz input would instead produce
24 MHz. This is a clock-model/oscillator hypothesis, not a measured input
frequency or permission to retune PLLs. Main CCU baseline words are now
correctly captured at `0x02002000` (PLL_REF), `0x020020a0` (PERIPH0),
`0x020033c0`, `0x02003360`, and `0x02003364`.

Read-only RTC selection word `0x07090160=983fb0f7` selects index 2 in bits
15:14. The exact shipped Image's `dcxo_clk` object at
`ffffffc0096813f8` pins shift 14, width 2 and register offset `0x160`;
RELA-resolved parent array at `ffffffc008f26680` is `dcxo24M`, `dcxo19_2M`,
`dcxo26M`, `dcxo24M`. The shipped `ccu_mux_get_parent` callback at
`ffffffc0089fba90` delegates to the extracted-field helper at
`ffffffc0089fb9e0`. Thus firmware configuration selects the shipped 26 MHz
model, whereas the current upstream DT declares 24 MHz. The schematic also
labels a 26 MHz oscillator, but populated-board frequency is not measured.
This explains the CCF accounting discrepancy under the current model; it
is not evidence that physical configuration clocking was actually 92.3 MHz
or the cause of reset failure. No oscillator/PLL configuration was changed.
The existing laboratory gate's 24 MHz parent check only checks that model,
not a waveform. Any future oscillator-model correction needs separate
whole-tree clock-consumer review rather than a USB-only frequency tweak.
Reproducible binary proof and decompilation are retained as
`artifacts/tmp/a733-shipped-dcxo-selection-proof-20261015.py`,
`artifacts/logs/a733-shipped-dcxo-selection-proof-20261015.json` and
`artifacts/logs/a733-ida-shipped-dcxo-mux-20261015.c`.

## Offline follow-up: missing combo control and parameter contract

Exact shipped ARM64 helper bytes were executed under Unicorn 2.x in private
RAM, never against board MMIO. Forty-six `combo0_usb_clk_set` cases at
`ffffffc008ab49d0` confirm that enable sets mask `0x01100001` in combo0
control resource offset 4 and clears low four bits in parent resource 1
offsets `0x100` and `0x104`. Shipped DT resources resolve those words to
`0x06c01004`, `0x06c06100`, and `0x06c06104`. All writes are 32-bit. These
are absent from the current bus-prerequisite provider; naming them clock
operations follows the shipped helper, not a full register specification.
Its disable operation clears/sets those fields rather than restoring their
inherited state, so copying that inverse is not an ownership solution.

Eight raw `combo0_usb_phy_reset` cases at `ffffffc008ab4da4` pin additional
control writes, polls, and a readiness-dependent 16-bit PMA write at combo0
PMA offset `0x18010`. Delay and logging callees are mocked; ready bits and
register contents are synthetic. These tests validate instruction-level
branches and widths, not timing or physical reset behavior.

Six parameter-callback traces at `ffffffc008ab74f0` confirm that the parent's
`udp-disable`-absent flag selects `combo0_configure_usb_dp.isra.0` at
`ffffffc008ab5620` after USB initialization. The shipped DT indeed lacks
that property. Synthetic modes 0/1/2 each give 234 writes, including 231
PMA halfword writes, on this shared path; the USB-only synthetic path gives
170 writes, including 169 PMA halfword writes. Live vendor orientation/mode
was not captured. This establishes that the provider/clock-only experiment
is not equivalent to shipped PHY initialization; it does not establish that
all those writes are necessary for high-speed USB or safe to deploy.

Scripts `artifacts/tmp/a733-shipped-{combo-clock,combo-reset,usb-dp-param}-emulation-20261015.py`
and corresponding JSON/logs retain the Image hash, synthetic cases, write
footprints, branch results and limits. There were no hardware writes in
this follow-up. The board remains on the recovered known-good boot set;
next work must isolate and validate control/reset ownership and readiness
before another candidate, without blindly importing PMA/lane tables.

### Offline saved-field control prototype

Experimental checkpoints `790a40af9`, `5a939b925` and `f9c5ed0fb` add an
independently written, default-off control-clock ownership prototype and
draft binding. It claims only the exact three words above, acquires the
existing access/configuration/reference prerequisites, snapshots all owned
fields before writing, verifies writes, and restores saved fields in reverse
order while preserving unrelated changes. Failed restoration latches retry
blocking and requires reset recovery. It does not use the shipped disable
recipe, map PMA, initialize lanes, bypass xHCI reset or support suspend.
At those checkpoints there was no enabling board DT or sealed/deployed build
for this prototype.

Seventy-two actual extracted-C callback cases passed ASan/UBSan checks for
saved fields, dependency rejection before IO, partial write failures,
cleanup failures and retry blocking. Thirteen actual extracted-C probe cases
passed with host resource/registration mocks; they check exact resource
bounds, deferred dependencies and registration failures without MMIO. Mock
resource tests do not prove real devm cleanup or foreign-driver exclusion.
W=1 ARM64 object compilation, binding-document validation, strict source
checkpatch and forward/reverse patch checks passed. The first build paused
on the new default-off Kconfig prompt; it was answered off. Its first style
check identified the absent draft binding, which was then added before the
successful retry. Failed logs are retained.

UML checkpoint `125f98d58` includes the identical prototype C and exercises
its callbacks through real CCF with the existing synthetic prerequisite
fixture. All twelve suite cases passed, including shared votes, final-release
restoration, unrelated-field preservation and balanced dependencies. The raw
kernel log has no warning/BUG/Oops/lockdep diagnostic. This is not a complete
ARM64 platform topology, live register semantics or DP/PCIe coexistence test.
Evidence is retained under
`artifacts/logs/a733-combo0-control-{offline-validated,probe-tests,real-framework-uml}-20261015.log`;
the raw UML capture has suffix `-raw.log`. The callback and probe tests live
in the experimental worktree's `tools/testing/a733-combo0-{control,probe}-lab-test.py`.
None of these offline results establish that the three fields alone can
release xHCI reset. Maintained support and the recovered board are unchanged.

### Observation-only candidate preparation

Follow-up checkpoints `ee6de8c96`, `788894f3f` and `5bde10714` force platform
probe to set `observe_only=true`, with no DT write-enable property. Prepare
acquires the established access/configuration/reference prerequisites, reads
and logs only the three control words, unwinds those votes and returns
`-ECANCELED` before wrapper child population. The saved-field write path
remains accessible only to offline fixtures. This is not entirely write-free
hardware activity: the already-tested prerequisite providers still vote
their clocks and reset. It introduces no writes to the three new control
words or PMA/lane tables, and no DWC3/xHCI probe is intended.

The new isolated observation DT appends this prerequisite last. A bounded
remote helper requires exactly three observation records, no DWC3 binding,
no xHCI reset attempt, zero residual functional-clock votes and restored
legacy hosts. It retains one observation per boot and guarded rollback.
Source observation tests now pass 73 callback and 13 probe cases; UML
checkpoint `4460225f9` passes all 15 real-framework cases, including failed
writes, failed restoration/retry blocking and zero-write observation
cancellation. Strict style, W=1 object, schema-document and exact exported
patch replay checks passed. The first reduced replay fixture omitted the
existing wrapper binding; adding that base file fixed the fixture, after
which all touched files matched the tip and both actual-C suites passed.
The export base/tip is `eca632fd4..5bde10714`.

The observation-only full build, seal, DT validation and guarded hardware
capture completed. See the 2026-10-15 investigation checkpoint below for observed
words and cleanup. The board was returned to the verified host0 baseline;
there is no new functional USB or PHY claim.

## Evidence

- Build/seal: `artifacts/logs/a733-direct-u2-build-seal-20261015.log`.
- Staging/reboot: `artifacts/logs/a733-direct-u2-stage-reboot-20261015.log`.
- Controlled probe: `artifacts/logs/a733-direct-u2-functional-probe-20261015.log`.
- UART: `artifacts/logs/uart/a733-uart-serdes-20261015T145107Z.{log,raw}`.


## Investigation checkpoint — 2026-10-15 (historical)

### Results since the earlier direct-port trials

The experimental combo0 observation bundle `artifacts/builds/a733-dwc3-combo0-observe-20261015/` was built, sealed, schema-validated and staged under the guarded trial procedure. Its capture read combo0 words `0x06c01004=0`, `0x06c06100=0xf`, and `0x06c06104=0xf`. The probe made no writes to these words, DWC3, or xHCI; it cancelled as designed. Legacy hosts and hub were restored. Earlier combo0 saved-field writes (`01100001,00000000,00000000`) followed by restoration (`00000000,0000000f,0000000f`) also did not resolve xHCI reset timeout.

The maintained CCU description now includes the shipped USB2 reference-clock gate bit 31 at `0x02003348`; maintained generator input/output change was committed as `96c2a66` (the isolated experimental counterpart is `f12eddfc6`). The guarded reference-gate-only trial verified bit 31 enabled while the probe ran and disabled afterward, but still failed xHCI CMD_RESET with `-110`; no xHCI child appeared. No promotion followed.

A separate combined verified-clock-fields bundle exists at `artifacts/builds/a733-dwc3-clks-combined-20261015/`. It is built but, as of this checkpoint, **not staged and not hardware-tested**. No authorization to promote any trial has been given.

### Vendor-source lead: U2-only PIPE clock

A new source-level lead is the vendor AW USB2 PHY driver `references/orangepi-vendor-linux-6.6/bsp/drivers/usb/phy/sunxi-awphy-plat.c`. For its PHY2 path, `sunxi_phy2_init()` optionally enables a child clock named `u2_only_clk`, after requesting 120 MHz; `sunxi_phy_plat_create()` retrieves that clock from the child DT node. The A733 CCU implementation already describes `usb2-u2-pipe` at main-CCU offset `0x1364` with gate bit 31 and a `pll-periph0-480M` parent option. The vendor Synopsys Combo PHY source also names `USB2_U2_PIPE_CLK_SEL` as bit 20 of its USB bus-gating register at subsystem offset `0x8`; its enable helper shown in source sets ACLK/HCLK and the U3-only UTMI selector, not bit 20. These are vendor-source observations, not proof that the same sequence applies to the shipped board image or current direct-port topology. The vendor sources remain secondary to exact-image evidence.

Important correction to the earlier conversational diagnosis: it asserted that DWC3 HCRST requires both UTMI and PIPE clocks, and that the missing U2-only PIPE path is the cause. **That causal claim is not established.** We have not proved from exact shipped binary or on-board measurement which clock(s) this specific DWC_usb31 instance requires for HCRST, nor captured these U2-only clock/gating fields during a working or failed direct-port initialization. The putative `0x06c00008`/bit-20 relationship and proposed main-CCU gate are hypotheses only. Do not treat the prior assistant's confident explanation as a hardware finding or as authorization to write registers.

### Current state and blocker

Direct USB2 remains nonfunctional. Repeated guarded trials—direct USB2, DWC3 reset-path variations, combo0 control fields, and USB2 reference-gate-only—have failed to produce a successful xHCI CMD_RESET. The native xHCI reset path reports `can't setup: -110`; there is no verified direct-port root hub, device enumeration, or transfer. Prior reset-path instrumentation established that this is the CMD_RESET handshake failure, not a later xHCI readiness wait. The known-good host0 USB path and 7.1.3 fallback have been restored/retained after trials; no trial was promoted.

The remaining engineering blocker is identifying, from exact shipped-image/runtime evidence, the complete and safe clock/reset/PHY initialization contract for this direct port. In particular, the U2-only PIPE clock lead must be checked against the shipped DT/binary and read-only recovered baseline before any proposed trial. CCF rates/votes and register samples do not demonstrate physical clock waveforms. No PMA/lane recipe, speculative CCU write, supply change, or xHCI reset bypass is justified by current evidence.

Next guarded test, if pursued: first verify normal host0, root UUID `6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf`, exact bundle, watchdog, persistent UART, fresh coherent backup, and rollback readiness. Establish the relevant clock IDs, parent/rate programming, gating/reset ownership, and supported PHY topology from the exact shipped image; then decide whether the un-staged combined bundle is a bounded test. Preserve the established high-speed-only cap, collect exact UART evidence, and restore the known-good boot set on failure. Never promote automatically.

Evidence added in this investigation includes `artifacts/logs/a733-u2ref-gate-functional-probe-20261015.log`, `artifacts/logs/a733-u2ref-gate-recovery-20261015.log`, `artifacts/logs/a733-u2ref-gate-rollback-to-normal-20261015.log`, `artifacts/logs/a733-usb-vendor-clock-indices.txt`, and `artifacts/logs/a733-usb3-vendor-clock-indices.txt`. Further register/source analysis must be recorded with exact provenance; vendor source is not hardware proof.
