#!/usr/bin/env python3
"""Hermetic readiness regressions: no real card, UART, reboot or raw-device writes."""

import gzip
import hashlib
import importlib.util
import json
import os
import pty
import re
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
DTB = "sun60i-a733-orangepi-4-pro.dtb"
RELEASE = "7.2.9-test"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def executable(path, text):
    path.write_text(text)
    path.chmod(0o755)


def write_metadata(directory, label):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "modules.order").write_text(
        "drivers/net/wireless/aicsemi/aic8800/aic8800_core.o\n"
        "drivers/net/wireless/aicsemi/aic8800/aic8800_sdio.o\n")
    (directory / "modules.builtin").write_text(f"kernel/drivers/{label}.ko\n")
    (directory / "modules.builtin.modinfo").write_bytes(f"{label}.alias=test\0".encode())


def load_checker():
    spec = importlib.util.spec_from_file_location("check_build", ROOT / "scripts/check-a733-build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class GeneratorTests(unittest.TestCase):
    def test_cpupll_write_matches_generated_source(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "ccu.c"
            result = subprocess.run(["python3", str(ROOT / "generators/generate_ccu.py"),
                                     "--domain", "cpupll", "--write", "--no-output",
                                     "--output-file", str(output)], capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr.decode())
            self.assertEqual(output.read_bytes(),
                             (ROOT / "drivers/clk/sunxi-ng/ccu-sun60i-a733-cpupll.c").read_bytes())

    def test_output_requires_write(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "ccu.c"
            result = subprocess.run(["python3", str(ROOT / "generators/generate_ccu.py"),
                                     "--domain", "cpupll", "--output-file", str(output)], capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(output.exists())


class ThermalTests(unittest.TestCase):
    def test_generated_calibration_rejects_short_data_and_write_errors(self):
        # Compile the actual generated A733 functions with mocked regmap I/O.
        # This tests error paths, not the accuracy of the hardware formula.
        import re
        source = (ROOT / "generators/output/sun8i_thermal.c").read_text()
        calc = re.search(r'#define SUN60I_A733_SENSOR_DATA_CODE.*?\n\}\n', source, re.S).group()
        calibrate = re.search(r'static int sun60i_a733_ths_calibrate\(.*?\n\}\n', source, re.S).group()
        packed = 300
        for sensor in range(5):
            packed |= 2000 << (12 + sensor * 12)
        words = [(packed >> (16 * i)) & 0xffff for i in range(6)]
        header = '''#include <assert.h>
#include <stdint.h>
#include <errno.h>
typedef uint32_t u32;
typedef uint16_t u16;
#define FT_TEMP_MASK 0xfff
#define TEMP_CALIB_MASK 0xfff
#define CALIBRATE_DEFAULT 0x800
#define SUN50I_H6_THS_TEMP_CALIB 0
struct device { int unused; };
struct chip { int sensor_num; };
struct ths_device { struct device *dev; struct chip *chip; void *regmap; };
static int calls, failure;
static uint32_t cal_regs[3];
#define dev_err(dev, ...) ((void)(dev))
static int regmap_update_bits(void *map, int reg, int mask, int val)
{ (void)map; calls++; if (failure) return failure;
  cal_regs[reg / 4] = (cal_regs[reg / 4] & ~(uint32_t)mask) | ((uint32_t)val & (uint32_t)mask);
  return 0; }
'''
        main = '''int main(void) {
struct chip chip = { .sensor_num = 5 };
struct device dev = {0};
struct ths_device tmdev = { .dev = &dev, .chip = &chip };
assert(sun60i_a733_ths_calibrate(&tmdev, 0, 0) == -EINVAL);
u16 empty[6] = {0};
assert(sun60i_a733_ths_calibrate(&tmdev, empty, 12) == -EINVAL);
u16 good[6] = {''' + ','.join(map(str, words)) + '''};
assert(sun60i_a733_ths_calibrate(&tmdev, good, 11) == -EINVAL);
assert(calls == 0);
assert(sun60i_a733_ths_calibrate(&tmdev, good, 12) == 0);
assert(calls == 5);
/* Verify exact calibration register values matching shipped vmlinux sun60iw2_ths_calibrate:
 * board SID 0x44..0x4f = 0x4c9530fc, 0x89529539, 0x00000494 -> cdata 0x7e4,0x7dd,0x7e4,0x7e3,0x7d9.
 */
cal_regs[0] = cal_regs[1] = cal_regs[2] = 0;
u16 board_efuse[6] = { 0x30fc, 0x4c95, 0x9539, 0x8952, 0x0494, 0x0000 };
assert(sun60i_a733_ths_calibrate(&tmdev, board_efuse, 12) == 0);
assert((cal_regs[0] & 0xfff) == 0x7e4);
assert(((cal_regs[0] >> 16) & 0xfff) == 0x7dd);
assert((cal_regs[1] & 0xfff) == 0x7e4);
assert(((cal_regs[1] >> 16) & 0xfff) == 0x7e3);
assert((cal_regs[2] & 0xfff) == 0x7d9);
calls = 0; failure = -EIO;
assert(sun60i_a733_ths_calibrate(&tmdev, good, 12) == -EIO);
assert(calls == 1);
failure = 0; calls = 0;
u16 invalid[6] = {4000};
assert(sun60i_a733_ths_calibrate(&tmdev, invalid, 12) == -ERANGE);
assert(calls == 0);
return 0;
}
'''
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "test.c").write_text(header + calc + calibrate + main)
            result = subprocess.run(["gcc", "-fsanitize=undefined", "-o", str(path / "test"),
                                     str(path / "test.c")], capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            result = subprocess.run([str(path / "test")], capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)


class BuildSnapshotTests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location(
            "build_snapshot", ROOT / "scripts/snapshot-a733-build.py")
        self.helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.helper)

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


class PatchSeriesPartitionTests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location(
            "patch_export", ROOT / "scripts/export-a733-patch-series.py")
        self.helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.helper)

    def test_unknown_source_paths_are_not_silently_omitted(self):
        with self.assertRaisesRegex(ValueError, "unclassified"):
            self.helper.partition(["init/main.c"])

    def test_shared_clock_changes_are_classified_once(self):
        paths = ["drivers/clk/sunxi-ng/ccu_mux.c",
                 "drivers/clk/sunxi-ng/ccu-sun60i-a733.c"]
        groups = self.helper.partition(paths)
        self.assertEqual(len(groups), 2)
        self.assertEqual(sorted(p for _, _, selected in groups for p in selected), sorted(paths))
        self.assertIn("shared primitives", groups[0][1])

    def test_wifi_and_config_are_separate_from_platform(self):
        groups = self.helper.partition([
            "drivers/mmc/host/sunxi-mmc.c", "drivers/net/wireless/aicsemi/Kconfig",
            "arch/arm64/configs/sun60iw2_defconfig"])
        self.assertEqual([area for area, _, _ in groups], ["boot", "aic8800", "integration"])


class ModuleRootInstallationTests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("install_modules", ROOT / "scripts/install-a733-modules.py")
        self.helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.helper)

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


class IntegrationDefaultsTests(unittest.TestCase):
    def test_usb_bus_dependencies_and_ohci_oscillator_rate(self):
        text = (ROOT / "arch/arm64/boot/dts/allwinner/sun60i-a733.dtsi").read_text()
        for label in ("ehci0", "ohci0", "ehci1", "ohci1"):
            block = re.search(rf"{label}: usb@[^{{]+\{{(.*?)\n\t\t\}};", text, re.S).group(1)
            self.assertIn("CLK_AHB_USB_SYS", block)
            self.assertIn("CLK_MBUS_MSI_LITE2", block)
            if label.startswith("ohci"):
                self.assertIn('"allwinner,sun60i-a733-ohci"', block)
                self.assertIn("assigned-clock-parents = <&ccu CLK_SYS_24M>", block)
                self.assertNotIn("assigned-clock-rates", block)
        ccu = (ROOT / "generators/data/upstream/ccu-sun60i-a733.c").read_text()
        self.assertIn("{ .index = 1, .div = 2 }", ccu)

    def test_usb_hosts_autoload_and_host0_has_verified_vbus(self):
        board = (ROOT / "arch/arm64/boot/dts/allwinner/sun60i-a733-orangepi-4-pro-common.dtsi").read_text()
        self.assertIn("usb0_vbus-supply = <&reg_usb30_vbus>", board)
        self.assertIn("gpios = <&pio 1 7 GPIO_ACTIVE_LOW>", board)
        # The USB2 hosts probe through normal module autoload (2026-12-19
        # trial); the earlier blocklist and gated bind service must not return.
        for path in ("configs/a733-usb-host-modprobe.conf",
                     "configs/a733-usb-host.service",
                     "scripts/a733-usb-host.sh"):
            self.assertFalse((ROOT / path).exists(), path)

    def test_pck600_domain_owner_is_initialized_before_callbacks(self):
        driver = (ROOT / "drivers/pmdomain/sunxi/sun55i-pck600.c").read_text()
        self.assertIn("pd->pck = pck;", driver)
        self.assertLess(driver.index("pd->pck = pck;"),
                        driver.index("pm_genpd_init(&pd->genpd"))

    def test_dwc3_soc_nodes_are_disabled_and_high_speed_only(self):
        soc = (ROOT / "arch/arm64/boot/dts/allwinner/sun60i-a733.dtsi").read_text()
        for label in ("usb3", "dwc3_usb2_phy", "pck600", "serdes"):
            block = soc.split("\t" + label + ":", 1)[1].split("\n\t\t};", 1)[0]
            self.assertIn('status = "disabled";', block)
        self.assertIn('maximum-speed = "high-speed";', soc)
        self.assertIn('power-domains = <&pck600 PD_USB2>;', soc)
        self.assertIn('clock-names = "system", "msi", "hclk", "aclk";', soc)
        self.assertIn('clock-names = "bus_early", "ref", "suspend";', soc)
        self.assertIn('resets = <&serdes SERDES_RST_USB2_PHY>;', soc)

    def test_board_usb3_uses_serdes_without_laboratory_handoff(self):
        dts_dir = ROOT / "arch/arm64/boot/dts/allwinner"
        board = (dts_dir / "sun60i-a733-orangepi-4-pro.dts").read_text()
        self.assertIn("<&serdes SERDES_PHY_COMBO0_USB3>", board)
        self.assertIn("regulator-min-microvolt = <1800000>;", board)
        self.assertIn("regulator-max-microvolt = <1800000>;", board)
        for text in [board, (dts_dir / "sun60i-a733.dtsi").read_text()]:
            for stale in ("utmi-handoff", "CLK_USB2_U3_UTMI", "CLK_USB2_U2_PIPE",
                          "serdes-usb-bus-lab", "combo0-control-lab",
                          "combo0-usb3-phy-lab"):
                self.assertNotIn(stale, text)

    def test_dwc3_usb2_phy_is_released_only_after_programming(self):
        driver = (ROOT / "drivers/phy/allwinner/phy-sun60i-a733-dwc3-usb2.c").read_text()
        init = driver.split("static int sun60i_usb2_phy_init(", 1)[1].split("\n}\n", 1)[0]
        order = [init.index(token) for token in (
            "clk_prepare_enable(data->clk)",
            "reset_control_assert(data->reset)",
            "RESCAL_USB2_TRIM_VAL",
            "writel(data->tuning, data->base + PHY_TUNE)",
            "reset_control_deassert(data->reset)")]
        self.assertEqual(order, sorted(order))
        exit_ = driver.split("static int sun60i_usb2_phy_exit(", 1)[1].split("\n}\n", 1)[0]
        self.assertIn("clk_disable_unprepare(data->clk)", exit_)
        self.assertNotIn("suppress_bind_attrs", driver)

    def test_serdes_combo0_init_follows_shipped_order(self):
        driver = (ROOT / "drivers/phy/allwinner/phy-sun60i-a733-serdes.c").read_text()
        init = driver.split("static int sun60i_serdes_usb3_init(", 1)[1].split("\n}\n", 1)[0]
        order = [init.index(token) for token in (
            "sun60i_serdes_usb3_power_set(serdes, true)",
            "sun60i_serdes_usb3_clk_set(serdes, true)",
            "sun60i_serdes_usb3_load_profile(serdes)",
            "sun60i_serdes_usb3_reset_release(serdes)")]
        self.assertEqual(order, sorted(order))
        self.assertNotIn("-EBUSY", driver)

    def test_usb_host_driver_dependencies_are_explicit_and_modular(self):
        spec = importlib.util.spec_from_file_location(
            "defconfig_usb", ROOT / "generators/generate_defconfig.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        usb = module.DEFCONFIG_SPEC["usb"]
        for key in ("CONFIG_USB_EHCI_HCD_PLATFORM", "CONFIG_USB_OHCI_HCD_PLATFORM",
                    "CONFIG_PHY_SUN4I_USB", "CONFIG_USB_STORAGE", "CONFIG_BLK_DEV_SD"):
            self.assertEqual(usb[key], "m", key)
        for key in ("CONFIG_EXTCON", "CONFIG_SCSI", "CONFIG_USB_HID", "CONFIG_INPUT_EVDEV",
                    "CONFIG_USB_XHCI_HCD", "CONFIG_USB_XHCI_PLATFORM", "CONFIG_USB_DWC3"):
            self.assertEqual(usb[key], "y", key)

    def test_installers_default_to_migration_tree(self):
        for name in ("deploy-a733-ota.sh", "deploy-a733-ota-offline.sh",
                     "install-aic8800-modules.sh"):
            text = (ROOT / "scripts" / name).read_text()
            self.assertIn("kernels/a733-v7.4", text)
            self.assertNotIn("kernels/a733-v7.2.9", text)
            self.assertNotIn("kernels/a733-v7.1.3", text)

    def test_status_targets_candidate_not_hardware_fallback(self):
        text = (ROOT / "scripts/refresh-documentation.py").read_text()
        self.assertIn('"integration": WORKSPACE / "kernels" / "a733-v7.4"', text)
        self.assertIn("Hardware validation is artifact-specific", text)
        self.assertIn("archive/2026-12-22-linux-7.4-default.md", text)


class WatchdogExpiryTests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location(
            "watchdog_expiry", ROOT / "tools/a733-watchdog-expiry.py")
        self.helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.helper)

    def test_wrong_uuid_refused_before_device_access(self):
        with patch.object(self.helper, "command", return_value="wrong-card"), \
             patch.object(self.helper.os, "open") as opened:
            with self.assertRaises(ValueError):
                self.helper.expire(16)
            opened.assert_not_called()

    def test_invalid_timeout_refused_before_preflight(self):
        with patch.object(self.helper, "preflight") as preflight:
            with self.assertRaises(ValueError):
                self.helper.expire(17)
            preflight.assert_not_called()

    def test_systemd_owner_refused(self):
        with patch.object(self.helper, "command", side_effect=[self.helper.ROOT_UUID, "15s"]), \
             patch.object(self.helper.Path, "exists", return_value=False):
            with self.assertRaisesRegex(ValueError, "systemd"):
                self.helper.preflight()

    def test_nowayout_refused(self):
        with patch.object(self.helper, "command", side_effect=[self.helper.ROOT_UUID, "0"]), \
             patch.object(self.helper.Path, "exists", return_value=False), \
             patch.object(self.helper, "read", side_effect=["sunxi-wdt", "1"]):
            with self.assertRaisesRegex(ValueError, "nowayout"):
                self.helper.preflight()

    def test_failed_expiry_is_bounded_and_disarmed(self):
        with patch.object(self.helper, "preflight", return_value={"boot_id": "test"}), \
             patch.object(self.helper.os, "open", return_value=80), \
             patch.object(self.helper.fcntl, "ioctl"), \
             patch.object(self.helper.time, "sleep") as sleep, \
             patch.object(self.helper, "disarm") as disarm:
            self.assertEqual(self.helper.expire(16), 1)
            sleep.assert_called_with(24)
            disarm.assert_called_once_with(80)

    def test_ioctl_failure_also_disarms(self):
        with patch.object(self.helper, "preflight", return_value={}), \
             patch.object(self.helper.os, "open", return_value=80), \
             patch.object(self.helper.fcntl, "ioctl", side_effect=OSError("ioctl failed")), \
             patch.object(self.helper, "disarm") as disarm:
            with self.assertRaises(OSError):
                self.helper.expire(16)
            disarm.assert_called_once_with(80)


class SdioClockTests(unittest.TestCase):
    def run_helper(self, rate=None, register="0x80000000"):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            state = base / "register"
            state.write_text(register)
            ios = base / "ios"
            if rate is not None:
                ios.write_text(f"actual clock:\t{rate} Hz\n")
            devmem = base / "devmem"
            executable(devmem, f'''#!/bin/sh
if [ "$#" = 3 ]; then printf '%s' "$3" > '{state}'; else cat '{state}'; fi
''')
            result = subprocess.run(["sh", str(ROOT / "scripts/a733-sdio-clock.sh")],
                                    env={**os.environ, "DEVMEM": str(devmem),
                                         "A733_SDIO_IOS": str(ios)},
                                    capture_output=True, text=True, timeout=5)
            return result, state.read_text()

    def test_native_clock_does_not_touch_register(self):
        result, register = self.run_helper(rate=46153845, register="0x82000002")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(register, "0x82000002")
        self.assertIn("no register override", result.stdout)

    def test_legacy_known_clock_is_updated(self):
        result, register = self.run_helper(rate=12000000)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(register, "0x81000003")

    def test_unexpected_register_remains_untouched(self):
        result, register = self.run_helper(register="0x82000002")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(register, "0x82000002")

    def test_malformed_rate_does_not_bypass_register_guard(self):
        result, register = self.run_helper(rate="invalid", register="0x82000002")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(register, "0x82000002")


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
        self.image.write_bytes(b"\0" * 56 + b"ARM\x64" + b"\0" * 4 + f"Linux version {RELEASE} (test)".encode())
        self.dtb = self.kernel / f"arch/arm64/boot/dts/allwinner/{DTB}"
        self.dtb.write_bytes(bytes.fromhex("d00dfeed00000028") + b"\0" * 32)
        self.checker = load_checker()
        write_metadata(self.kernel, "trial")
        self.set_config("\n".join(sorted(self.checker.REQUIRED_CONFIG | {min(g) for g in self.checker.REQUIRED_ANY})) + "\n")
        self.magic = [RELEASE + " SMP mod_unload aarch64", RELEASE + " SMP mod_unload aarch64"]

    def set_config(self, text):
        (self.kernel / ".config").write_text(text)
        header = self.image.read_bytes().split(b"IKCFG_ST", 1)[0]
        self.image.write_bytes(header + b"IKCFG_ST" + gzip.compress(text.encode()) + b"IKCFG_ED")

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

    def test_module_order_must_include_both_modules(self):
        (self.kernel / "modules.order").write_text("drivers/aic8800_core.ko\n")
        with self.assertRaises(ValueError):
            self.validate()

    def test_wrong_image_release(self):
        self.image.write_bytes(self.image.read_bytes().replace(RELEASE.encode(), b"7.1.3-old"))
        with self.assertRaises(ValueError):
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
        # Relocate fixed production paths in a test-only copy. No production
        # path override or environment escape hatch is added to the installer.
        source = (ROOT / "scripts/a733-ota-commit.sh").read_text()
        source = source.replace("BOOT=/boot", f"BOOT={self.boot}")
        source = source.replace("MARKER_DEVICE=/dev/mmcblk0", f"MARKER_DEVICE={self.marker}")
        source = source.replace("MARKER_PARTITION=/sys/class/block/mmcblk0/mmcblk0p1/start",
                                f"MARKER_PARTITION={self.partition}")
        source = source.replace("/lib/modules/", str(self.base / "modules") + "/")
        source = source.replace("/dev/kmsg", str(self.base / "kmsg"))
        self.script = self.base / "commit.sh"
        self.script.write_text(source)
        executable(self.bin / "cat", f'#!/bin/sh\nif [ "$1" = /proc/cmdline ]; then /usr/bin/cat "{self.cmdline}"; else /usr/bin/cat "$@"; fi\n')
        executable(self.bin / "uname", f"#!/bin/sh\necho {RELEASE}\n")
        executable(self.bin / "findmnt", '#!/bin/sh\necho "${TEST_ROOT_SOURCE:-/dev/mmcblk0p1}"\n')
        executable(self.bin / "wpa_cli", '#!/bin/sh\n[ "${TEST_UNHEALTHY:-0}" = 0 ] && echo wpa_state=COMPLETED\n')
        executable(self.bin / "ip", '#!/bin/sh\ncase "$*" in *addr*) echo "inet 192.0.2.2/24" ;; *) echo "default via 192.0.2.1 dev wlan0" ;; esac\n')
        executable(self.bin / "sync", f'#!/bin/sh\necho "sync:$(sha256sum "{self.boot}/Image" | cut -d" " -f1):$(od -An -tx1 -N4 "{self.marker}" | xargs)" >> "{self.events}"\n[ "${{TEST_FAIL_SYNC:-0}}" = 0 ]\n')
        executable(self.bin / "dd", f'#!/usr/bin/env python3\nimport os, sys\nwith open("{self.events}", "a") as log: log.write("marker-clear\\n")\nos.execv("/usr/bin/dd", ["dd", *[arg for arg in sys.argv[1:] if not arg.startswith("seek=")]])\n')
        executable(self.bin / "systemd-cat", '#!/bin/sh\n/usr/bin/cat >/dev/null\n')
        executable(self.bin / "sleep", '#!/bin/sh\nexit 0\n')
        for name in ("systemctl", "reboot"):
            executable(self.bin / name, f'#!/bin/sh\necho "{name}:$*" >> "{self.events}"\n')
        self.env = {**os.environ, "PATH": str(self.bin) + ":" + os.environ["PATH"],
                    "A733_OTA_HEALTH_TIMEOUT": "1"}

    def run_commit(self, **environment):
        return subprocess.run(["sh", str(self.script)], env={**self.env, **environment},
                              capture_output=True, text=True, timeout=10)

    def guarded(self):
        self.assertEqual(self.marker.read_bytes()[:4], bytes.fromhex("a733025a"))
        self.assertTrue((self.ota / "pending").exists())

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
        source = source.replace('[[ $EUID -eq 0 ]]', 'true')
        source = source.replace('[[ -b $DISK ]]', '[[ -f $DISK ]]')
        source = source.replace('[[ -b $ROOT_SOURCE ]]', '[[ -f $ROOT_SOURCE ]]')
        source = source.replace('/sys/class/block/$ROOT_PART_NAME/start', str(self.base / "start"))
        # Artifact-format validation is tested separately above; these tests
        # exercise installer transactions with deliberately tiny fixture files.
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
        executable(self.bin / "lsblk", '#!/bin/sh\ncase "$*" in *TYPE*) echo disk ;; *PKNAME*) echo testdisk ;; *PARTN*) echo 1 ;; esac\n')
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
    # Reuse the fake-card fixtures, but run only the SSH heredoc transaction.
    # No SSH connection is made and fixed board paths are relocated locally.
    def run_remote(self, self_test=False, supplied_pair=False, missing_pair=False,
                   expected_magic="7.1.3-rollback SMP aarch64", stale_image=False, **environment):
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
        for name in ("core", "sdio"):
            origin = self.rollback / f"aic8800_{name}.ko"
            if supplied_pair:
                (stage / f"rollback-aic8800_{name}.ko").write_bytes(origin.read_bytes())
            elif not missing_pair:
                (rollback_dir / f"aic8800_{name}.ko").write_bytes(origin.read_bytes())
        source = (ROOT / "scripts/deploy-a733-ota.sh").read_text().split("<<'REMOTE'\n", 1)[1].split("\nREMOTE", 1)[0]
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

    def test_missing_rollback_metadata_refused_before_writes(self):
        (self.old_metadata / "modules.builtin.modinfo").unlink()
        before = self.snapshot()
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
        self.assertEqual((self.rootfs / "lib/modules/7.1.3-rollback/extra/aic8800_core.ko").read_bytes(), b"core")

    def test_stage_has_matching_trial_and_retained_pairs(self):
        result = self.run_remote()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.marker(), bytes.fromhex("a733015a"))
        self.assertTrue((self.boot / "a733-ota/pending").exists())
        self.assertEqual((self.rootfs / f"lib/modules/{RELEASE}/extra/aic8800_core.ko").read_bytes(), b"new-core")
        self.assertEqual((self.rootfs / "lib/modules/7.1.3-rollback/extra/aic8800_core.ko").read_bytes(), b"core")

    def test_supplied_rollback_pair_is_installed(self):
        result = self.run_remote(supplied_pair=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.rootfs / "lib/modules/7.1.3-rollback/extra/aic8800_core.ko").read_bytes(), b"core")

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


