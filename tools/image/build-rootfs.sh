#!/usr/bin/env bash
# The system: Arch Linux ARM, our kernel, graphics, tools and settings. Run with sudo.
. "$(dirname "$0")/common.sh"
[ "$(id -u)" = 0 ] || die "run with sudo (it unpacks a system with its owners and runs pacman in it)"
# Run in private mount and process namespaces: whatever is mounted or started
# below is gone when this script ends, however it ends, and the rest of the
# computer never sees it.
if [ "${A733_PRIVATE:-}" != 1 ]; then
	# looked at here: the fresh /proc below does not show it
	[ -e /proc/sys/fs/binfmt_misc/qemu-aarch64 ] || die "install qemu-user-static and its binfmt rules"
	exec unshare --mount --pid --fork --kill-child --mount-proc --propagation private \
		env A733_PRIVATE=1 "$(realpath "$0")" "$@"
fi
need bsdtar gpg curl git arch-chroot aarch64-linux-gnu-gcc wayland-scanner
[ -s "$OUT/kernel/release" ] || die "run build-kernel.sh first"
R=$WORK/rootfs
T=$WORK/dl/rootfs.tar.gz

# A chroot holds this computer's own /dev, /run and EFI variables while it is
# mounted. Deleting such a tree deletes those, so never delete one with anything
# mounted in it (an interrupted run can leave mounts behind).
remove_tree() {
	local dir
	dir=$(realpath -m "$1")
	if awk -v d="$dir" '$2 == d || index($2, d "/") == 1 { found = 1 }
	                    END { exit !found }' /proc/self/mounts; then
		die "something is still mounted in $dir: unmount it (umount -R $dir) and run again"
	fi
	rm -rf --one-file-system "$dir"
}

say "Arch Linux ARM base system, signature checked"
fetch "$ROOTFS_URL" "$T"
fetch "$ROOTFS_URL.sig" "$T.sig"
export GNUPGHOME=$WORK/gpg
mkdir -p -m 700 "$GNUPGHOME"
gpg -q --keyserver keyserver.ubuntu.com --recv-keys "$ROOTFS_KEY"
gpg --verify "$T.sig" "$T"
# The downloads of the packages take long: a finished set is kept and used again.
# Delete $WORK/rootfs-base to start from a fresh system.
B=$WORK/rootfs-base
if [ ! -e "$B/.a733-base" ]; then
	remove_tree "$B"
	mkdir -p "$B"
	bsdtar -xpf "$T" -C "$B"
	# arch-chroot wants a mount point
	mount --bind "$B" "$B"
	trap 'umount -R "$B"' EXIT
	arch-chroot "$B" pacman-key --init
	arch-chroot "$B" pacman-key --populate archlinuxarm
	# our kernel replaces the distribution's
	arch-chroot "$B" pacman -Rdd --noconfirm linux-aarch64
	sed -i 's/^#\?IgnorePkg.*/IgnorePkg = linux-aarch64/' "$B/etc/pacman.conf"
	umount -R "$B"
	trap - EXIT
	touch "$B/.a733-base"
fi
# again whenever the package list has changed
WANT=$(sha256sum <"$HERE/packages")
if [ "$(cat "$B/.a733-done" 2>/dev/null)" != "$WANT" ]; then
	say "packages"
	mount --bind "$B" "$B"
	trap 'umount -R "$B"' EXIT
	arch-chroot "$B" pacman -Syu --disable-sandbox --noconfirm --needed $(cat "$HERE/packages")
	umount -R "$B"
	trap - EXIT
	echo "$WANT" >"$B/.a733-done"
fi
remove_tree "$R"
cp -a "$B" "$R"
rm "$R/.a733-base" "$R/.a733-done"
mount --bind "$R" "$R"
trap 'umount -R "$R"' EXIT
in_root() { arch-chroot "$R" "$@"; }

