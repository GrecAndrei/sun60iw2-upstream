<!--
Thanks for contributing to the A733 / Orange Pi 4 Pro port.
Keep the default branch (wip/a733-powervr-offline) as target unless told otherwise.
Delete sections that genuinely do not apply, but say so explicitly.
-->

## Summary

<!-- What changes, and why? Subsystem-prefixed subject, hardware reason. -->

## Type of change

- [ ] Source / driver / DTS / binding
- [ ] Generator input or template (+ regenerated output)
- [ ] Kernel patch export (`patches/wip/`)
- [ ] Scripts / tooling
- [ ] Documentation only

## Hardware tested

<!-- Be exact. A successful compile is NOT hardware validation. -->

- Board: <!-- e.g. Orange Pi 4 Pro, revision -->
- Image SHA-256: <!-- omit only if not tested -->
- DTB SHA-256: <!-- omit only if not tested -->
- Kernel release / vermagic: <!-- if modules are involved -->
- UART log: <!-- link or attach; required for any boot/runtime claim -->
- Result: <!-- what was observed; include failures/limitations, do not overclaim -->

Not tested on hardware (static/docs-only change): <!-- state explicitly if true -->

## Validation commands run

<!-- Paste commands and results; see CONTRIBUTING.md. Check what you ran. -->

- [ ] `python3 scripts/check-repository-layout.py`
- [ ] `python3 scripts/validate-factory.py`
- [ ] `python3 scripts/refresh-documentation.py` + `--check`
- [ ] `python3 scripts/test-a733-readiness.py`
- [ ] Relevant build / kernel replay checks: <!-- list them -->

## Generated files

- [ ] No generated files changed, or
- [ ] Generator input/template changed and output regenerated in this PR (no hand-edits to `GENERATED FILE` output)

## Limitations / follow-up

<!-- Known gaps, untested paths, regressions, follow-up work. "None" is a valid answer only if true. -->

## Checklist

- [ ] No firmware binaries, build outputs, `artifacts/`, keys, passwords, or host-specific absolute paths included
- [ ] No vendor BSP code/APIs copied in; vendor claims cross-checked against the shipped image
- [ ] Kernel changes reproduced in this repo and export regenerated/replay-verified, or N/A
