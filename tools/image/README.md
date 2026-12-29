# A ready system for the Orange Pi 4 Pro

For the **Orange Pi 4 Pro, board version V1.3.2 (printed on the board), 8 GB LPDDR5**.

**Do not use it on any other board, version or RAM size.** The first stage sets supply voltages and RAM timings
that were only checked on this one; wrong values can damage hardware.

One image holds everything: the open first stage, TF-A, U-Boot with the setup screen, Linux 7.4 with the drivers
of this repository, Arch Linux ARM, the PowerVR desktop on HDMI, Wi-Fi, Bluetooth and the tools. No vendor boot
code. The boot ROM stays closed, and so does the firmware of the Wi-Fi chip and the GPU. The NPU's closed
software is not included.

## Put it on a card

You need a card of 16 GB or more. Everything on it is erased.

```bash
sudo ./flash.sh a733-orangepi4pro-8gb.img.xz /dev/sdX
```

A program such as balenaEtcher does the same. **Use an SD card:** the boot ROM cannot start from a USB stick.

Put it in, connect HDMI and a keyboard, switch on. The first start grows the file system and asks for two
passwords; there are no preset ones, and SSH is off (`systemctl enable --now sshd` turns it on).
Wi-Fi: `nmtui`.

## The setup screen

Press Esc when "Press Esc for setup" shows. No USB keyboard: the Network page can take keys over Ethernet.

From Linux, the same settings:

```bash
a733-setup list
sudo a733-setup set cpu_bug_mitigations=off    # at the next start
```

**Secure Boot:** `sudo a733-secureboot keys`, `sudo a733-secureboot sign`, then in the setup screen Security,
"Enroll keys from the card", Secure Boot on. Sign again after every new kernel. It stops foreign or changed EFI
files. It is not a chain of trust: the boot ROM checks nothing, and whoever can write the card can replace
U-Boot. There is no TPM on the board.

## Other commands

| Command | Does |
|---|---|
| `a733-gpu PROGRAM` | run a program on the GPU |
| `a733-play FILE` | hardware video playback to HDMI |
| `a733-screen` | share the screen over the network, see [`../screen/`](../screen/README.md) |
| `a733-led`, `a733-riscv` | the LED, the small RISC-V core |

## Not tested yet

The image has not been booted on a board. Its first stage matches the one that was tested, and U-Boot, BL31 and
the kernel come from the same sources. One thing waits: the setup screen's full RAM test needs the patch in
[`bootloader/patches/first-stage/untested/`](../../bootloader/patches/first-stage/untested/), which is left out.

## Build it yourself

On an x86-64 Arch Linux computer, about 30 GB free:

```bash
sudo pacman -S --needed base-devel git aarch64-linux-gnu-gcc clang lld llvm libclc spirv-llvm-translator \
    spirv-tools glslang meson ninja python-mako python-yaml python-packaging python-setuptools wayland wayland-protocols \
    swig dtc uboot-tools bc arch-install-scripts qemu-user-static qemu-user-static-binfmt
./build.sh      # results in ../../build/out, or set A733_WORK
```

| Script | Makes |
|---|---|
| `build-firmware.sh` | `firmware.bin`: first stage, TF-A, U-Boot |
| `build-kernel.sh` | kernel, modules, device tree, RISC-V firmware |
| `build-rootfs.sh` | the system (sudo); calls `build-mesa.sh` |
| `make-image.sh` | the image and its checksums (sudo) |
