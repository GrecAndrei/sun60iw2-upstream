# A733 crypto engine in-kernel test

`cetest.c` is an out-of-tree module that cross-checks the `sun60i-ce` AES-ECB,
AES-CBC, AES-CTR, AES-XTS, AES-GCM and DES/3DES and SM4 (ECB, CBC) algorithms, the MD5/SHA-1/SHA-2 hashes and
`hmac(<engine hash>)`, against the software
implementations inside the kernel. It is needed because AF_ALG only exposes algorithms that are
synchronous and do not allocate memory, so the asynchronous engine is not
reachable from userspace.

Build against the integration tree, with the same release string as the
running kernel, then load on the board:

    make -C ../../kernels/a733-v7.2.9 ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- \
        LOCALVERSION="$LOCALVERSION" M=$PWD/tools/a733-ce-test modules
    insmod cetest.ko [threads=4 iters=150 align=0|1]
    insmod cetest.ko hash=0|1|2  # 1 = AES then hashes (default), 2 = hashes only; hiters=N
    insmod cetest.ko ctr=0 xts=0  # skip the CTR / XTS sections
    insmod cetest.ko sm4ctr=2     # only the ctr(sm4) section (sm4ctr=0 skips it)
    insmod cetest.ko probe=1     # two-entry split sweep (hardware quirk map)

Results are printed to the kernel log as `cetest: RESULT cases=N fails=M`.
`align=1` chunks scatterlists on 16-byte boundaries. The hash section also
moves partial states between the engine and the software shash in both
directions (the standard export format) and compares the core state. Run only on the
designated development board.

The kernel's own `selftest : passed` in `/proc/crypto` is only meaningful when
`CONFIG_CRYPTO_SELFTESTS` is enabled (look for `alg: full crypto tests enabled`
in the boot log); without it no vectors run. `trngtest.py` checks `/dev/hwrng`
statistics and can run alongside `cetest` as a concurrency load.

`lab/` holds the lab-only raw-task interface used to map the asymmetric unit,
PRNG and DRBG; see `lab/README.md`.