say "kernel"
K=$(cat "$OUT/kernel/release")
rm -rf "$R"/boot/*
mkdir -p "$R/boot/dtb/allwinner" "$R/usr/lib/modules"
cp -r "$OUT/kernel/root/lib/modules/$K" "$R/usr/lib/modules/"
rm -f "$R/usr/lib/modules/$K/build"
in_root depmod "$K"
cp "$OUT/kernel/Image" "$R/boot/"
cp "$OUT/kernel/sun60i-a733-orangepi-4-pro.dtb" "$R/boot/dtb/allwinner/"
mkimage -q -A arm64 -T script -C none -d "$HERE/boot.cmd" "$R/boot/boot.scr"
cp "$HERE/boot.cmd" "$R/boot/"

say "device firmware (Wi-Fi, Bluetooth, GPU, RISC-V core)"
F=$WORK/src/linux-firmware
if [ ! -d "$F" ]; then
	# only the folders that are needed: the whole repository is large
	git clone -q --depth 1 --filter=blob:none --sparse --branch "$FIRMWARE_TAG" "$FIRMWARE_URL" "$F.part"
	git -C "$F.part" sparse-checkout set aic LICENSES
	mv "$F.part" "$F"
fi
mkdir -p "$R/usr/lib/firmware/powervr" "$R/usr/lib/firmware/aic"
cp -r "$F"/aic/aic8800d80 "$F"/aic/aic8800d80n "$R/usr/lib/firmware/aic/"
cp "$F"/LICENSES/LICENSE.aic "$R/usr/lib/firmware/aic/"
cp "$F"/LICENSES/LICENSE.powervr "$R/usr/lib/firmware/powervr/"
G=$WORK/src/powervr-firmware
if [ ! -d "$G" ]; then
	git init -q "$G"
	git -C "$G" fetch -q --depth 1 "$PVRFW_URL" "$PVRFW_COMMIT"
	git -C "$G" checkout -q FETCH_HEAD
fi
cp "$G"/powervr/rogue_36.56.104.183_v1.fw "$R/usr/lib/firmware/powervr/"
(cd "$R/usr/lib/firmware" && sha256sum -c "$HERE/firmware.sha256")
cp "$OUT/e902/a733-e902.elf" "$R/usr/lib/firmware/"

say "graphics driver"
# the headers it is built against stay out of the image
S=$WORK/sysroot
umount -R "$R"
trap - EXIT
remove_tree "$S"
cp -a "$R" "$S"
mount --bind "$S" "$S"
trap 'umount -R "$S"' EXIT
arch-chroot "$S" pacman -Sy --disable-sandbox --noconfirm --needed base-devel libdrm wayland wayland-protocols expat zlib zstd
umount -R "$S"
mount --bind "$R" "$R"
trap 'umount -R "$R"' EXIT
BUILDER=${SUDO_USER:-root}
mkdir -p "$WORK/mesa" "$OUT/mesa" && chown -R "$BUILDER" "$WORK/mesa" "$OUT/mesa" "$WORK/dl"
sudo -u "$BUILDER" A733_WORK="$WORK" "$HERE/build-mesa.sh" "$S"
cp -r "$OUT/mesa/opt/mesa-a733" "$R/opt/"
rm -rf "$R/opt/mesa-a733/include"

say "screen sharing"
mkdir -p "$WORK/screen" && chown "$BUILDER" "$WORK/screen"
sudo -u "$BUILDER" env SYSROOT="$S" sh -c 'cd "$1" && for p in wlr-screencopy-unstable-v1 linux-dmabuf-v1; do
	wayland-scanner client-header $p.xml "$2/$p.h"; wayland-scanner private-code $p.xml "$2/$p.c"; done
	aarch64-linux-gnu-gcc --sysroot="$SYSROOT" -isystem "$SYSROOT/usr/include" -B"$SYSROOT/usr/lib" \
		-L"$SYSROOT/usr/lib" -O2 -I"$2" -o "$2/a733-cast" a733-cast.c "$2"/*-v1.c -lwayland-client' \
	_ "$REPO/tools/screen" "$WORK/screen"
install -m 755 "$WORK/screen/a733-cast" "$REPO/tools/screen/a733-screen" "$R/usr/local/bin/"

say "tools and settings"
cp -r "$HERE/overlay/." "$R/"
install -m 755 "$REPO/tools/a733-ctl/a733-led" "$REPO/tools/a733-ctl/a733-riscv" "$R/usr/local/sbin/"
install -D -m 644 "$REPO/tools/a733-ctl/a733_ctl.py" "$R/usr/local/lib/a733/a733_ctl.py"
chown -R root:root "$R/etc" "$R/usr/local" "$R/opt"
in_root chown -R alarm:alarm /home/alarm
in_root usermod -aG video,audio,render,input,wheel alarm
echo '%wheel ALL=(ALL:ALL) ALL' >"$R/etc/sudoers.d/10-wheel"
chmod 440 "$R/etc/sudoers.d/10-wheel"
# nothing is reachable over the network, and nobody can log in, until a password is chosen
in_root passwd -l root
in_root passwd -l alarm
in_root systemctl disable sshd.service systemd-networkd.service systemd-networkd-wait-online.service
in_root systemctl enable a733-firstboot.service a733-desktop.service NetworkManager.service bluetooth.service
echo orangepi4pro > "$R/etc/hostname"
# every card gets its own keys and identity at its first start
rm -f "$R"/etc/ssh/ssh_host_* "$R/etc/machine-id"
touch "$R/etc/machine-id"
rm -rf "$R/etc/pacman.d/gnupg" "$R"/var/cache/pacman/pkg/*
