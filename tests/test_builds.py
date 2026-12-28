"""Checking, saving and installing a kernel build"""

import gzip
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import DTB, RELEASE, digest, load, write_metadata


class BuildSetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.kernel = Path(self.temp.name)
        for name in ("include/config/kernel.release", "arch/arm64/boot/Image",
                     f"arch/arm64/boot/dts/allwinner/{DTB}",
                     "drivers/net/wireless/aicsemi/aic8800/aic8800_core.ko",
                     "drivers/net/wireless/aicsemi/aic8800/aic8800_sdio.ko"):
            path = self.kernel / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"module")
        (self.kernel / "include/config/kernel.release").write_text(RELEASE)
        self.image = self.kernel / "arch/arm64/boot/Image"
        # an arm64 Image has its magic at offset 56
        self.image.write_bytes(b"\0" * 56 + b"ARM\x64" + b"\0" * 4 +
                               f"Linux version {RELEASE} (test)".encode())
        # a DTB header only: magic, then the total size of 40 bytes
        self.dtb = self.kernel / f"arch/arm64/boot/dts/allwinner/{DTB}"
        self.dtb.write_bytes(bytes.fromhex("d00dfeed00000028") + b"\0" * 32)
        self.checker = load("scripts/check-a733-build.py")
        write_metadata(self.kernel, "trial")
        # every required option, and one option of each either-or group
        options = self.checker.REQUIRED_CONFIG | {min(group) for group in self.checker.REQUIRED_ANY}
        options |= {"CONFIG_AIC8800_CORE=m", "CONFIG_AIC8800_SDIO=m"}
        self.set_config("\n".join(sorted(options)) + "\n")
        self.magic = [RELEASE + " SMP mod_unload aarch64"] * 2

    def set_config(self, text):
        # the embedded configuration is the .config, gzipped between the IKCFG markers
        (self.kernel / ".config").write_text(text)
        header = self.image.read_bytes().split(b"IKCFG_ST", 1)[0]
        self.image.write_bytes(header + b"IKCFG_ST" + gzip.compress(text.encode()) + b"IKCFG_ED")

    # stand-ins for fdtget and modinfo, with the answers of a valid build
    def command(self, args, **kwargs):
        if args[0] == "fdtget":
            if args[-1] == "clock-names":
                return "dcxo pll-periph0-2x\n"
            if args[-1] == "nvmem-cells":
                return "1\n"
            return "xunlong,orangepi-4-pro allwinner,sun60i-a733\n"
        return self.magic[0 if args[-1].endswith("core.ko") else 1]

    def validate(self):
        with patch.object(self.checker.subprocess, "check_output", side_effect=self.command):
            return self.checker.validate(self.kernel)

    def test_coherent_set(self):
        self.assertEqual(self.validate()["release"], RELEASE)

    def test_installed_module_order_is_also_accepted(self):
        order = self.kernel / "modules.order"
        order.write_text(order.read_text().replace(".o\n", ".ko\n"))
        self.validate()

    def test_missing_module_metadata_is_rejected(self):
        (self.kernel / "modules.builtin.modinfo").unlink()
        with self.assertRaises(ValueError):
            self.validate()

    def use_fdrv(self):
        """A build with AICSemi's single Wi-Fi module."""
        path = "drivers/net/wireless/aic/aic8800_fdrv/aic8800_fdrv.ko"
        (self.kernel / path).parent.mkdir(parents=True)
        (self.kernel / path).write_bytes(b"module")
        (self.kernel / "modules.order").write_text(path.replace(".ko", ".o") + "\n")
        config = (self.kernel / ".config").read_text()
        config = config.replace("CONFIG_AIC8800_CORE=m\nCONFIG_AIC8800_SDIO=m\n", "")
        self.set_config(config + "CONFIG_AIC8800_WLAN_SUPPORT=m\n")
        return path

    def test_single_wifi_module(self):
        path = self.use_fdrv()
        hashes = self.validate()["sha256"]
        self.assertIn(path, hashes)
        self.assertFalse([name for name in hashes if "aicsemi" in name])

    def test_single_wifi_module_mismatch(self):
        self.use_fdrv()
        self.magic[1] = RELEASE + " preempt aarch64"
        with self.assertRaises(ValueError):
            self.validate()

    def test_build_without_wifi_driver_is_rejected(self):
        config = (self.kernel / ".config").read_text()
        self.set_config(config.replace("CONFIG_AIC8800_SDIO=m\n", ""))
        with self.assertRaisesRegex(ValueError, "Wi-Fi driver"):
            self.validate()

    def test_module_order_must_include_both_modules(self):
        (self.kernel / "modules.order").write_text("drivers/aic8800_core.ko\n")
        with self.assertRaises(ValueError):
            self.validate()

    def test_wrong_image_release(self):
        self.image.write_bytes(self.image.read_bytes().replace(RELEASE.encode(), b"7.1.3-old"))
        with self.assertRaisesRegex(ValueError, "Image release does not match"):
            self.validate()

    def test_module_pair_flag_mismatch(self):
        self.magic[1] = RELEASE + " preempt aarch64"
        with self.assertRaises(ValueError):
            self.validate()

    def test_pair_with_wrong_matching_flags_is_rejected(self):
        self.magic = [RELEASE + " SMP aarch64"] * 2
        with self.assertRaises(ValueError):
            self.validate()

    def test_module_release_mismatch(self):
        self.magic = ["7.1.3-old SMP aarch64"] * 2
        with self.assertRaises(ValueError):
            self.validate()

    def test_truncated_dtb(self):
        self.dtb.write_bytes(self.dtb.read_bytes()[:-1])
        with self.assertRaises(ValueError):
            self.validate()

    def test_invalid_config_marker_before_valid_payload_is_skipped(self):
        data = self.image.read_bytes()
        index = data.index(b"IKCFG_ST")
        self.image.write_bytes(data[:index] + b"IKCFG_ST\x1f\x8bgarbageIKCFG_ED" + data[index:])
        self.validate()

    def test_stale_embedded_configuration(self):
        config = self.kernel / ".config"
        config.write_text(config.read_text() + "CONFIG_DEBUG_FS=y\n")
        with self.assertRaises(ValueError):
            self.validate()

    def test_required_network_feature_missing(self):
        config = (self.kernel / ".config").read_text().replace("CONFIG_INET=y\n", "")
        self.set_config(config)
        with self.assertRaises(ValueError):
            self.validate()

    def test_wrong_architecture(self):
        self.image.write_bytes(b"not an arm64 Image")
        with self.assertRaises(ValueError):
            self.validate()


class BuildSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.helper = load("scripts/snapshot-a733-build.py")

    def test_existing_bundle_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "bundle"
            output.mkdir()
            marker = output / "owner-file"
            marker.write_text("preserve")
            with self.assertRaisesRegex(ValueError, "overwrite"):
                self.helper.snapshot(Path(temporary), output)
            self.assertEqual(marker.read_text(), "preserve")

    def fixture(self, parent):
        source = parent / "source"
        for relative in (".config", "include/config/kernel.release", "System.map", "Module.symvers"):
            path = source / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("fixture")
        (source / "modules.order").write_text("")
        return source, {"release": RELEASE, "vermagic": "fixture", "sha256": {}}

    def test_additional_ordered_modules_are_sealed(self):
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            source, build_set = self.fixture(parent)
            module = source / "drivers/usb/host/ehci-platform.ko"
            module.parent.mkdir(parents=True)
            module.write_bytes(b"usb-module-fixture")
            (source / "modules.order").write_text("drivers/usb/host/ehci-platform.o\n")
            output = parent / "bundle"
            with patch.object(self.helper.check, "validate", return_value=build_set):
                self.helper.snapshot(source, output)
            copied = output / "tree/drivers/usb/host/ehci-platform.ko"
            self.assertEqual(copied.read_bytes(), module.read_bytes())
            self.assertEqual(copied.stat().st_mode & 0o222, 0)
            self.assertIn("tree/drivers/usb/host/ehci-platform.ko", (output / "SHA256SUMS").read_text())

    def test_unsafe_ordered_module_is_refused(self):
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            source, build_set = self.fixture(parent)
            (source / "modules.order").write_text("../outside.ko\n")
            output = parent / "bundle"
            with patch.object(self.helper.check, "validate", return_value=build_set):
                with self.assertRaisesRegex(ValueError, "unsafe"):
                    self.helper.snapshot(source, output)
            self.assertFalse(output.exists())
            self.assertFalse(list(parent.glob(".build-snapshot-*")))

    def test_copied_bundle_is_revalidated_and_sealed(self):
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            source, build_set = self.fixture(parent)
            output = parent / "bundle"
            with patch.object(self.helper.check, "validate", return_value=build_set) as validate:
                self.helper.snapshot(source, output)
                self.assertEqual(validate.call_count, 2)
                self.assertEqual(validate.call_args.args[0].name, "tree")
            for line in (output / "SHA256SUMS").read_text().splitlines():
                expected, relative = line.split("  ", 1)
                path = output / relative
                self.assertEqual(digest(path), expected)
                self.assertEqual(path.stat().st_mode & 0o222, 0)

    def test_mismatching_copy_is_not_published(self):
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            source, build_set = self.fixture(parent)
            output = parent / "bundle"
            with patch.object(self.helper.check, "validate", side_effect=[build_set, {}]):
                with self.assertRaisesRegex(ValueError, "differs"):
                    self.helper.snapshot(source, output)
            self.assertFalse(output.exists())
            self.assertFalse(list(parent.glob(".build-snapshot-*")))


