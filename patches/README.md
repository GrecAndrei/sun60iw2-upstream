# Patch inventory

There is currently **no reproducible active Linux patch series** in this
repository. The authoritative integration reference is
`../../../kernels/a733-v7.4/` on branch `feature/a733-v7.4`, the board default.
The 7.2.9 tree and the 7.1.3 tree with its captured boot bundles are fallbacks. The migration checkpoint is not a submission-ready series.

## Layout

- `archive/linux-v7.0/` — historical six-patch Linux v7.0 series. It is kept
  for provenance only; patch 0001 has malformed hunk counts and the sequence
  must not be applied to Linux v7.1.3.
- `archive/superseded/` — drafts that upstream has since fixed on its own.
  `serial-8250_dw-fractional-divisor-idle.patch` is covered by tty-next commit
  `89b74afc167a` (James Hilliard, tagged for stable); do not submit it.
- `wip/` — standalone drafts and the maintained candidate below; not active
  or submission-ready. Their presence alone is not build or boot evidence.

## Maintained WIP exports

`wip/linux-v7.4/` contains the subsystem-split `git format-patch` files, an
ordered `series`, and base/tip/tree/hash manifest. Platform drafts are under
`boot/`; AIC8800 drafts remain separate under `aic8800/`; the final development
configuration patch depends on both. Clean `git am` replay of the complete
sequence reconstructs the exact committed integration tree. `wip/linux-v7.2.9/`
is the same kind of export for the fallback tree. Replay and build evidence is
under workspace `artifacts/patch-series/`.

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
