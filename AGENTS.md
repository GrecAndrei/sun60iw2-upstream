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
Pro upstream port. The workspace debug worktree is
`../../kernels/a733-debug/`; do not silently copy its changes into this
repository or describe them as integrated support.

### Patch-series boundary

There is no active reproducible Linux patch series. The historical Linux v7.0
artifacts are isolated under `patches/archive/linux-v7.0/`; `0001-*` has
malformed hunk counts. Standalone drafts live under `patches/wip/` and are not
evidence of a complete sequence. `scripts/apply-patches.sh` intentionally
refuses the old implicit application behavior.

The current migration/integration target is `../../kernels/a733-v7.2.9/` on
`debug/a733-v7.2.9`, based on the signed stable tag `v7.2.9`. The net port
checkpoint is `a77404314`; host checks do not establish hardware success.
Preserve `../../kernels/a733-v7.1.3/` and its hashed, hardware-proven boot bundles
as fallback. The board remains on 7.1.3 until guarded 7.2.9 testing passes.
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

Work on a feature branch and do not push directly to `main`. Preserve existing
worktree changes unless the user explicitly asks to replace them.
