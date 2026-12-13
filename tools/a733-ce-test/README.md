# A733 crypto engine in-kernel test

`cetest.c` is an out-of-tree module that cross-checks the `sun60i-ce` AES-ECB
and AES-CBC algorithms, and the MD5/SHA-1/SHA-2 hashes, against the software
implementations inside the kernel. It is needed because AF_ALG only exposes algorithms that are
synchronous and do not allocate memory, so the asynchronous engine is not
reachable from userspace.

Build against the integration tree, with the same release string as the
running kernel, then load on the board:

    make -C ../../kernels/a733-v7.2.9 ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- \
        LOCALVERSION="$LOCALVERSION" M=$PWD/tools/a733-ce-test modules
    insmod cetest.ko [threads=4 iters=150 align=0|1]
    insmod cetest.ko hash=0|1|2  # 1 = AES then hashes (default), 2 = hashes only; hiters=N
    insmod cetest.ko probe=1     # two-entry split sweep (hardware quirk map)

Results are printed to the kernel log as `cetest: RESULT cases=N fails=M`.
`align=1` chunks scatterlists on 16-byte boundaries. Run only on the
designated development board.
