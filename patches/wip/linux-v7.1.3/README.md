# Linux v7.1.3 fallback WIP export

Ordered `git format-patch --base=v7.1.3` export of the hardware-proven
`debug/a733-v7.1.3` branch. This is a reconstruction aid for the preserved
fallback tree, not an active or submission-ready upstream series.

- Base tag: `v7.1.3`
- Base commit: `113be0295f4f632d61f4e9c93322f70e2365f54d`
- Integration tip: `92c4720ef`
- Expected tree: `04451c8a1585365a316d60da6304d3f3d3830c4f`
- Patches: 18, applied in filename order

Rebuild from a Linux checkout that resolves the `v7.1.3` tag:

```bash
git -C kernels/mainline-v7 worktree add ../a733-v7.1.3 v7.1.3
git -C kernels/a733-v7.1.3 am \
    ../../projects/sun60iw2-upstream/patches/wip/linux-v7.1.3/00*.patch
git -C kernels/a733-v7.1.3 rev-parse 'HEAD^{tree}'
```

The resulting tree must match the expected tree above. Host-specific absolute
paths in two source comments were rewritten to workspace-relative paths before
export; the final tree is unchanged. Source reconstruction does not reproduce
the tested binaries; the proven Image/DTB/module boot bundles remain under
workspace `artifacts/`.

Verify patch integrity with `sha256sum -c SHA256SUMS`.
