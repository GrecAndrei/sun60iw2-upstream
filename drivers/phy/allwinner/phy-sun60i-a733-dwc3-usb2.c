// SPDX-License-Identifier: GPL-2.0-only
/*
 * Experimental A733 DWC3 USB2 PHY, reconstructed from the shipped image.
 *
 * Calibration bit 0 is shared with the existing USB0/USB1 PHYs. This draft
 * reserves the calibration register window exclusively, saves its state,
 * and restores only the fields it changes. The calibration clock is held
 * for the built-in driver's lifetime, including while the DWC3 consumer is
 * detached. Multi-client calibration requires a separate shared provider
 * before this can become an upstream-ready implementation.
 */
#include <linux/bitfield.h>
#include <linux/clk.h>
#include <linux/io.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/phy/phy.h>
#include <linux/platform_device.h>
#include <linux/slab.h>

#define A733_PHY_CTRL		0x10
#define A733_PHY_TUNE		0x18
#define A733_PHY_SIDDQ		BIT(3)
#define A733_PHY_VBUS_VALID	BIT(5)
#define A733_PHY_OTG_DISABLE	BIT(10)
#define A733_PHY_CTRL_MASK	(A733_PHY_SIDDQ | A733_PHY_VBUS_VALID | \
				 A733_PHY_OTG_DISABLE)

/* Offsets within the reserved system-control calibration window. */
#define A733_CAL_CTRL		0x0
#define A733_CAL_TRIM		0x8
#define A733_CAL_ENABLE		BIT(0)
#define A733_CAL_USB2_MANUAL	BIT(10)
#define A733_CAL_CTRL_MASK	(A733_CAL_ENABLE | A733_CAL_USB2_MANUAL)
#define A733_CAL_USB2_TRIM	GENMASK(15, 8)

struct a733_dwc3_usb2_phy {
	void __iomem *base;
	void __iomem *calibration;
	u32 tuning;
	u32 saved_control;
	u32 saved_tuning;
	u32 saved_cal_control;
	u32 saved_cal_trim;
};

static void a733_usb2_update(void __iomem *reg, u32 mask, u32 value)
{
	u32 control = readl(reg);

	writel((control & ~mask) | (value & mask), reg);
}

static int a733_usb2_init(struct phy *phy)
{
	struct a733_dwc3_usb2_phy *data = phy_get_drvdata(phy);

	/* Generic PHY init counting serializes this single consumer instance. */
	data->saved_control = readl(data->base + A733_PHY_CTRL);
	data->saved_tuning = readl(data->base + A733_PHY_TUNE);
	data->saved_cal_control = readl(data->calibration + A733_CAL_CTRL);
	data->saved_cal_trim = readl(data->calibration + A733_CAL_TRIM);

	/* REXT mode 2: USB2 manual trim; preserve unrelated channel fields. */
	a733_usb2_update(data->calibration + A733_CAL_CTRL,
			 A733_CAL_CTRL_MASK, A733_CAL_USB2_MANUAL);
	a733_usb2_update(data->calibration + A733_CAL_TRIM,
			 A733_CAL_USB2_TRIM,
			 FIELD_PREP(A733_CAL_USB2_TRIM, 0xc8));
	a733_usb2_update(data->base + A733_PHY_CTRL, A733_PHY_CTRL_MASK,
			 A733_PHY_VBUS_VALID | A733_PHY_OTG_DISABLE);
	writel(data->tuning, data->base + A733_PHY_TUNE);

	return 0;
}

static int a733_usb2_exit(struct phy *phy)
{
	struct a733_dwc3_usb2_phy *data = phy_get_drvdata(phy);

	writel(data->saved_tuning, data->base + A733_PHY_TUNE);
	a733_usb2_update(data->base + A733_PHY_CTRL, A733_PHY_CTRL_MASK,
			 data->saved_control);
	a733_usb2_update(data->calibration + A733_CAL_TRIM,
			 A733_CAL_USB2_TRIM, data->saved_cal_trim);
	a733_usb2_update(data->calibration + A733_CAL_CTRL,
			 A733_CAL_CTRL_MASK, data->saved_cal_control);

	return 0;
}

static int a733_usb2_set_mode(struct phy *phy, enum phy_mode mode, int submode)
{
	/* This first draft implements only the fixed host wiring of this board. */
	return mode == PHY_MODE_USB_HOST ? 0 : -EINVAL;
}

static const struct phy_ops a733_usb2_ops = {
	.init = a733_usb2_init,
	.exit = a733_usb2_exit,
	.set_mode = a733_usb2_set_mode,
	.owner = THIS_MODULE,
};

static int a733_usb2_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct a733_dwc3_usb2_phy *data;
	struct phy_provider *provider;
	struct clk *calibration_clk;
	struct phy *phy;
	int ret;

	data = devm_kzalloc(dev, sizeof(*data), GFP_KERNEL);
	if (!data)
		return -ENOMEM;

	data->base = devm_platform_ioremap_resource_byname(pdev, "phy");
	if (IS_ERR(data->base))
		return PTR_ERR(data->base);
	data->calibration = devm_platform_ioremap_resource_byname(pdev, "calibration");
	if (IS_ERR(data->calibration))
		return PTR_ERR(data->calibration);

	ret = of_property_read_u32(dev->of_node, "allwinner,phy-tuning", &data->tuning);
	if (ret)
		return dev_err_probe(dev, ret, "missing PHY tuning word\n");

	phy = devm_phy_create(dev, NULL, &a733_usb2_ops);
	if (IS_ERR(phy))
		return PTR_ERR(phy);
	phy_set_drvdata(phy, data);

	/* No PHY or calibration register access happens in probe. */
	calibration_clk = devm_clk_get_enabled(dev, "calibration");
	if (IS_ERR(calibration_clk))
		return dev_err_probe(dev, PTR_ERR(calibration_clk),
				     "failed to hold shared calibration clock\n");

	provider = devm_of_phy_provider_register(dev, of_phy_simple_xlate);
	return PTR_ERR_OR_ZERO(provider);
}

static const struct of_device_id a733_usb2_of_match[] = {
	{ .compatible = "allwinner,sun60i-a733-dwc3-usb2-phy" },
	{ }
};
MODULE_DEVICE_TABLE(of, a733_usb2_of_match);

static struct platform_driver a733_usb2_driver = {
	.probe = a733_usb2_probe,
	.driver = {
		.name = "a733-dwc3-usb2-phy",
		.of_match_table = a733_usb2_of_match,
		/* Shared inherited-clock ownership forbids a live manual unbind. */
		.suppress_bind_attrs = true,
	},
};
builtin_platform_driver(a733_usb2_driver);

MODULE_DESCRIPTION("Experimental Allwinner A733 DWC3 USB2 PHY");
MODULE_LICENSE("GPL");
