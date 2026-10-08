# Patch inventory

There is currently **no reproducible active Linux patch series** in this
repository. The authoritative integration reference is
`../../../kernels/a733-v7.2.9/` on branch `debug/a733-v7.2.9`, with hardware
validation pending. The 7.1.3 tree and captured boot bundles remain the proven
fallback. The migration checkpoint is not a submission-ready series.

## Layout

- `archive/linux-v7.0/` — historical six-patch Linux v7.0 series. It is kept
  for provenance only; patch 0001 has malformed hunk counts and the sequence
  must not be applied to Linux v7.1.3.
- `wip/` — standalone drafts and the maintained candidate below; not active
  or submission-ready. Their presence alone is not build or boot evidence.

## Maintained Linux 7.2.9 WIP export

`wip/linux-v7.2.9/` contains 16 subsystem-split `git format-patch` files, an
ordered `series`, and base/tip/tree/hash manifest. Platform drafts are under
`boot/`; AIC8800 drafts remain separate under `aic8800/`; the final development
configuration patch depends on both. Clean `git am` replay of the complete
sequence reconstructs the exact committed integration tree. The initial `a77404314` export passed a fresh full Image/DTB/modules and
AIC8800 build. The RTC YAML indentation fix at `27276740a` has been exported;
its separate clean replay/build also passed Image/DTB/modules and AIC8800
checks. The current validated candidate is sealed under workspace artifacts
`builds/a733-series-rtc-fixed-7.2.9/`. Hardware testing remains
pending. Evidence is under workspace `artifacts/patch-series/`.

Regenerate after committed integration changes with
`python3 scripts/export-a733-patch-series.py --replace`. The previous owned
export is archived under workspace artifacts. Validate with
`python3 scripts/check-a733-patch-series.py --build` in a managed job. Never
hand-edit exported patches or apply archived drafts as the current series.
This is still a bring-up integration export: subsystem splitting alone does
not establish upstream coding quality or independent intermediate builds.

`scripts/apply-patches.sh` is intentionally a guard command while no active
series exists. It lists the inventory and refuses the old implicit
"apply every patch" behavior.

## Creating a future active series

Only add `active/linux-vX.Y/` after all patches have been regenerated from a
clean checkout of that exact release and the complete sequence has passed:

1. `git am` from first patch to last on a clean tree.
2. A733 defconfig, Image, DTB, and module builds.
3. Repository/factory validation.
4. Exact Image/DTB hardware evidence for any runtime claim.

Keep source changes and generated outputs reviewable in this repository even
when a patch export is not yet available.
