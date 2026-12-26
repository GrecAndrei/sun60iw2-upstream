"""The generated files, the device trees and the patch export"""

import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from common import DTS, ROOT, load


class GeneratorTests(unittest.TestCase):
    def test_clock_drivers_are_current(self):
        result = subprocess.run(["python3", str(ROOT / "generators/generate_ccu.py"), "--check"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class ThermalTests(unittest.TestCase):
    """Run the calibration of the kernel driver with the fuses of the board."""

    HEADER = '''#include <assert.h>
#include <errno.h>
#include <stdint.h>
typedef uint16_t u16;
#define FT_TEMP_MASK 0xfff
#define TEMP_CALIB_MASK 0xfff
#define CALIBRATE_DEFAULT 0x800
#define SUN50I_H6_THS_TEMP_CALIB 0
struct device { int unused; };
struct ths_device;
struct ths_thermal_chip {
	int sensor_num;
	int (*calc_temp)(struct ths_device *tmdev, int id, int reg);
};
struct ths_device {
	struct device *dev;
	const struct ths_thermal_chip *chip;
	void *regmap;
};
static uint32_t regs[3];
static int writes, warnings;
#define dev_warn(dev, ...) ((void)(dev), warnings++)
static int regmap_update_bits(void *map, int reg, uint32_t mask, uint32_t val)
{
	(void)map;
	writes++;
	regs[reg / 4] = (regs[reg / 4] & ~mask) | (val & mask);
	return 0;
}
'''

    # The register values are those the vendor's kernel computes for these fuses
    MAIN = '''
int main(void)
{
	const struct ths_thermal_chip chip = {
		.sensor_num = 5, .calc_temp = sun60i_a733_calc_temp,
	};
	struct device dev = { 0 };
	struct ths_device tmdev = { .dev = &dev, .chip = &chip };
	u16 fuses[6] = { 0x30fc, 0x4c95, 0x9539, 0x8952, 0x0494, 0x0000 };
	u16 empty[6] = { 0 };
	u16 invalid[6] = { 300 };

	assert(sun60i_a733_ths_calibrate(&tmdev, empty, 12) == -EINVAL);
	assert(sun60i_a733_ths_calibrate(&tmdev, fuses, 8) == -EINVAL);
	assert(!writes);

	assert(!sun60i_a733_ths_calibrate(&tmdev, fuses, 12));
	assert(writes == 5 && !warnings);
	assert(regs[0] == 0x07dd07e4);
	assert(regs[1] == 0x07e307e4);
	assert(regs[2] == 0x000007d9);

	/* sensors without a value keep the default */
	writes = 0;
	assert(!sun60i_a733_ths_calibrate(&tmdev, invalid, 12));
	assert(!writes && warnings == 5);

	return 0;
}
'''

    def test_calibration(self):
        source = (ROOT / "drivers/thermal/sun8i_thermal.c").read_text()
        code = "".join(re.findall(r"#define SUN60I_A733_.*\n", source))
        for name in ("calc_temp", "ths_calibrate"):
            code += re.search(rf"static int sun60i_a733_{name}\(.*?\n\}}\n", source, re.S)[0]
        with tempfile.TemporaryDirectory() as directory:
            test = Path(directory) / "test"
            test.with_suffix(".c").write_text(self.HEADER + code + self.MAIN)
            for command in (["gcc", "-fsanitize=undefined", "-o", test, test.with_suffix(".c")], [test]):
                result = subprocess.run(command, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)


class IntegrationDefaultsTests(unittest.TestCase):
    def test_usb_bus_dependencies_and_ohci_oscillator_rate(self):
        text = (DTS / "sun60i-a733.dtsi").read_text()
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
        board = (DTS / "sun60i-a733-orangepi-4-pro-common.dtsi").read_text()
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
        soc = (DTS / "sun60i-a733.dtsi").read_text()
        for label in ("usb3", "dwc3_usb2_phy", "pck600", "serdes"):
            block = soc.split("\t" + label + ":", 1)[1].split("\n\t\t};", 1)[0]
            self.assertIn('status = "disabled";', block)
        self.assertIn('maximum-speed = "high-speed";', soc)
        self.assertIn('power-domains = <&pck600 PD_USB2>;', soc)
        self.assertIn('clock-names = "system", "msi", "hclk", "aclk";', soc)
        self.assertIn('clock-names = "bus_early", "ref", "suspend";', soc)
        self.assertIn('resets = <&serdes SERDES_RST_USB2_PHY>;', soc)

    def test_board_usb3_uses_serdes_without_laboratory_handoff(self):
        board = (DTS / "sun60i-a733-orangepi-4-pro.dts").read_text()
        self.assertIn("<&serdes SERDES_PHY_COMBO0_USB3>", board)
        self.assertIn("regulator-min-microvolt = <1800000>;", board)
        self.assertIn("regulator-max-microvolt = <1800000>;", board)
        for text in [board, (DTS / "sun60i-a733.dtsi").read_text()]:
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
        defconfig = load("generators/generate_defconfig.py")
        usb = defconfig.DEFCONFIG_SPEC["usb"]
        for key in ("CONFIG_USB_EHCI_HCD_PLATFORM", "CONFIG_USB_OHCI_HCD_PLATFORM",
                    "CONFIG_PHY_SUN4I_USB", "CONFIG_USB_STORAGE", "CONFIG_BLK_DEV_SD"):
            self.assertEqual(usb[key], "m", key)
        for key in ("CONFIG_EXTCON", "CONFIG_SCSI", "CONFIG_USB_HID", "CONFIG_INPUT_EVDEV",
                    "CONFIG_USB_XHCI_HCD", "CONFIG_USB_XHCI_PLATFORM", "CONFIG_USB_DWC3"):
            self.assertEqual(usb[key], "y", key)

    def test_installers_use_the_current_kernel(self):
        for name in ("deploy-a733-ota.sh", "deploy-a733-ota-offline.sh",
                     "install-aic8800-modules.sh"):
            text = (ROOT / "scripts" / name).read_text()
            self.assertIn("kernels/a733-v7.4", text)
            self.assertNotIn("kernels/a733-v7.2.9", text)
            self.assertNotIn("kernels/a733-v7.1.3", text)

    def test_status_names_the_current_kernel(self):
        text = (ROOT / "docs/status.md").read_text()
        self.assertIn("| `kernels/a733-v7.4` | kernel the board runs |", text)
        self.assertIn("Compared with `kernels/a733-v7.4`", text)
        self.assertIn("they only count for the\nexact files that they name", text)
        self.assertIn("archive/2026-12-22-linux-7.4-default.md", text)


class PatchSeriesPartitionTests(unittest.TestCase):
    def setUp(self):
        self.helper = load("scripts/export-a733-patch-series.py")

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


if __name__ == "__main__":
    unittest.main()
