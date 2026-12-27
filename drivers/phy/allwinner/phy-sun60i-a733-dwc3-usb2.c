// SPDX-License-Identifier: GPL-2.0-only
/*
 * Allwinner A733 DWC3 USB2 PHY
 *
 * The USB 3.1 controller has a USB2 PHY of its own. Its reset is part of the
 * SerDes subsystem. The PHY is set up while it is in reset.
 */

#include <linux/bits.h>
#include <linux/clk.h>
#include <linux/io.h>
#include <linux/mfd/syscon.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/phy/phy.h>
#include <linux/platform_device.h>
#include <linux/regmap.h>
#include <linux/reset.h>

#define PHY_CTRL		0x10
#define PHY_CTRL_SIDDQ		BIT(3)
/* Not documented, the vendor kernel sets these when it clears SIDDQ */
#define PHY_CTRL_ENABLE		(BIT(10) | BIT(5))
#define PHY_TUNE		0x18

/* Resistor calibration, shared with other PHYs */
#define RESCAL_CTRL		0x0
#define RESCAL_AUTO_EN		BIT(0)
#define RESCAL_MANUAL_MASK	GENMASK(5, 4)
#define RESCAL_USB2_MANUAL	BIT(10)
#define RESCAL_HDMI_MANUAL	BIT(12)
#define RESCAL_TRIM		0x8
#define RESCAL_USB2_TRIM	GENMASK(15, 8)
#define RESCAL_USB2_TRIM_VAL	0xc800

struct sun60i_dwc3_usb2_phy {
	void __iomem *base;
	struct regmap *rescal;
	struct clk *clk;
	struct reset_control *reset;
	u32 tuning;
};

static void sun60i_usb2_rmw(void __iomem *reg, u32 clear, u32 set)
{
	writel((readl(reg) & ~clear) | set, reg);
}

static int sun60i_usb2_phy_init(struct phy *phy)
{
	struct sun60i_dwc3_usb2_phy *data = phy_get_drvdata(phy);
	int ret;

	ret = clk_prepare_enable(data->clk);
	if (ret)
		return ret;

	ret = reset_control_assert(data->reset);
	if (ret)
		goto err_disable_clk;

	/* Manual USB2 resistor trim instead of automatic calibration. */
	ret = regmap_update_bits(data->rescal, RESCAL_CTRL,
				 RESCAL_AUTO_EN | RESCAL_USB2_MANUAL,
				 RESCAL_USB2_MANUAL);
	if (ret)
		goto err_disable_clk;
	ret = regmap_set_bits(data->rescal, RESCAL_TRIM, RESCAL_USB2_TRIM_VAL);
	if (ret)
		goto err_disable_clk;

	sun60i_usb2_rmw(data->base + PHY_CTRL, PHY_CTRL_SIDDQ, PHY_CTRL_ENABLE);
	writel(data->tuning, data->base + PHY_TUNE);

	/* Released last, after the tuning and calibration above. */
	ret = reset_control_deassert(data->reset);
	if (ret)
		goto err_disable_clk;

	return 0;

err_disable_clk:
	clk_disable_unprepare(data->clk);
	return ret;
}

static int sun60i_usb2_phy_exit(struct phy *phy)
{
	struct sun60i_dwc3_usb2_phy *data = phy_get_drvdata(phy);
	u32 mask, val;

	sun60i_usb2_rmw(data->base + PHY_CTRL, PHY_CTRL_ENABLE, PHY_CTRL_SIDDQ);
	reset_control_assert(data->reset);

	/* Return to automatic calibration unless another channel is manual. */
	if (!regmap_read(data->rescal, RESCAL_CTRL, &val)) {
		mask = RESCAL_USB2_MANUAL;
		if (!(val & (RESCAL_MANUAL_MASK | RESCAL_HDMI_MANUAL)))
			mask |= RESCAL_AUTO_EN;
		regmap_update_bits(data->rescal, RESCAL_CTRL, mask,
				   RESCAL_AUTO_EN);
	}
	regmap_clear_bits(data->rescal, RESCAL_TRIM, RESCAL_USB2_TRIM);

	clk_disable_unprepare(data->clk);

	return 0;
}

static int sun60i_usb2_phy_set_mode(struct phy *phy, enum phy_mode mode,
				    int submode)
{
	/* Only the fixed host wiring is supported. */
	return mode == PHY_MODE_USB_HOST ? 0 : -EINVAL;
}

static const struct phy_ops sun60i_usb2_phy_ops = {
	.init		= sun60i_usb2_phy_init,
	.exit		= sun60i_usb2_phy_exit,
	.set_mode	= sun60i_usb2_phy_set_mode,
	.owner		= THIS_MODULE,
};

static int sun60i_usb2_phy_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct sun60i_dwc3_usb2_phy *data;
	struct phy_provider *provider;
	struct phy *phy;
	int ret;

	data = devm_kzalloc(dev, sizeof(*data), GFP_KERNEL);
	if (!data)
		return -ENOMEM;

	data->base = devm_platform_ioremap_resource(pdev, 0);
	if (IS_ERR(data->base))
		return PTR_ERR(data->base);
	data->rescal = syscon_regmap_lookup_by_phandle(dev->of_node,
						       "allwinner,resistor-calibration");
	if (IS_ERR(data->rescal))
		return dev_err_probe(dev, PTR_ERR(data->rescal),
				     "failed to get resistor calibration registers\n");

	data->clk = devm_clk_get(dev, "calibration");
	if (IS_ERR(data->clk))
		return dev_err_probe(dev, PTR_ERR(data->clk),
				     "failed to get calibration clock\n");

	data->reset = devm_reset_control_get_exclusive(dev, NULL);
	if (IS_ERR(data->reset))
		return dev_err_probe(dev, PTR_ERR(data->reset),
				     "failed to get reset\n");

	ret = of_property_read_u32(dev->of_node, "allwinner,phy-tuning",
				   &data->tuning);
	if (ret)
		return dev_err_probe(dev, ret, "missing PHY tuning word\n");

	phy = devm_phy_create(dev, NULL, &sun60i_usb2_phy_ops);
	if (IS_ERR(phy))
		return PTR_ERR(phy);
	phy_set_drvdata(phy, data);

	provider = devm_of_phy_provider_register(dev, of_phy_simple_xlate);
	return PTR_ERR_OR_ZERO(provider);
}

static const struct of_device_id sun60i_usb2_phy_of_match[] = {
	{ .compatible = "allwinner,sun60i-a733-dwc3-usb2-phy" },
	{ }
};
MODULE_DEVICE_TABLE(of, sun60i_usb2_phy_of_match);

static struct platform_driver sun60i_usb2_phy_driver = {
	.probe = sun60i_usb2_phy_probe,
	.driver = {
		.name = "sun60i-a733-dwc3-usb2-phy",
		.of_match_table = sun60i_usb2_phy_of_match,
	},
};
module_platform_driver(sun60i_usb2_phy_driver);

MODULE_DESCRIPTION("Allwinner A733 DWC3 USB2 PHY driver");
MODULE_LICENSE("GPL");
