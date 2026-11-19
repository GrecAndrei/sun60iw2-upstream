# Linux 7.2.9 maintained WIP integration series

Exported by `scripts/export-a733-patch-series.py`; do not hand-edit patches.
Base: `5fce161649b4d779d1b76d9fcd52dc77779774b8` (`v7.2.9`). Integration tip: `11a1a6836c64218cc221777ab78dcd779ff22679`.

Apply paths in `series` order with `git am` to that exact clean base.
`boot/` is the platform draft; `aic8800/` remains a separate driver draft.
The final `integration/` config patch depends on both. Only the full
sequence is checked for final-tree equality; intermediate commits and
the boot-only subset have not been independently build-tested.

This is not an active or submission-ready upstream series. It retains
bring-up workarounds, inherited style issues, and unvalidated hardware
declarations. Generated files are preserved from the integration tip.
Host build success is not hardware evidence; preserve proven 7.1.3 fallback.

Regenerate after integration changes; `--replace` archives the old export
under workspace `artifacts/patch-series/`. Verify with the companion
`scripts/check-a733-patch-series.py`, then run its optional clean build.
