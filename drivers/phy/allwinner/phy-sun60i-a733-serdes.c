// SPDX-License-Identifier: GPL-2.0-only
/*
 * Allwinner A733 SerDes subsystem
 *
 * The subsystem control block holds the bus gates of the USB 3.1
 * controller and the reset of its dedicated USB2 PHY; these are exposed
 * as clock and reset providers. Combo PHY 0 is driven as a fixed-host
 * USB 3 lane. DisplayPort and the PCIe/USB combo PHY 1 are not supported.
 *
 * Register sequences follow the shipped Orange Pi 4 Pro kernel image
 * (SHA256 fa1f28e4e6b53dc5976e626d3d104f5ac94255bd2df3e5e676ebba50eab81f9a).
 */

#include <linux/bits.h>
#include <linux/clk.h>
#include <linux/clk-provider.h>
#include <linux/delay.h>
#include <linux/io.h>
#include <linux/iopoll.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/phy/phy.h>
#include <linux/platform_device.h>
#include <linux/pm.h>
#include <linux/regulator/consumer.h>
#include <linux/reset.h>
#include <linux/reset-controller.h>
#include <linux/spinlock.h>

#include <dt-bindings/phy/phy-sun60i-a733-serdes.h>

/* Subsystem control block */
#define SYS_USB_CTRL			0x08
#define SYS_USB2_PHY_RSTN		BIT(4)
#define SYS_USB3_HCLK_EN		BIT(16)
#define SYS_USB3_ACLK_EN		BIT(17)

/* Combo PHY 0 wrapper */
#define COMBO_RESET			0x000
#define COMBO_PHY_RSTN			BIT(0)
#define COMBO_PIPE_RSTN			BIT(4)
#define COMBO_DP_RSTN			BIT(8)
#define COMBO_ORIENTATION		BIT(12)
#define COMBO_CLK_CTRL			0x004
#define COMBO_USB_CLK_EN		(BIT(24) | BIT(20) | BIT(0))
#define COMBO_POWER			0x008
#define COMBO_POWER_DOWN_1		BIT(1)
#define COMBO_POWER_DOWN_0		BIT(0)
#define COMBO_REQUEST			0x00c
#define COMBO_REQUEST_EN		BIT(0)
#define COMBO_REQUEST_MODE		GENMASK(9, 4)
#define COMBO_REQUEST_MODE_USB		BIT(4)
#define COMBO_STATUS			0x900
#define COMBO_PMA_READY			BIT(0)

/* Common block shared by the combo PHYs */
#define COMMON_LANE_CTRL		0x004
#define COMMON_LANE_CTRL_COMBO0		0xff1
#define COMMON_CLK_DIS0			0x100
#define COMMON_CLK_DIS1			0x104
#define COMMON_CLK_DIS_COMBO0		GENMASK(3, 0)

/*
 * Combo PHY 0 PMA, 16-bit registers at byte offsets. The shipped image
 * clears this field when the PMA is slow to report ready, and sets it
 * again on power-down; its meaning is not documented.
 */
#define PMA_OVERRIDE			0x18010
#define PMA_OVERRIDE_FIELD		GENMASK(11, 8)

struct sun60i_serdes_pma_setting {
	u32 offset;
	u16 value;
};

#include "phy-sun60i-a733-serdes-usb3-profile.h"

struct sun60i_serdes {
	struct device *dev;
	void __iomem *sys;
	void __iomem *combo0;
	void __iomem *common;
	void __iomem *pma0;
	struct clk *cfg_clk;
	struct clk *ref_clk;
	struct phy *usb3_phy;
	struct reset_controller_dev rcdev;
	struct clk_hw_onecell_data *clk_data;
	/* Protects the shared subsystem control register. */
	spinlock_t lock;
	u32 saved_usb_ctrl;
};

static void sun60i_serdes_rmw(void __iomem *reg, u32 clear, u32 set)
{
	writel((readl(reg) & ~clear) | set, reg);
}

/*
 * Reset controller: the DWC3 USB2 PHY reset is active low in the
 * subsystem control register.
 */
static struct sun60i_serdes *to_serdes(struct reset_controller_dev *rcdev)
{
	return container_of(rcdev, struct sun60i_serdes, rcdev);
}