class ModuleRootInstallationTests(unittest.TestCase):
    def setUp(self):
        self.helper = load("scripts/install-a733-modules.py")

    def test_unsafe_and_duplicate_module_order_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory)
            (source / "a.ko").write_bytes(b"module")
            for contents in ("../escape.ko\n", "/absolute.ko\n", "a.ko\na.ko\n"):
                (source / "modules.order").write_text(contents)
                with self.assertRaises(ValueError):
                    self.helper.ordered_modules(source)

    def test_module_symlink_escape_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            source = base / "source"
            source.mkdir()
            (base / "outside.ko").write_bytes(b"outside")
            (source / "a.ko").symlink_to(base / "outside.ko")
            (source / "modules.order").write_text("a.ko\n")
            with self.assertRaises(ValueError):
                self.helper.ordered_modules(source)

    def test_existing_payload_collision_is_refused_before_any_copy(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            package = base / "package"
            source = package / "lib/modules" / os.uname().release
            source.mkdir(parents=True)
            (source / "modules.order").write_text("a.o\nb.o\n")
            for name in ("a.ko", "b.ko", "modules.builtin", "modules.builtin.modinfo"):
                (source / name).write_bytes(b"new")
            installed = base / "installed"
            target = installed / os.uname().release
            target.mkdir(parents=True)
            (target / "b.ko").write_bytes(b"existing")
            magic = os.uname().release + " SMP preempt mod_unload aarch64"
            def fake_path(value):
                return installed if value == "/lib/modules" else Path(value)
            def fake_output(command, **kwargs):
                return (self.helper.ROOT_UUID if command[0] == "findmnt" else magic) + "\n"
            with patch.object(self.helper, "Path", side_effect=fake_path), \
                    patch.object(self.helper.os, "geteuid", return_value=0), \
                    patch.object(self.helper.subprocess, "check_output", side_effect=fake_output):
                with self.assertRaisesRegex(ValueError, "differing installed payload"):
                    self.helper.install(package, magic)
            self.assertFalse((target / "a.ko").exists())
            self.assertEqual((target / "b.ko").read_bytes(), b"existing")


if __name__ == "__main__":
    unittest.main()
