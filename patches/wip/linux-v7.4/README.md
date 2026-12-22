# Linux 7.4 maintained WIP integration series

Exported by `scripts/export-a733-patch-series.py`; do not hand-edit patches.
Base: `87b69755cfd30f028f8f8822a7f1ea88036f7d88` (`v7.4`). Integration tip: `607a033d70f84bb30f9f01bae8b18ff79810f58c`.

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