static int sun60i_serdes_reset_update(struct reset_controller_dev *rcdev,
				      unsigned long id, bool assert)
{
	struct sun60i_serdes *serdes = to_serdes(rcdev);
	unsigned long flags;

	if (id != SERDES_RST_USB2_PHY)
		return -EINVAL;

	spin_lock_irqsave(&serdes->lock, flags);
	sun60i_serdes_rmw(serdes->sys + SYS_USB_CTRL,
			  assert ? SYS_USB2_PHY_RSTN : 0,
			  assert ? 0 : SYS_USB2_PHY_RSTN);
	spin_unlock_irqrestore(&serdes->lock, flags);

	return 0;
}

static int sun60i_serdes_reset_assert(struct reset_controller_dev *rcdev,
				      unsigned long id)
{
	return sun60i_serdes_reset_update(rcdev, id, true);
}

static int sun60i_serdes_reset_deassert(struct reset_controller_dev *rcdev,
					unsigned long id)
{
	return sun60i_serdes_reset_update(rcdev, id, false);
}

static int sun60i_serdes_reset_status(struct reset_controller_dev *rcdev,
				      unsigned long id)
{
	struct sun60i_serdes *serdes = to_serdes(rcdev);

	if (id != SERDES_RST_USB2_PHY)
		return -EINVAL;

	return !(readl(serdes->sys + SYS_USB_CTRL) & SYS_USB2_PHY_RSTN);
}

static const struct reset_control_ops sun60i_serdes_reset_ops = {
	.assert		= sun60i_serdes_reset_assert,
	.deassert	= sun60i_serdes_reset_deassert,
	.status		= sun60i_serdes_reset_status,
};

/* Combo PHY 0, USB 3 function */
static void sun60i_serdes_usb3_clk_set(struct sun60i_serdes *serdes, bool on)
{
	if (on) {
		sun60i_serdes_rmw(serdes->combo0 + COMBO_CLK_CTRL, 0,
				  COMBO_USB_CLK_EN);
		sun60i_serdes_rmw(serdes->common + COMMON_CLK_DIS0,
				  COMMON_CLK_DIS_COMBO0, 0);
		sun60i_serdes_rmw(serdes->common + COMMON_CLK_DIS1,
				  COMMON_CLK_DIS_COMBO0, 0);
	} else {
		sun60i_serdes_rmw(serdes->combo0 + COMBO_CLK_CTRL,
				  COMBO_USB_CLK_EN, 0);
		sun60i_serdes_rmw(serdes->common + COMMON_CLK_DIS0, 0,
				  COMMON_CLK_DIS_COMBO0);
		sun60i_serdes_rmw(serdes->common + COMMON_CLK_DIS1, 0,
				  COMMON_CLK_DIS_COMBO0);
	}
}

static void sun60i_serdes_usb3_power_set(struct sun60i_serdes *serdes, bool on)
{
	/* The two power-down controls are always changed in this order. */
	if (on) {
		sun60i_serdes_rmw(serdes->combo0 + COMBO_POWER,
				  COMBO_POWER_DOWN_1, 0);
		sun60i_serdes_rmw(serdes->combo0 + COMBO_POWER,
				  COMBO_POWER_DOWN_0, 0);
	} else {
		sun60i_serdes_rmw(serdes->combo0 + COMBO_POWER, 0,
				  COMBO_POWER_DOWN_1);
		sun60i_serdes_rmw(serdes->combo0 + COMBO_POWER, 0,
				  COMBO_POWER_DOWN_0);
	}
}

static void sun60i_serdes_usb3_load_profile(struct sun60i_serdes *serdes)
{
	unsigned int i;

	/* Fixed Type-A wiring: normal orientation. */
	sun60i_serdes_rmw(serdes->combo0 + COMBO_RESET, COMBO_ORIENTATION, 0);

	for (i = 0; i < ARRAY_SIZE(sun60i_serdes_usb3_profile); i++)
		writew(sun60i_serdes_usb3_profile[i].value,
		       serdes->pma0 + sun60i_serdes_usb3_profile[i].offset);
}

