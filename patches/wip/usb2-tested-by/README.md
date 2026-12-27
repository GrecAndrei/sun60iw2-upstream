# Test report for the A733 USB 2.0 series

Reply to patch 5 of Alastair D'Silva's "Enable USB 2.0 host" series (v4, 21 December 2026),
which we tested on 28 December 2026. `reply.txt` is the text, `send.sh` sends it; only the
owner runs it.

- Kernel: next-20261218 (`1c7085b7b1c1`) plus 17 patches, `51361c43e378` in the local
  worktree `artifacts/worktrees/next-usb`. Image SHA-256
  `98ee0459cc68fe095fb921c5d34cd2b20d6758745b7519abe58d95f32bed5d0e`, DTB
  `3b1ddc34b28744a2341b43fe5490a29f5a48e109ac9c634a57f8252399bef0a3`.
- Started once from the U-Boot prompt with its own initramfs. The SD card was not mounted.
- Serial log: `artifacts/upstream-review/usb2-v4/uart-test-1.log`, SHA-256
  `6d00c68f191d9590be848a41163ef375caf026876ad623af69b49a35936ba136`.
- All supplies were already inside the limits of that board file, so nothing was changed.

The author said on 21 December 2026 that v5 will use the generic bindings and drop the driver
patches (2 and 3), after 7.5-rc1. The mail offers to test it.
