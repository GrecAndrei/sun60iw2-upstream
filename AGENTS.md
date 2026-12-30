# Agent guide

## Autonomous development authorization

The owner grants all LLM/coding agents standing permission to investigate,
edit, generate, build, test, make local commits, use authorized UART/SSH access,
and perform guarded deployment, reboot, and shutdown tests on the designated
A733 development board without routine approval requests. Verify the actual
SD target (root UUID `6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf`), preserve backups
and matching rollback modules, and retain UART evidence. Stop only for genuine
ambiguity, out-of-scope actions, or physical/credential blockers. This does not
authorize unrelated targets, destructive disk/bootloader changes, secret
publication, or unsafe stress/DVFS experiments. Higher-priority instructions,
tool permissions, and all repository rules below still apply.

## Dependency installation

Install missing development tools and build/test dependencies autonomously;
do not report a missing executable as a blocker without attempting installation.
Use trusted package repositories and prefer isolated environments under workspace
`artifacts/` (for example, a Python venv); install system packages when necessary
and permitted. Retry validation and record versions. Ask only for genuine
credential, permission, network, or out-of-scope blockers, not routine approval.

## Scope

This repository is the reviewable source for the Allwinner A733 / Orange Pi 4
Pro upstream port. The workspace lab worktrees (`../../kernels/a733-v7.4-lab/`,
`../../kernels/a733-v7.2.9-usb3/`) are experimental; do not silently copy their
changes into this repository or describe them as integrated support.

### Patch-series boundary

There is no active upstream Linux patch series. The historical Linux v7.0
artifacts are isolated under `patches/archive/linux-v7.0/`; `0001-*` has
malformed hunk counts. Standalone drafts and the maintained candidate live
under `patches/wip/`. The `linux-v7.2.9/` export reconstructs the exact
integration source tree; consult its manifest for the pinned revisions and
patch count. Use its export and check scripts and preserve the separate AIC8800
drafts. `scripts/apply-patches.sh` intentionally
refuses the old implicit application behavior.

The current integration target and board default is `../../kernels/a733-v7.4/` on
`feature/a733-v7.4`, exported to `patches/wip/linux-v7.4/`; see
`docs/archive/2026-12-22-linux-7.4-default.md`. The board boots it through an open BL31
at EL2 with KVM; see `docs/archive/2026-12-22-open-bl31-kvm.md`.

The previous integration target is `../../kernels/a733-v7.2.9/` on
`debug/a733-v7.2.9`, based on the signed stable tag `v7.2.9`. The net port
checkpoint is `a77404314`; checkpoint `27276740a` corrects the RTC binding
syntax. Initial USB configuration checkpoint `2a3ab57b0` is host-only;
see `docs/archive/2026-10-09-usb-host-investigation.md` and the current export
manifest for later integration changes. Host checks alone do not establish hardware success.
Preserve `../../kernels/a733-v7.1.3/` and its hashed, hardware-proven boot bundles
as fallback. The recovery-tested clean-series 7.2.9 candidate and exact hashes
are recorded in `docs/archive/2026-10-08-linux-7.2.9-hardware-trial.md`.
The later USB host1 trial used the sealed integration build
`7.2.9-a733-usb-host-20261009T081554-00004-g4eb9482db71a`: USB hub/storage
transfers and watchdog/Wi-Fi checks passed, followed by guarded promotion.
See `docs/archive/2026-10-09-usb-host-investigation.md` for exact hashes,
persistence results and remaining PHY/host0 limitations. Subsequent rebuilds
do not inherit those results. Keep WIP patch exports distinct from an
active/submission-ready upstream series.
Use the new tree for integration builds. Create a future active series
only after regenerating the *entire* sequence from a clean target release and
verifying apply, build, and hardware evidence. Keep that work separate from
the AIC8800 skeleton.

## Generated-source rule

Never hand-edit a file marked `GENERATED FILE`.

- CCU and pinctrl: edit `generators/data/`, regenerate, then validate.
- AIC8800: edit `generators/data/aic8800-upstream.json`, run
  `scripts/generate-aic8800-upstream.sh`, and review both `drivers/` and
  `generated/aic8800/` outputs.

Commit source data and generated output together.

## Evidence, vendor, and upstream rules

The proven-working vendor image is the primary source of vendor-behavior
evidence. Prefer reverse engineering its exact DTB, kernel, modules, firmware,
bootloader, and runtime/register behavior. A vendor source tree is **not**
presumed to match that image or board and is not more authoritative than the
shipping binaries.

Use vendor source only as secondary explanatory material after cross-checking
it against image artifacts. Record artifact hashes plus function addresses,
register operations, or runtime captures for hardware claims. If source and
image disagree, follow the image evidence and document the discrepancy. See
`docs/guides/reverse-engineering.md`.

- The vendor tree remains reference-only. Do not copy BSP code, BSP-only APIs,
  or vendor logging/framework layers.
- Follow existing mainline sunxi patterns and Linux coding conventions.
- Keep the AIC8800 draft skeleton separate from the standalone boot-baseline
  patch series until it is independently reviewable.

## Required verification

After generator, DTS, binding, or patch-series changes run:

```bash
python3 scripts/check-repository-layout.py
python3 scripts/validate-factory.py
python3 scripts/refresh-documentation.py
python3 scripts/refresh-documentation.py --check
```

Factory failures are real state; do not retain or add documentation that says
validation passed while they exist. Hardware-success claims require an exact
Image/DTB and captured console evidence.

## Documentation

`docs/status.md` is generated from live workspace state. Keep permanent docs
limited to ownership and procedure, refresh the generated report after relevant
changes, and move superseded material to `docs/archive/` rather than leaving it
in active guidance.

## Git

Proactively make local Git commits at coherent, validated checkpoints without
waiting for the owner to ask. Use focused subsystem-prefixed subjects; separate
source/generated changes, patch exports, evidence docs, and temporary debugging.
Stage only work you own, preserve unrelated changes, and never commit secrets or
large local artifacts. Do not conceal failed validation; record genuine limits.
Keep the maintained WIP `.patch` exports synchronized with integration changes,
record their exact base/tip, and verify clean application before claiming they
are reproducible. Do not label a series active without required hardware evidence.
Commit from the relevant worktree, not the workspace root. Work on a feature
branch; never push unless explicitly requested.