static int sun60i_serdes_usb3_reset_release(struct sun60i_serdes *serdes)
{
	void __iomem *reset = serdes->combo0 + COMBO_RESET;
	void __iomem *request = serdes->combo0 + COMBO_REQUEST;
	void __iomem *status = serdes->combo0 + COMBO_STATUS;
	u32 val;
	int ret;

	sun60i_serdes_rmw(reset, COMBO_PHY_RSTN, 0);
	usleep_range(1000, 2000);
	sun60i_serdes_rmw(reset, 0, COMBO_PHY_RSTN);

	sun60i_serdes_rmw(serdes->common + COMMON_LANE_CTRL, 0,
			  COMMON_LANE_CTRL_COMBO0);
	ret = readl_poll_timeout(reset, val, val & COMBO_PHY_RSTN, 1, 1000);
	if (ret)
		return ret;
	usleep_range(1000, 2000);

	sun60i_serdes_rmw(reset, 0, COMBO_PIPE_RSTN);

	sun60i_serdes_rmw(request, 0, COMBO_REQUEST_EN);
	ret = readl_poll_timeout(request, val, val & COMBO_REQUEST_EN, 1, 1000);
	if (ret)
		return ret;
	sun60i_serdes_rmw(request, COMBO_REQUEST_MODE, COMBO_REQUEST_MODE_USB);

	sun60i_serdes_rmw(reset, 0, COMBO_DP_RSTN);

	if (!(readl(status) & COMBO_PMA_READY)) {
		usleep_range(10000, 11000);
		writew(readw(serdes->pma0 + PMA_OVERRIDE) & ~PMA_OVERRIDE_FIELD,
		       serdes->pma0 + PMA_OVERRIDE);
	}

	return readl_poll_timeout(status, val, val & COMBO_PMA_READY, 5, 5000);
}

static void sun60i_serdes_usb3_reset_assert(struct sun60i_serdes *serdes)
{
	void __iomem *reset = serdes->combo0 + COMBO_RESET;
	void __iomem *request = serdes->combo0 + COMBO_REQUEST;

	sun60i_serdes_rmw(serdes->common + COMMON_LANE_CTRL, 0,
			  COMMON_LANE_CTRL_COMBO0);
	usleep_range(1000, 2000);

	sun60i_serdes_rmw(reset, COMBO_PIPE_RSTN, 0);
	sun60i_serdes_rmw(request, COMBO_REQUEST_EN, 0);
	sun60i_serdes_rmw(request, COMBO_REQUEST_MODE, 0);
	sun60i_serdes_rmw(reset, COMBO_DP_RSTN, 0);

	if (!(readl(serdes->combo0 + COMBO_STATUS) & COMBO_PMA_READY)) {
		usleep_range(10000, 11000);
		writew(readw(serdes->pma0 + PMA_OVERRIDE) | PMA_OVERRIDE_FIELD,
		       serdes->pma0 + PMA_OVERRIDE);
	}
}

static int sun60i_serdes_usb3_init(struct phy *phy)
{
	struct sun60i_serdes *serdes = phy_get_drvdata(phy);
	int ret;

	ret = clk_prepare_enable(serdes->cfg_clk);
	if (ret)
		return ret;

	ret = clk_prepare_enable(serdes->ref_clk);
	if (ret)
		goto err_disable_cfg;

	sun60i_serdes_usb3_power_set(serdes, true);
	sun60i_serdes_usb3_clk_set(serdes, true);
	sun60i_serdes_usb3_load_profile(serdes);

	ret = sun60i_serdes_usb3_reset_release(serdes);
	if (ret) {
		dev_err(serdes->dev, "USB3 PMA not ready: %d\n", ret);
		goto err_power_down;
	}

	return 0;

err_power_down:
	sun60i_serdes_usb3_clk_set(serdes, false);
	sun60i_serdes_usb3_reset_assert(serdes);
	sun60i_serdes_usb3_power_set(serdes, false);
	sun60i_serdes_rmw(serdes->combo0 + COMBO_RESET, COMBO_PHY_RSTN, 0);
	clk_disable_unprepare(serdes->ref_clk);
err_disable_cfg:
	clk_disable_unprepare(serdes->cfg_clk);
	return ret;
}

