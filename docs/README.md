# Documentation contract

The documentation is intentionally split between durable process guidance and
live, generated evidence.

| Document | Purpose | Update mechanism |
|---|---|---|
| [`status.md`](status.md) | Git state, source/integration file parity, defconfig capabilities, build artifacts, DTS declarations, and validation results. | `python3 scripts/refresh-documentation.py` |
| [`architecture.md`](architecture.md) | Source ownership and generation boundaries. | Update when structure changes. |
| [`hardware.md`](hardware.md) | Current DTS declarations (PMIC, MMC, OPP, thermal) and tree roles. | Update with DTS ownership changes. |
| [`development.md`](development.md) | Editing, generation, and validation rules. | Update with workflow changes. |
| [`aic8800.md`](aic8800.md) | AIC8800 generator workflow, implemented features, and Orange Pi 4 Pro hardware boundary. | Update when driver capability or board evidence changes. |
| [`guides/`](guides) | Build, test, patch, and workspace workflow. | Update with script behavior. |
| [`guides/workspace.md`](guides/workspace.md) | Authority boundaries between source, kernels, references, artifacts, and archives. | Update when workspace ownership changes. |
| [`guides/hardware-testing.md`](guides/hardware-testing.md) | Hardware test tiers for people with an Orange Pi 4 Pro: downloadable proven/sealed boot kit, vendor-image bootstrap, control boot, candidate trial, and rollback evidence. | Update when the test-kit release, payload hashes, or tier procedure changes. |
| [`guides/continuation.md`](guides/continuation.md) | Rebuild the workspace, kernel trees, board access, and untracked artifacts on another machine. | Update when repository remotes, exports, or handoff state change. |
| [`guides/reverse-engineering.md`](guides/reverse-engineering.md) | Shipping-image evidence hierarchy, provenance, and reproduced binary findings. | Update when the reference image or reverse-engineered hardware evidence changes. |
| [`guides/bootloader.md`](guides/bootloader.md) | Legacy U-Boot packaging, guarded flash, and UART acceptance procedure. | Update with bootloader script or layout changes. |
| [`guides/wifi-sdio-bringup.md`](guides/wifi-sdio-bringup.md) | Evidence-led A733 SDIO Wi-Fi validation ladder (enum → station → monitor → inject). | Update with each validated state transition. |
| [`guides/thermals.md`](guides/thermals.md) | CPU OPP / thermal cooling wiring, Kconfig, and board check. | Update when trips, supplies, or OPP policy change. |

Refresh the live report after source, generator, DTS, or integration changes:

```bash
python3 scripts/check-repository-layout.py
python3 scripts/refresh-documentation.py
python3 scripts/refresh-documentation.py --check
```

`docs/archive/` and the workspace-level `archive/` retain old material for
comparison. They are explicitly non-authoritative and must not be cited as
current status or operating instructions.

The workspace layout is documented in
[`guides/workspace.md`](guides/workspace.md): source and wiki live in `projects/`,
kernel worktrees in `kernels/`, and comparison inputs in `references/`.
