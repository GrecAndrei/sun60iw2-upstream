# 2026-10-18: Python MMIO preclear correction

## Scope and recovery boundary

The owner reauthorized device work after the board returned. The designated
root UUID was reverified as `6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf` on
`/dev/mmcblk0p1`. Normal host0 boot
`950cae06-6faa-41a4-8bab-24e0dcc06a9d` passed payload hashes, all 13 module
hashes/full vermagics, zero raw guard, no pending trial, four legacy bindings,
watchdog/thermal checks, and no bound native controller. A new persistent
UART capture was opened without startup bytes after confirming no competing
reader: `artifacts/logs/uart/a733-uart-20261018T160848.423685Z.raw`.

The controlled comparison reused the **unchanged sealed deferred bundle**:

- Release: `7.2.9-a733-utmi-deferred-20261016-00040-g81d908734ee5`.
- Image: `6b03e6c8e752e79de8ef39e7b4f9f1f96eeb5d378a17060e8fb3d6320af2a059`.
- DTB: `72f8fbf4e19d36a7fadb6d6f2f85484e9449e9e515ec27f355d81fed7eb75803`.

No new kernel Image/DTB/modules bundle was built. The offline teardown fix
`76f2974e28704c5e7dc69f7d9635a2f6852340e1` remains unvalidated on hardware.
All trials remain unpromoted; neither this work nor the root-hub registration
establishes SuperSpeed, PMA/lane support, coexistence or suspend/resume.

## Explicit C versus Python intervention

Boot `70881b68-f63e-4667-835b-d0af88246dc6` passed native reset and restored
all legacy bindings. The native USB2 root was kept awake before automatic
handoff, which logged `hosts=f` at 82.012252 seconds. No stick enumerated.

The new read-only observer derives runtime MFINDEX from RTSOFF; operational
`0x06a00048` is CRCR, not MFINDEX. Its standalone executable SHA256 is
`a1cbcd747b58b2ccc8091b32c432193a1d74384b27538a8b0f88e4623333bfca`.
MFINDEX changed before and after intervention. This is **not** a physical
PHY-clock or frequency measurement and does not establish functional USB.

One explicit, barrier-ordered 32-bit C cycle, executable SHA256
`2f6927cfb14c3b03131813c6ba8bd455efd75f44ea50215932fa701adbb8c381`, read back
`00130010 -> 00330010 -> 00130010` with nominal 20 ms hold, but did not
expose the stick. The owner subsequently confirmed it remained in the same
port. No transfer test followed that C-only intervention.

The previously successful Python operation was then repeated as the second
manual cycle of this boot. Stick `090c:1000` enumerated under native xHCI at
480 Mbit/s. Two read-only direct 64 MiB reads matched SHA256
`06065c51d75c3bbaed9ae8f96cd199f6e11f1af22d2f2bdb52c0a74460df7d64`
at 15.331 and 15.412 MiB/s, with no new read-test kernel messages.
This is **manual Python-intervention success**, not automatic success, and
cycle count/elapsed time differ from the first C intervention.

Evidence is under `artifacts/logs/`:

- `a733-utmi-word-controlled-probe-20261018.log`.
- `a733-utmi-explicit-word-cycle-20261018.log`.
- `a733-word-owner-presence-confirmation-20261018.json`.
- `a733-word-python-positive-control-20261018.log`.
- `a733-word-python-positive-read-test-20261018.log`.

## The successful operation was not selector-only

The actual test system's Python is 3.14.6. Its `_struct` module was copied and
hash-checked against the board:
`6f03c4aa2bc026bcdea95657d32405e89868bc5f3566658c557cd6de1556db2c`.
This is the test-system interpreter, not the vendor kernel Image.

Binary evidence: the packing routine at module offset `0x40ac` unconditionally
calls `memset(buffer, 0, size)` via GOT `0x1fe30` at `0x40e8..0x40ec`, before
field packing. The pack-into caller reaches it at `0x4430`. The native `I`
table entry at `0x1f868` has size/alignment 4 and pack routine `0x7740`, whose
successful store at `0x77c0` is `str w2, [x20]`. The final scalar store is not
evidence that the preceding destination clear did not happen.

A RAM-only probe on that exact board interpreter observed the four destination
bytes already zero inside an integer's `__index__` conversion. An invalid
unsigned value also left those four bytes zero, while neighbors were intact.
No MMIO was used by this probe. See
`artifacts/logs/a733-cpython-pack-into-ram-audit-20261018.log` and
`artifacts/logs/a733-board-cpython-struct-20261018.disasm`.

Thus `struct.pack_into('<I', mapped_register, ...)` was not a selector-only
update. At the recorded initial register word, its preclear also removes
USB2 reset release (bit 4), USB bus gates (bits 16/17), and alternate PIPE
selection (bit 20), as well as UTMI selection where set. The expected software
write path includes `00130010 -> 00000000 -> 00330010 -> 00000000 -> 00130010`.
Intermediate MMIO readbacks and physical pulse durations were **not captured**.
Do not repeat Python buffer-packing writes to MMIO.

This corrects the minimal-intervention interpretation in the earlier handoff
archive; original UART/data logs are preserved. Earlier successful reads stay
valid, but their helpers' use of this API cannot establish bit-21-only
semantics. This finding alone does not identify which extra transition is
necessary or provide an automatic kernel fix.

## Controlled native reproduction preparation

Isolated source commit `b339575a3f3dc49b5fa9218b5d2dce8faf1a3a35` adds an
explicit known-field C preclear reproduction, not maintained kernel behavior.
Its 125 real-C ASan/UBSan mock cases cover field preservation and restoration
at every injected readback failure. The arm64 build and qualified userspace
checkpatch pass. Executable SHA256:
`aef4b095e96d8e8a64ec976bb50c934620608ffe818ea01b4cb0c1b025978a56`.
Disassembly confirms `dmb sy; str w1; dmb sy; ldr w0`.

The seven-patch lab export is
`artifacts/experiments/a733-utmi-preclear-lab-stack-20261018/`, replayed exactly
from paired-clock base `fc24338c61f5e1c9e15a4c6fbb717e7ec796c44a`.
Original four- and five-patch exports and the sealed hardware bundle are
preserved. No runtime kernel change was integrated or promoted.

Recovery from the first comparison restored owned fields and zero functional
clock votes, then rebooted into rollback. An initial rollback verifier wrongly
expected normal legacy bindings; rollback intentionally suppresses
`a733-usb-host.service` via its kernel-command-line condition. The corrected
verifier confirmed all payload/module hashes, cleared guard and intentionally
unbound USB, then rebooted normally. Boot
`526cd823-2fcc-45fc-b996-2cc5df7a4699` passed the full normal baseline check
including all four legacy bindings. SSH exit 255 during the requested reboots
was followed by UART/SSH boot verification, not treated as standalone proof.

A fresh guarded namespace `/root/a733-utmi-preclear-20261018` was subsequently
staged for one explicit C preclear as the **first** manual intervention.
That comparison's result is not established by preparation or compilation.