class UartTests(unittest.TestCase):
    def test_receive_only_capture_sends_no_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            master, slave = pty.openpty()
            try:
                log = Path(directory) / "uart.log"
                process = subprocess.Popen(["python3", str(ROOT / "tools/a733-uart.py"),
                    "listen", "--device", os.ttyname(slave), "--duration", "0.4",
                    "--log", str(log)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                try:
                    deadline = time.monotonic() + 3
                    while not log.exists() and time.monotonic() < deadline:
                        time.sleep(0.01)
                    payload = b"boot-test\r\n\x00\xff"
                    os.write(master, payload)
                    stdout, stderr = process.communicate(timeout=4)
                    self.assertEqual(process.returncode, 0, stderr)
                    self.assertEqual(stdout, payload)
                    self.assertEqual(log.with_suffix(".raw").read_bytes(), payload)
                    os.set_blocking(master, False)
                    with self.assertRaises(BlockingIOError):
                        os.read(master, 100)
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.wait()
            finally:
                os.close(master)
                os.close(slave)

    def test_reconnect_wait_obeys_total_duration(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(["python3", str(ROOT / "tools/a733-uart.py"),
                "listen", "--device", str(Path(directory) / "missing"), "--reconnect",
                "--duration", "0.1"], capture_output=True, timeout=3)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