static int sun60i_serdes_usb3_exit(struct phy *phy)
{
	struct sun60i_serdes *serdes = phy_get_drvdata(phy);

	sun60i_serdes_usb3_clk_set(serdes, false);
	sun60i_serdes_usb3_reset_assert(serdes);
	sun60i_serdes_usb3_power_set(serdes, false);
	sun60i_serdes_rmw(serdes->combo0 + COMBO_RESET, COMBO_PHY_RSTN, 0);

	clk_disable_unprepare(serdes->ref_clk);
	clk_disable_unprepare(serdes->cfg_clk);

	return 0;
}

static int sun60i_serdes_usb3_set_mode(struct phy *phy, enum phy_mode mode,
				       int submode)
{
	/* Only the fixed host wiring is supported. */
	return mode == PHY_MODE_USB_HOST || mode == PHY_MODE_USB_HOST_SS ?
	       0 : -EINVAL;
}

static const struct phy_ops sun60i_serdes_usb3_ops = {
	.init		= sun60i_serdes_usb3_init,
	.exit		= sun60i_serdes_usb3_exit,
	.set_mode	= sun60i_serdes_usb3_set_mode,
	.owner		= THIS_MODULE,
};

static struct phy *sun60i_serdes_xlate(struct device *dev,
				       const struct of_phandle_args *args)
{
	struct sun60i_serdes *serdes = dev_get_drvdata(dev);

	if (args->args[0] != SERDES_PHY_COMBO0_USB3)
		return ERR_PTR(-EINVAL);

	return serdes->usb3_phy;
}

static int sun60i_serdes_register_clocks(struct sun60i_serdes *serdes)
{
	static const struct {
		const char *name;
		const char *parent;
		u8 bit;
	} gates[] = {
		[SERDES_CLK_USB3_HCLK] = { "serdes-usb3-hclk", "bus", 16 },
		[SERDES_CLK_USB3_ACLK] = { "serdes-usb3-aclk", "mbus", 17 },
	};
	struct device *dev = serdes->dev;
	unsigned int i;

	serdes->clk_data = devm_kzalloc(dev, struct_size(serdes->clk_data, hws,
							 ARRAY_SIZE(gates)),
					GFP_KERNEL);
	if (!serdes->clk_data)
		return -ENOMEM;
	serdes->clk_data->num = ARRAY_SIZE(gates);

	for (i = 0; i < ARRAY_SIZE(gates); i++) {
		struct clk_parent_data parent = { .fw_name = gates[i].parent };
		struct clk_hw *hw;

		hw = devm_clk_hw_register_gate_parent_data(dev, gates[i].name,
							   &parent, 0,
							   serdes->sys + SYS_USB_CTRL,
							   gates[i].bit, 0,
							   &serdes->lock);
		if (IS_ERR(hw))
			return PTR_ERR(hw);
		serdes->clk_data->hws[i] = hw;
	}

	return devm_of_clk_add_hw_provider(dev, of_clk_hw_onecell_get,
					   serdes->clk_data);
}

