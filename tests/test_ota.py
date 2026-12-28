"""Trying a new kernel: installation, promotion and rollback"""

import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from common import DTB, RELEASE, ROOT, digest, executable, write_metadata


class CommitTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.boot = self.base / "boot"
        self.ota = self.boot / "a733-ota"
        self.bin = self.base / "bin"
        self.bin.mkdir()
        (self.boot / "dtb/allwinner").mkdir(parents=True)
        self.marker = self.base / "marker"
        self.marker.write_bytes(bytes.fromhex("a733025a") + b"\0" * 508)
        self.partition = self.base / "partition-start"
        self.partition.write_text("65536\n")
        self.events = self.base / "events"
        self.cmdline = self.base / "cmdline"
        self.cmdline.write_text("a733.ota_trial=1\n")
        self.modules = self.base / "modules" / RELEASE / "extra"
        self.modules.mkdir(parents=True)
        for name in ("core", "sdio"):
            (self.modules / f"aic8800_{name}.ko").write_bytes(name.encode())
        for kind in ("trial", "rollback"):
            directory = self.ota / kind
            directory.mkdir(parents=True)
            (directory / "Image").write_bytes(f"{kind}-kernel".encode())
            (directory / DTB).write_bytes(f"{kind}-dtb".encode())
            (directory / "SHA256SUMS").write_text("".join(
                f"{digest(directory / name)}  {name}\n" for name in ("Image", DTB)))
        manifest = f"trial_release={RELEASE}\n"
        for name in ("core", "sdio"):
            manifest += f"trial_{name}_sha256={digest(self.modules / f'aic8800_{name}.ko')}\n"
        (self.ota / "trial/manifest.txt").write_text(manifest)
        (self.ota / "pending").write_text("1")
        (self.boot / "Image").write_bytes(b"old-kernel")
        (self.boot / "dtb/allwinner" / DTB).write_bytes(b"old-dtb")
        # A copy of the script with the paths of the test in place of the board's
        source = (ROOT / "scripts/a733-ota-commit.sh").read_text()
        for old, new in (
                ("BOOT=/boot", f"BOOT={self.boot}"),
                ("MARKER_DEVICE=/dev/mmcblk0", f"MARKER_DEVICE={self.marker}"),
                ("MARKER_PARTITION=/sys/class/block/mmcblk0/mmcblk0p1/start",
                 f"MARKER_PARTITION={self.partition}"),
                ("/lib/modules/", f"{self.base}/modules/"),
                ("/dev/kmsg", f"{self.base}/kmsg")):
            self.assertIn(old, source)
            source = source.replace(old, new)
        self.script = self.base / "commit.sh"
        self.script.write_text(source)
        self.add_commands()
        # the health check gives up after 1 s, not the 150 s of the script
        self.env = {**os.environ, "PATH": str(self.bin) + ":" + os.environ["PATH"],
                    "A733_OTA_HEALTH_TIMEOUT": "1"}

    def add_commands(self):
        """Stand-ins for the programs that the script calls."""
        commands = {
            "cat": f'''
                if [ "$1" = /proc/cmdline ]; then set -- "{self.cmdline}"; fi
                exec /usr/bin/cat "$@"
            ''',
            "uname": f"echo {RELEASE}",
            "findmnt": 'echo "${TEST_ROOT_SOURCE:-/dev/mmcblk0p1}"',
            "wpa_cli": '[ "${TEST_UNHEALTHY:-0}" = 0 ] && echo wpa_state=COMPLETED',
            "ip": '''
                case "$*" in
                *addr*) echo "inet 192.0.2.2/24" ;;
                *) echo "default via 192.0.2.1 dev wlan0" ;;
                esac
            ''',
            # records which kernel and marker are on the card at that moment
            "sync": f'''
                image=$(sha256sum "{self.boot}/Image" | cut -d" " -f1)
                marker=$(od -An -tx1 -N4 "{self.marker}" | xargs)
                echo "sync:$image:$marker" >> "{self.events}"
                [ "${{TEST_FAIL_SYNC:-0}}" = 0 ]
            ''',
            # the marker file only has the one sector
            "dd": f'''
                echo marker-clear >> "{self.events}"
                for arg; do
                    shift
                    case "$arg" in seek=*) ;; *) set -- "$@" "$arg" ;; esac
                done
                exec /usr/bin/dd "$@"
            ''',
            "systemd-cat": "exec /usr/bin/cat > /dev/null",
            "sleep": "exit 0",
            "systemctl": f'echo "systemctl:$*" >> "{self.events}"',
            "reboot": f'echo "reboot:$*" >> "{self.events}"',
        }
        for name, script in commands.items():
            executable(self.bin / name, "#!/bin/sh\n" + script)

    def run_commit(self, **environment):
        return subprocess.run(["sh", str(self.script)], env={**self.env, **environment},
                              capture_output=True, text=True, timeout=10)

    def guarded(self):
        self.assertEqual(self.marker.read_bytes()[:4], bytes.fromhex("a733025a"))
        self.assertTrue((self.ota / "pending").exists())

    def test_trial_of_another_release_is_not_promoted(self):
        manifest = self.ota / "trial/manifest.txt"
        manifest.write_text(manifest.read_text().replace(RELEASE, "7.4.0-other"))
        self.assertNotEqual(self.run_commit().returncode, 0)
        self.guarded()
        self.assertEqual((self.boot / "Image").read_bytes(), b"old-kernel")

    def test_invalid_timeout_is_refused(self):
        for timeout in ("abc", "-1", "0", "151"):
            with self.subTest(timeout=timeout):
                result = self.run_commit(A733_OTA_HEALTH_TIMEOUT=timeout)
                self.assertNotEqual(result.returncode, 0)
                self.guarded()

    def test_promotion_syncs_pair_before_marker_clear(self):
        result = self.run_commit()
        self.assertEqual(result.returncode, 0, result.stderr)
        events = self.events.read_text().splitlines()
        self.assertEqual(events[0], f"sync:{digest(self.ota / 'trial/Image')}:a7 33 02 5a")
        self.assertEqual(events[1], "marker-clear")
        self.assertEqual(self.marker.read_bytes(), b"\0" * 512)
        self.assertFalse((self.ota / "pending").exists())
        for name in (DTB, "dtb/allwinner/" + DTB):
            self.assertEqual((self.boot / name).read_bytes(), b"trial-dtb")

    def test_pvr_lab_releases_never_promote_on_health(self):
        for release in ("7.2.9-a733-pvr-trial+", "7.2.9-a733-pvr-lab+"):
            with self.subTest(release=release):
                self.events.unlink(missing_ok=True)
                executable(self.bin / "uname", f"#!/bin/sh\necho {release}\n")
                result = self.run_commit()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.guarded()
                self.assertFalse(self.events.exists())
                self.assertEqual((self.boot / "Image").read_bytes(), b"old-kernel")
                self.assertEqual(
                    (self.boot / "dtb/allwinner" / DTB).read_bytes(), b"old-dtb")

    def test_unhealthy_pvr_trial_still_recovers(self):
        executable(self.bin / "uname",
                   "#!/bin/sh\necho 7.2.9-a733-pvr-trial+\n")
        result = self.run_commit(TEST_UNHEALTHY="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.guarded()
        self.assertIn("systemctl:reboot", self.events.read_text())
        self.assertEqual((self.boot / "Image").read_bytes(), b"old-kernel")
        self.assertEqual(
            (self.boot / "dtb/allwinner" / DTB).read_bytes(), b"old-dtb")

    def test_sync_failure_preserves_guard(self):
        self.assertNotEqual(self.run_commit(TEST_FAIL_SYNC="1").returncode, 0)
        self.guarded()
        self.assertNotIn("marker-clear", self.events.read_text())

    def test_corrupt_trial_does_not_replace_normal_boot(self):
        (self.ota / "trial/Image").write_bytes(b"corrupt")
        self.assertNotEqual(self.run_commit().returncode, 0)
        self.guarded()
        self.assertEqual((self.boot / "Image").read_bytes(), b"old-kernel")

    def test_wrong_trial_release_keeps_guard(self):
        (self.ota / "trial/manifest.txt").write_text("trial_release=wrong\n")
        self.assertNotEqual(self.run_commit().returncode, 0)
        self.guarded()

    def test_changed_module_keeps_guard(self):
        (self.modules / "aic8800_core.ko").write_bytes(b"wrong-module")
        self.assertNotEqual(self.run_commit().returncode, 0)
        self.guarded()

    def use_fdrv(self):
        """The trial has AICSemi's driver, a single module."""
        module = self.modules / "aic8800_fdrv.ko"
        module.write_bytes(b"fdrv")
        (self.ota / "trial/manifest.txt").write_text(
            f"trial_release={RELEASE}\ntrial_fdrv_sha256={digest(module)}\n")
        for name in ("core", "sdio"):
            (self.modules / f"aic8800_{name}.ko").unlink()
        return module

    def test_single_wifi_module_is_promoted(self):
        self.use_fdrv()
        result = self.run_commit()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.ota / "pending").exists())

    def test_changed_single_wifi_module_keeps_guard(self):
        self.use_fdrv().write_bytes(b"wrong-module")
        self.assertNotEqual(self.run_commit().returncode, 0)
        self.guarded()

    def test_wrong_root_device_keeps_guard(self):
        self.assertNotEqual(self.run_commit(TEST_ROOT_SOURCE="/dev/sda1").returncode, 0)
        self.guarded()

    def test_rollback_restores_interrupted_promotion_before_clear(self):
        self.cmdline.write_text("a733.ota_rollback=1\n")
        (self.boot / "Image").write_bytes(b"partially-promoted-kernel")
        result = self.run_commit()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.boot / "Image").read_bytes(), b"rollback-kernel")
        self.assertEqual((self.boot / "dtb/allwinner" / DTB).read_bytes(), b"rollback-dtb")
        self.assertEqual(self.events.read_text().splitlines()[0],
                         f"sync:{digest(self.ota / 'rollback/Image')}:a7 33 02 5a")
        self.assertFalse((self.ota / "pending").exists())

    def test_unhealthy_trial_requests_reboot_without_promotion(self):
        result = self.run_commit(TEST_UNHEALTHY="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.guarded()
        self.assertIn("systemctl:reboot", self.events.read_text())
        self.assertEqual((self.boot / "Image").read_bytes(), b"old-kernel")

    def test_invalid_timeout_is_rejected(self):
        self.assertNotEqual(self.run_commit(A733_OTA_HEALTH_TIMEOUT="abc").returncode, 0)
        self.guarded()


class OfflineInstallerFixture:
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.bin = self.base / "bin"
        self.bin.mkdir()
        self.rootfs = self.base / "rootfs"
        self.boot = self.rootfs / "boot"
        (self.boot / "dtb/allwinner").mkdir(parents=True)
        self.disk = self.base / "testdisk"
        # just enough sectors for the marker at 65520
        with self.disk.open("wb") as disk:
            disk.truncate(65521 * 512)
        self.part = self.base / "testpart"
        self.part.touch()
        (self.base / "start").write_text("65536\n")
        (self.boot / "boot.cmd").write_text('load ${devtype} ${devnum} ${kernel_addr_r} ${prefix}Image\n')
        (self.boot / "boot.scr").write_bytes(b"old-boot-script")
        (self.boot / "Image").write_bytes(b"Linux version 7.1.3-rollback (test)\0")
        (self.boot / "dtb/allwinner" / DTB).write_bytes(b"old-dtb")
        self.firmware = self.rootfs / "lib/firmware"
        (self.firmware / "aic8800d80").mkdir(parents=True)
        (self.firmware / "aic8800d80/fmacfw_8800d80_u02.bin").write_bytes(b"firmware")
        (self.firmware / "regulatory.db").write_bytes(b"regdb")
        self.kernel = self.base / "kernel"
        for name, content in {
            "include/config/kernel.release": RELEASE.encode(),
            "arch/arm64/boot/Image": f"Linux version {RELEASE} (test)\0".encode(),
            f"arch/arm64/boot/dts/allwinner/{DTB}": b"new-dtb",
            "drivers/net/wireless/aicsemi/aic8800/aic8800_core.ko": b"new-core",
            "drivers/net/wireless/aicsemi/aic8800/aic8800_sdio.ko": b"new-sdio",
        }.items():
            path = self.kernel / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        write_metadata(self.kernel, "trial")
        self.old_metadata = self.rootfs / "lib/modules/7.1.3-rollback"
        write_metadata(self.old_metadata, "rollback")
        self.rollback = self.base / "rollback-modules"
        self.rollback.mkdir()
        for name in ("core", "sdio"):
            (self.rollback / f"aic8800_{name}.ko").write_bytes(name.encode())
        source = (ROOT / "scripts/deploy-a733-ota-offline.sh").read_text()
        source = source.replace('SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)',
                                f'SCRIPT_DIR={ROOT / "scripts"}')
        # the tests run as a user, and the disk and partition are plain files
        source = source.replace('[[ $EUID -eq 0 ]]', 'true')
        source = source.replace('[[ -b $DISK ]]', '[[ -f $DISK ]]')
        source = source.replace('[[ -b $ROOT_SOURCE ]]', '[[ -f $ROOT_SOURCE ]]')
        source = source.replace('/sys/class/block/$ROOT_PART_NAME/start', str(self.base / "start"))
        # The files of the test are too small for the check of real ones
        source = source.replace('"$SCRIPT_DIR/check-a733-build.py" "$KERNEL_DIR"', 'true')
        source = source.replace('"$SCRIPT_DIR/check-a733-build.py" --image "$BOOT/Image" --vermagic-only',
                                "printf '7.1.3-rollback SMP aarch64\\n'")
        self.script = self.base / "offline.sh"
        self.script.write_text(source)
        executable(self.bin / "findmnt", f'''#!/bin/sh
case "$*" in
*TARGET*) echo "{self.rootfs}" ;;
*FSTYPE*) echo ext4 ;;
*OPTIONS*) echo "${{TEST_MOUNT_OPTIONS:-rw}}" ;;
*SOURCE*) echo "{self.part}" ;;
esac
''')
        executable(self.bin / "readlink", f'''#!/bin/sh
case "$*" in *'/dev/testdisk'*) echo "{self.disk}" ;; *) exec /usr/bin/readlink "$@" ;; esac
''')
        executable(self.bin / "lsblk", '''#!/bin/sh
case "$*" in
*TYPE*) echo disk ;;
*PKNAME*) echo testdisk ;;
*PARTN*) echo 1 ;;
esac
''')
        executable(self.bin / "blkid", '#!/bin/sh\necho test-uuid\n')
        executable(self.bin / "modinfo", f'''#!/bin/sh
case "$*" in *rollback-modules*)
  case "$*" in *sdio*) echo "${{TEST_ROLLBACK_SDIO_MAGIC:-7.1.3-rollback SMP aarch64}}" ;;
  *) echo '7.1.3-rollback SMP aarch64' ;; esac ;;
*) echo '{RELEASE} SMP aarch64' ;;
esac
''')
        executable(self.bin / "depmod", '#!/bin/sh\nexit 0\n')
        executable(self.bin / "sync", '#!/bin/sh\nexit 0\n')
        self.env = {**os.environ, "PATH": str(self.bin) + ":" + os.environ["PATH"],
                    "KERNEL_DIR": str(self.kernel)}

    def snapshot(self):
        return {str(path.relative_to(self.rootfs)): digest(path)
                for path in self.rootfs.rglob("*") if path.is_file()}

    def install(self, check_only=True, **environment):
        args = ["bash", str(self.script), "--root", str(self.rootfs),
                "--device", str(self.disk), "--expected-root-uuid", "test-uuid",
                "--rollback-modules", str(self.rollback)]
        if check_only:
            args.append("--check-only")
        return subprocess.run(args, env={**self.env, **environment},
                              capture_output=True, text=True, timeout=15)

    def marker(self):
        # sector 65520, which is 16 sectors before the partition at 65536
        with self.disk.open("rb") as disk:
            disk.seek(65520 * 512)
            return disk.read(4)


class OfflineInstallerTests(OfflineInstallerFixture, unittest.TestCase):
    def test_missing_rollback_metadata_refused_before_writes(self):
        (self.old_metadata / "modules.builtin").unlink()
        before = self.snapshot()
        result = self.install(check_only=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("rollback lacks modules.builtin", result.stderr)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.marker(), b"\0" * 4)

    def test_module_metadata_installed_for_both_releases(self):
        result = self.install(check_only=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        for release, label in [(RELEASE, "trial"), ("7.1.3-rollback", "rollback")]:
            target = self.rootfs / "lib/modules" / release
            self.assertEqual((target / "modules.builtin").read_text(), f"kernel/drivers/{label}.ko\n")
            self.assertTrue((target / "modules.builtin.modinfo").read_bytes().startswith(label.encode()))
            self.assertTrue(all(line.startswith("kernel/") and line.endswith(".ko")
                                for line in (target / "modules.order").read_text().splitlines()))

    def test_equal_rollback_pair_flags_must_match_retained_image(self):
        source = self.script.read_text().replace(
            "printf '7.1.3-rollback SMP aarch64\\n'",
            "printf '7.1.3-rollback SMP mod_unload aarch64\\n'")
        self.script.write_text(source)
        before = self.snapshot()
        result = self.install(check_only=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("expected full", result.stderr)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.marker(), b"\0" * 4)
        self.assertFalse((self.boot / "a733-ota/pending").exists())

    def test_check_only_accepts_readonly_and_changes_nothing(self):
        before = self.snapshot()
        result = self.install(TEST_MOUNT_OPTIONS="ro")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.marker(), b"\0" * 4)

    def test_stage_has_matching_trial_and_retained_pairs(self):
        result = self.install(check_only=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        ota = self.boot / "a733-ota"
        self.assertEqual((ota / "trial/Image").read_bytes(),
                         (self.kernel / "arch/arm64/boot/Image").read_bytes())
        self.assertEqual((ota / "rollback/Image").read_bytes(), (self.boot / "Image").read_bytes())
        self.assertEqual(self.marker(), bytes.fromhex("a733015a"))
        self.assertTrue((ota / "pending").exists())
        for kind in ("trial", "rollback"):
            self.assertEqual(subprocess.run(["sha256sum", "-c", "SHA256SUMS"],
                cwd=ota / kind, capture_output=True).returncode, 0)
        for name in ("core", "sdio"):
            target = self.rootfs / f"lib/modules/7.1.3-rollback/extra/aic8800_{name}.ko"
            self.assertEqual(target.read_bytes(), name.encode())

    def test_bad_rollback_pair_refused_before_writes(self):
        before = self.snapshot()
        result = self.install(check_only=False, TEST_ROLLBACK_SDIO_MAGIC="7.1.3-rollback preempt aarch64")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.marker(), b"\0" * 4)

    def test_missing_firmware_refused(self):
        (self.firmware / "aic8800d80/fmacfw_8800d80_u02.bin").unlink()
        before = self.snapshot()
        self.assertNotEqual(self.install(check_only=False).returncode, 0)
        self.assertEqual(self.snapshot(), before)

    def test_pending_trial_refused(self):
        (self.boot / "a733-ota").mkdir()
        (self.boot / "a733-ota/pending").touch()
        before = self.snapshot()
        self.assertNotEqual(self.install(check_only=False).returncode, 0)
        self.assertEqual(self.snapshot(), before)

    def test_unsupported_boot_script_refused(self):
        (self.boot / "boot.cmd").write_text("unsupported boot script\n")
        before = self.snapshot()
        self.assertNotEqual(self.install(check_only=False).returncode, 0)
        self.assertEqual(self.snapshot(), before)


class RemoteTransactionTests(OfflineInstallerFixture, unittest.TestCase):
    """The part of deploy-a733-ota.sh that runs on the board, without SSH."""

    def run_remote(self, self_test=False, supplied_pair=False, missing_pair=False,
                   expected_magic="7.1.3-rollback SMP aarch64", stale_image=False,
                   trial_fdrv=False, rollback_fdrv=False, **environment):
        stage = self.base / "stage"
        stage.mkdir(exist_ok=True)
        for name, origin in {
            "Image": self.kernel / "arch/arm64/boot/Image",
            DTB: self.kernel / f"arch/arm64/boot/dts/allwinner/{DTB}",
            "aic8800_core.ko": self.kernel / "drivers/net/wireless/aicsemi/aic8800/aic8800_core.ko",
            "aic8800_sdio.ko": self.kernel / "drivers/net/wireless/aicsemi/aic8800/aic8800_sdio.ko",
        }.items():
            (stage / name).write_bytes(origin.read_bytes())
        for metadata in ("modules.order", "modules.builtin", "modules.builtin.modinfo"):
            origin = self.kernel / metadata
            if origin.exists():
                (stage / f"trial-{metadata}").write_bytes(origin.read_bytes())
        (stage / "rollback.vermagic").write_text(expected_magic + "\n")
        (stage / "rollback.image.sha256").write_text(
            ("0" * 64 if stale_image else digest(self.boot / "Image")) + "\n")
        for name in ("boot.cmd", "boot.scr", "a733-ota-trial.scr", "a733-sdio-clock.sh",
                     "aic8800-wifi-bringup.sh", "a733-ota-commit.sh", "a733-ota-commit.service"):
            (stage / name).write_bytes(b"staged-script")
        rollback_dir = self.rootfs / "lib/modules/7.1.3-rollback/extra"
        rollback_dir.mkdir(parents=True, exist_ok=True)
        if trial_fdrv:
            for name in ("core", "sdio"):
                (stage / f"aic8800_{name}.ko").unlink()
            (stage / "aic8800_fdrv.ko").write_bytes(b"new-fdrv")
        if rollback_fdrv:
            (rollback_dir / "aic8800_fdrv.ko").write_bytes(b"old-fdrv")
            missing_pair = True
        # the rollback pair is either supplied in the stage, or already on the card
        for name in ("core", "sdio"):
            origin = self.rollback / f"aic8800_{name}.ko"
            if supplied_pair:
                (stage / f"rollback-aic8800_{name}.ko").write_bytes(origin.read_bytes())
            elif not missing_pair:
                (rollback_dir / f"aic8800_{name}.ko").write_bytes(origin.read_bytes())
        source = (ROOT / "scripts/deploy-a733-ota.sh").read_text()
        source = source.split("<<'REMOTE'\n", 1)[1].split("\nREMOTE", 1)[0]
        # the board's paths are moved into the test root
        for old, new in (("/boot", str(self.boot)), ("/lib/modules", str(self.rootfs / "lib/modules")),
                         ("/lib/firmware", str(self.firmware)),
                         ("/root/aic8800", str(self.rootfs / "root/aic8800")),
                         ("/usr/local/sbin", str(self.rootfs / "usr/local/sbin")),
                         ("/etc/systemd/system", str(self.rootfs / "etc/systemd/system"))):
            source = re.sub(r'(?<![A-Za-z0-9_/$])' + re.escape(old) + r'(?=/|["\s])', new, source)
        source = source.replace("marker_device=/dev/mmcblk0", f"marker_device={self.disk}")
        source = source.replace("marker_partition=/sys/class/block/mmcblk0/mmcblk0p1/start",
                                f"marker_partition={self.base / 'start'}")
        (self.rootfs / "usr/local/sbin").mkdir(parents=True, exist_ok=True)
        (self.rootfs / "etc/systemd/system").mkdir(parents=True, exist_ok=True)
        executable(self.bin / "findmnt", '''#!/bin/sh
case "$*" in
*UUID*) echo "${TEST_ROOT_UUID:-6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf}" ;;
*) echo /dev/mmcblk0p1 ;;
esac
''')
        executable(self.bin / "modinfo", f'''#!/bin/sh
case "$*" in *7.1.3-rollback*|*rollback-aic8800*) echo '7.1.3-rollback SMP aarch64' ;;
*) echo '{RELEASE} SMP aarch64' ;; esac
''')
        executable(self.bin / "systemctl", '#!/bin/sh\nexit 0\n')
        executable(self.bin / "dd", f'''#!/bin/sh
case "$*" in *'of={self.disk}'*)
  [ "${{TEST_FAIL_MARKER:-0}}" = 0 ] || exit 1 ;;
esac
exec /usr/bin/dd "$@"
''')
        transaction = self.base / "transaction.sh"
        transaction.write_text(source)
        return subprocess.run(["sh", str(transaction), str(stage), RELEASE, "0",
                               "1" if self_test else "0"], env={**self.env, **environment},
                              capture_output=True, text=True, timeout=15)

    def wifi_modules(self, release):
        directory = self.rootfs / f"lib/modules/{release}/extra"
        return sorted(path.name for path in directory.glob("aic8800_*.ko"))

    def test_single_wifi_module_over_the_pair_and_back(self):
        pair = ["aic8800_core.ko", "aic8800_sdio.ko"]
        for trial_fdrv, rollback_fdrv in ((True, False), (True, True), (False, True)):
            with self.subTest(trial_fdrv=trial_fdrv, rollback_fdrv=rollback_fdrv):
                self.tearDown()
                self.setUp()
                (self.firmware / "aic/aic8800d80").mkdir(parents=True, exist_ok=True)
                (self.firmware / "aic/aic8800d80/fmacfw_8800d80_u02.bin").write_bytes(b"firmware")
                result = self.run_remote(trial_fdrv=trial_fdrv, rollback_fdrv=rollback_fdrv)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.wifi_modules(RELEASE), ["aic8800_fdrv.ko"] if trial_fdrv else pair)
                self.assertEqual(self.wifi_modules("7.1.3-rollback"),
                                 ["aic8800_fdrv.ko"] if rollback_fdrv else pair)
                manifest = (self.boot / "a733-ota/trial/manifest.txt").read_text()
                self.assertEqual("trial_fdrv_sha256=" in manifest, trial_fdrv)
                self.assertEqual("trial_core_sha256=" in manifest, not trial_fdrv)

    def test_single_wifi_module_needs_its_firmware(self):
        result = self.run_remote(trial_fdrv=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("firmware", result.stderr)

    def installed_core(self, release):
        return (self.rootfs / f"lib/modules/{release}/extra/aic8800_core.ko").read_bytes()

    def test_missing_rollback_metadata_refused_before_writes(self):
        (self.old_metadata / "modules.builtin.modinfo").unlink()
        result = self.run_remote()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("rollback lacks modules.builtin.modinfo", result.stderr)
        self.assertEqual(self.marker(), b"\0" * 4)
        self.assertEqual((self.boot / "Image").read_bytes(), b"Linux version 7.1.3-rollback (test)\0")

    def test_module_metadata_installed_for_both_releases(self):
        result = self.run_remote()
        self.assertEqual(result.returncode, 0, result.stderr)
        for release, label in [(RELEASE, "trial"), ("7.1.3-rollback", "rollback")]:
            target = self.rootfs / "lib/modules" / release
            self.assertEqual((target / "modules.builtin").read_text(), f"kernel/drivers/{label}.ko\n")
            self.assertTrue((target / "modules.builtin.modinfo").read_bytes().startswith(label.encode()))
            self.assertTrue(all(line.startswith("kernel/") and line.endswith(".ko")
                                for line in (target / "modules.order").read_text().splitlines()))

    def test_wrong_root_uuid_is_refused(self):
        result = self.run_remote(TEST_ROOT_UUID="wrong-card")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("target root UUID", result.stderr)
        self.assertEqual(self.marker(), b"\0" * 4)
        self.assertEqual((self.boot / "Image").read_bytes(), b"Linux version 7.1.3-rollback (test)\0")

    def test_selftest_retains_actual_rollback_modules(self):
        result = self.run_remote(self_test=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        ota = self.boot / "a733-ota"
        self.assertEqual((ota / "trial/Image").read_bytes(), (self.boot / "Image").read_bytes())
        manifest = (ota / "trial/manifest.txt").read_text()
        self.assertIn("trial_release=7.1.3-rollback", manifest)
        self.assertEqual(self.installed_core("7.1.3-rollback"), b"core")

    def test_stage_has_matching_trial_and_retained_pairs(self):
        result = self.run_remote()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.marker(), bytes.fromhex("a733015a"))
        self.assertTrue((self.boot / "a733-ota/pending").exists())
        self.assertEqual(self.installed_core(RELEASE), b"new-core")
        self.assertEqual(self.installed_core("7.1.3-rollback"), b"core")

    def test_supplied_rollback_pair_is_installed(self):
        result = self.run_remote(supplied_pair=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.installed_core("7.1.3-rollback"), b"core")

    def test_missing_firmware_refused(self):
        (self.firmware / "aic8800d80/fmacfw_8800d80_u02.bin").unlink()
        self.assertNotEqual(self.run_remote().returncode, 0)
        self.assertEqual(self.marker(), b"\0" * 4)
        self.assertEqual((self.boot / "Image").read_bytes(), b"Linux version 7.1.3-rollback (test)\0")

    def test_pending_trial_refused(self):
        (self.boot / "a733-ota").mkdir()
        (self.boot / "a733-ota/pending").touch()
        self.assertNotEqual(self.run_remote().returncode, 0)
        self.assertEqual(self.marker(), b"\0" * 4)

    def test_supplied_pair_flags_must_match_retained_image(self):
        result = self.run_remote(supplied_pair=True,
                                 expected_magic="7.1.3-rollback SMP mod_unload aarch64")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("full vermagic", result.stderr)
        self.assertEqual(self.marker(), b"\0" * 4)
        self.assertFalse((self.boot / "a733-ota/pending").exists())

    def test_retained_image_change_is_refused_before_writes(self):
        before = digest(self.boot / "Image")
        result = self.run_remote(stale_image=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("retained Image changed", result.stderr)
        self.assertEqual(digest(self.boot / "Image"), before)
        self.assertEqual(self.marker(), b"\0" * 4)
        self.assertFalse((self.boot / "a733-ota/pending").exists())

    def test_missing_rollback_pair_is_refused(self):
        result = self.run_remote(missing_pair=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no matching rollback modules", result.stderr)
        self.assertEqual(self.marker(), b"\0" * 4)
        self.assertFalse((self.boot / "a733-ota/pending").exists())

    def test_raw_marker_failure_is_propagated_and_pending_removed(self):
        result = self.run_remote(TEST_FAIL_MARKER="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("failed to write raw A733 trial marker", result.stderr)
        self.assertEqual(self.marker(), b"\0" * 4)
        self.assertFalse((self.boot / "a733-ota/pending").exists())

    def test_build_and_selftest_are_rejected_before_side_effects(self):
        # This guard is checked on the host, before the remote transaction.
        result = subprocess.run(["bash", str(ROOT / "scripts/deploy-a733-ota.sh"),
                                 "--self-test", "--build"], capture_output=True, timeout=5)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"cannot be used together", result.stderr)


if __name__ == "__main__":
    unittest.main()
