# A733 crypto engine raw-task lab

Lab-only tooling used to measure the engine paths that the `sun60i-ce` driver
does not use: the asymmetric unit (RSA/ECC), the PRNG and the DRBG. Results are
in [the 2026-12-18 record](../../../docs/archive/2026-12-18-crypto-asym-prng-spec.md).
None of this belongs in the driver; never commit the hook into the
integration tree.

| File | Purpose |
|---|---|
| `sun60i-ce-lab.c` | Debugfs node `/sys/kernel/debug/sun60i-ce-lab/raw`: runs one caller-built task descriptor whose addresses all point into eight driver-owned 16 KiB DMA-coherent slots, under the driver lock. `prefill & 0x100` resets the engine just before the task. |
| `lab-hook.patch` | Three-line hook that `#include`s the lab file into `sun60i-ce.c` and calls `lab_init()`/`lab_exit()`. |
| `celab.py` | Userspace client (`run()`, `selftest()` = FIPS-197 AES-128 through the raw path). |
| `ecc.py` | Textbook affine P-192/P-256/P-384 oracle. |
| `asymspec.py` | Consolidated PASS/FAIL checks with negative controls (the evidence run). |
| `ecdsa-order-search.py` | Tries every operand order for ECC op 6 (all 5,040 permutations of seven operands after `p`) and validates outputs with an independent ECDSA verifier. |
| `eccsm2spec.py` | ECC ops 4–7 (EC ElGamal, ECDSA sign/verify) and SM2 ops 0–4 against independent oracles, with forgery/wrong-key controls and the measured hazards as checks. |
| `prngspec.py` | PRNG model check (state + 15-bit LFSR mask): predicts random multi-task sequences byte for byte, with three negative-control models; `--scan` checks all 32768 reload offsets. |
| `drbg-grid.py` | 144-configuration DRBG (method 3) grid. |
| `drbg-vendor-layout.py` | 320-configuration DRBG grid using the four-source layout of the vendor tree. |

Build (integration tree at the running kernel's commit, same release string):

    cd ../../kernels/a733-v7.2.9
    cp <repo>/tools/a733-ce-test/lab/sun60i-ce-lab.c drivers/crypto/allwinner/sun60i-ce/
    git apply <repo>/tools/a733-ce-test/lab/lab-hook.patch
    make ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- LOCALVERSION=... \
        M=drivers/crypto/allwinner/sun60i-ce modules
    git checkout drivers/crypto/allwinner/sun60i-ce/sun60i-ce.c
    rm drivers/crypto/allwinner/sun60i-ce/sun60i-ce-lab.c

On the board (designated development board only), with the scripts in one
directory:

    rmmod sun60i_ce; insmod sun60i-ce.ko   # the lab build
    python3 asymspec.py [trials]           # ends with "RESULT fails=N"
    rmmod sun60i_ce; modprobe sun60i_ce    # back to the installed driver

The node accepts arbitrary descriptors: invalid asymmetric inputs can hang the
unit until the driver's timeout resets it. An asymmetric task's destination
must be exactly the op's output size; a longer one stalls even a valid task.
Killing the local ssh session does not stop a board-side script: check
`pgrep -af python3` on the board before a new probe, or results get mixed. Let the kernel crypto self-tests
finish (about 25 s after insmod) before you start probing.