static int sun60i_serdes_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct phy_provider *provider;
	struct sun60i_serdes *serdes;
	struct reset_control *reset;
	struct clk *clk;
	int ret;

	serdes = devm_kzalloc(dev, sizeof(*serdes), GFP_KERNEL);
	if (!serdes)
		return -ENOMEM;
	serdes->dev = dev;
	spin_lock_init(&serdes->lock);
	platform_set_drvdata(pdev, serdes);

	serdes->sys = devm_platform_ioremap_resource_byname(pdev, "sys");
	if (IS_ERR(serdes->sys))
		return PTR_ERR(serdes->sys);
	serdes->combo0 = devm_platform_ioremap_resource_byname(pdev, "combo0");
	if (IS_ERR(serdes->combo0))
		return PTR_ERR(serdes->combo0);
	serdes->common = devm_platform_ioremap_resource_byname(pdev, "common");
	if (IS_ERR(serdes->common))
		return PTR_ERR(serdes->common);
	serdes->pma0 = devm_platform_ioremap_resource_byname(pdev, "combo0-pma");
	if (IS_ERR(serdes->pma0))
		return PTR_ERR(serdes->pma0);

	serdes->cfg_clk = devm_clk_get(dev, "cfg");
	if (IS_ERR(serdes->cfg_clk))
		return dev_err_probe(dev, PTR_ERR(serdes->cfg_clk),
				     "failed to get cfg clock\n");
	serdes->ref_clk = devm_clk_get(dev, "ref");
	if (IS_ERR(serdes->ref_clk))
		return dev_err_probe(dev, PTR_ERR(serdes->ref_clk),
				     "failed to get ref clock\n");

	ret = devm_regulator_get_enable(dev, "vdd18");
	if (ret)
		return dev_err_probe(dev, ret, "failed to enable 1.8 V supply\n");

	/* Register access needs the bus clocks and the subsystem reset. */
	clk = devm_clk_get_enabled(dev, "bus");
	if (IS_ERR(clk))
		return dev_err_probe(dev, PTR_ERR(clk), "failed to get bus clock\n");
	clk = devm_clk_get_enabled(dev, "mbus");
	if (IS_ERR(clk))
		return dev_err_probe(dev, PTR_ERR(clk), "failed to get mbus clock\n");
	reset = devm_reset_control_get_exclusive_deasserted(dev, NULL);
	if (IS_ERR(reset))
		return dev_err_probe(dev, PTR_ERR(reset), "failed to get reset\n");

	ret = sun60i_serdes_register_clocks(serdes);
	if (ret)
		return dev_err_probe(dev, ret, "failed to register clocks\n");

	serdes->rcdev.ops = &sun60i_serdes_reset_ops;
	serdes->rcdev.owner = THIS_MODULE;
	serdes->rcdev.of_node = dev->of_node;
	serdes->rcdev.nr_resets = 1;
	serdes->rcdev.dev = dev;
	ret = devm_reset_controller_register(dev, &serdes->rcdev);
	if (ret)
		return dev_err_probe(dev, ret, "failed to register resets\n");

	serdes->usb3_phy = devm_phy_create(dev, NULL, &sun60i_serdes_usb3_ops);
	if (IS_ERR(serdes->usb3_phy))
		return dev_err_probe(dev, PTR_ERR(serdes->usb3_phy),
				     "failed to create USB3 PHY\n");
	phy_set_drvdata(serdes->usb3_phy, serdes);

	provider = devm_of_phy_provider_register(dev, sun60i_serdes_xlate);
	return PTR_ERR_OR_ZERO(provider);
}

/*
 * The gate and reset bits are not otherwise restored if the subsystem
 * loses state across system sleep; the PHY is reinitialized by its user.
 */
static int sun60i_serdes_suspend_noirq(struct device *dev)
{
	struct sun60i_serdes *serdes = dev_get_drvdata(dev);

	serdes->saved_usb_ctrl = readl(serdes->sys + SYS_USB_CTRL);

	return 0;
}

static int sun60i_serdes_resume_noirq(struct device *dev)
{
	struct sun60i_serdes *serdes = dev_get_drvdata(dev);

	if (readl(serdes->sys + SYS_USB_CTRL) != serdes->saved_usb_ctrl)
		writel(serdes->saved_usb_ctrl, serdes->sys + SYS_USB_CTRL);

	return 0;
}

static const struct dev_pm_ops sun60i_serdes_pm_ops = {
	NOIRQ_SYSTEM_SLEEP_PM_OPS(sun60i_serdes_suspend_noirq,
				  sun60i_serdes_resume_noirq)
};

static const struct of_device_id sun60i_serdes_of_match[] = {
	{ .compatible = "allwinner,sun60i-a733-serdes" },
	{ }
};
MODULE_DEVICE_TABLE(of, sun60i_serdes_of_match);

static struct platform_driver sun60i_serdes_driver = {
	.probe = sun60i_serdes_probe,
	.driver = {
		.name = "sun60i-a733-serdes",
		.of_match_table = sun60i_serdes_of_match,
		.pm = pm_sleep_ptr(&sun60i_serdes_pm_ops),
		/* Consumers hold clocks and resets of this provider. */
		.suppress_bind_attrs = true,
	},
};
module_platform_driver(sun60i_serdes_driver);

MODULE_DESCRIPTION("Allwinner A733 SerDes subsystem and combo PHY driver");
MODULE_LICENSE("GPL");
