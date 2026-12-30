# Contributing to the A733 / Orange Pi 4 Pro port

Thanks for your interest. This repository is the reviewable source for the
Allwinner A733 (sun60iw2) mainline port. Contributions are accepted under the
repository license, GPL-2.0-or-later (see [`LICENSE`](LICENSE)).

## Read this first

- [`AGENTS.md`](AGENTS.md) — repository rules, generated-source discipline, and
  evidence requirements. It applies to human contributors as well as agents.
- [`docs/README.md`](docs/README.md) — documentation contract and reading order.
- [`docs/guides/continuation.md`](docs/guides/continuation.md) — how to set up
  a fresh machine: clones, toolchain, kernel reconstruction, board access,
  and the untracked `artifacts/` evidence tree.
- [`docs/guides/building.md`](docs/guides/building.md) — rebuilding the exact
  7.4 integration tree from the tracked patch export.

## Branches

The GitHub default branch is **`wip/a733-powervr-offline`**. The newest work is
on **`cleanup/a733-v7.4`**, which is ahead of the default branch and has not
been merged into it; start there. `main` is an older integration line. Start
with the [README](README.md) for the current state. Fork, branch off
`cleanup/a733-v7.4`, and target your pull request at it:

```bash
git clone https://github.com/GrecAndrei/sun60iw2-upstream.git
cd sun60iw2-upstream
git checkout cleanup/a733-v7.4
git checkout -b your-topic-branch
```

## Generated source

Never hand-edit a file marked `GENERATED FILE`.

- Clock drivers: edit `generators/data/`, run `generators/generate_ccu.py`.
- AIC8800: edit `generators/templates/aic8800/` or its JSON file, run
  `scripts/generate-aic8800-upstream.sh`, review `drivers/` and
  `generated/aic8800/` output.

Commit generator input and regenerated output together. See
[`docs/development.md`](docs/development.md).

## Validation before opening a PR

Run from the repository root:

```bash
python3 scripts/check-repository-layout.py
python3 scripts/validate-factory.py
python3 scripts/refresh-documentation.py
python3 scripts/refresh-documentation.py --check
python3 scripts/test-a733-readiness.py
```

Run the build/kernel checks relevant to your change (see
`scripts/README.md` for the catalog and safety levels). A successful compile
is not hardware validation: if you claim hardware behaviour, your PR must
include the exact Image/DTB SHA-256, the commands run, and a captured UART
log. If you did not test on hardware, say so explicitly in the PR template.

No board? You can still run the static tier (layout/factory/readiness
checks, hermetic regressions, patch replay, skeleton compiles). With an
Orange Pi 4 Pro you can run the full hardware tiers using the downloadable
proven/sealed boot kit in the `hw-test-kit-20261212` release — see
[`docs/guides/hardware-testing.md`](docs/guides/hardware-testing.md) for
equipment, the vendor-image bootstrap, control boot, candidate trial, and
rollback procedure.

## Kernel changes

The integration kernel trees under `kernels/` are shallow local checkouts with
no writable remote, so kernel branches cannot be pushed directly. Reproduce
useful work in this source repository first, regenerate the tracked export
with `scripts/export-a733-patch-series.py`, and verify replay with
`scripts/check-a733-patch-series.py`. The `patches/wip/` exports are
reconstruction aids, not a submission-ready upstream series — do not present
them as one. See [`docs/guides/building.md`](docs/guides/building.md) and
[`patches/README.md`](patches/README.md).

## Vendor material

Reverse engineering the exact proven-working vendor image is the primary
evidence for vendor behaviour; vendor source trees under the workspace
`references/` directory are secondary and may not match the shipped image.
Do not copy BSP code, BSP-only APIs, or vendor logging/framework layers into
this repository. Cross-check source-derived claims against binary or runtime
evidence and record hashes/addresses. See
[`docs/guides/reverse-engineering.md`](docs/guides/reverse-engineering.md).

## Hard rules

- Do not commit firmware binaries, build outputs (`Image`, `*.ko`, DTBs),
  workspace `artifacts/`, private keys, passwords, or host-specific absolute
  paths such as home-directory paths.
- Do not move build output into the source repository; it belongs under the
  workspace `artifacts/` directory.
- Keep DTS, binding, generator, and patch changes reviewable and separate
  from temporary debug instrumentation.
- Use Linux subsystem-prefixed commit subjects, e.g.
  `arm64: add A733 MMC support` or `porting: refresh AIC8800 skeleton`, and
  explain the hardware reason for the change.

## Pull requests

Fill in every section of the PR template, including hardware tested (or
explicitly not tested), exact payload hashes for any hardware claim,
commands run, and outstanding limitations. PRs that change generated output
must show the generator input change in the same PR.
