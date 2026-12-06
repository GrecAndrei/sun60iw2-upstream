// SPDX-License-Identifier: GPL-2.0-only
/*
 * Exclusive, cold-start A733 combo0 USB3 trial. No DP/PCIe coexistence.
 * Register facts come from the shipped Image; this is not a BSP port.
 * Normal board DTs do not instantiate this driver. Suspend is unsupported.
 */
#include <linux/clk.h>
#include <linux/delay.h>
#include <linux/io.h>
#include <linux/iopoll.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/phy/phy.h>
#include <linux/platform_device.h>
#include <linux/pm.h>
#include <linux/slab.h>
#include <linux/suspend.h>

#define A733_PHY_RESET_N		BIT(0)
#define A733_PIPE_RESET_N	BIT(4)
#define A733_DP_RESET_N		BIT(8)
#define A733_ORIENTATION	BIT(12)
#define A733_RESET_MASK		(A733_PHY_RESET_N | A733_PIPE_RESET_N | A733_DP_RESET_N)
#define A733_CTRL_MASK		(A733_RESET_MASK | A733_ORIENTATION)
#define A733_REQUEST_MASK	(GENMASK(9, 4) | BIT(0))
#define A733_DP_CONVERSION	0x00000ff1
#define A733_PMA_READY		BIT(0)
#define A733_PMA_C008		0x18010

struct a733_pma_setting {
	u32 offset;
	u16 value;
};

#include "phy-sun60i-a733-combo0-usb3-profile.h"

enum a733_usb3_register {
	A733_RESET, A733_POWER, A733_REQUEST, A733_STATUS, A733_LANES, A733_PMA,
	A733_REGISTER_COUNT,
};

struct a733_combo0_usb3 {
	struct device *dev;
	struct clk_bulk_data clocks[2];
	void __iomem *reg[A733_REGISTER_COUNT];
	u32 saved_reset, saved_power, saved_request, saved_lanes;
	u16 saved_pma[ARRAY_SIZE(a733_usb3_profile)];
	u16 saved_c008;
	unsigned int written;
	bool initialized, poisoned;
};

static int a733_usb3_update(void __iomem *reg, u32 mask, u32 value)
{
	writel((readl(reg) & ~mask) | (value & mask), reg);
	return (readl(reg) & mask) == (value & mask) ? 0 : -EIO;
}

/*
 * CDB/XCVRC power overrides expose live input bits 10/8 alongside controls.
 * The guarded trial read 8700/8600 after writing 8200. Do not own those
 * input bits; verify and restore the control portion, not the live inputs.
 */
static u16 a733_usb3_pma_mask(u32 offset)
{
	return offset == 0x82 || offset == 0x8e ?
		(u16)~(BIT(10) | BIT(8)) : (u16)0xffff;
}

/* On uncertain cleanup retain access clocks and refuse retries until reset. */
static int a733_usb3_poison(struct a733_combo0_usb3 *data)
{
	data->poisoned = true;
	dev_err(data->dev, "A733_USB3_PHY restoration failed; clocks retained, reset required\n");
	return -EIO;
}

static int a733_usb3_restore(struct a733_combo0_usb3 *data)
{
	u32 status;
	int ret = 0;

	/* Do not rewrite analog parameters while a lane can still be active. */
	if (a733_usb3_update(data->reg[A733_RESET], A733_RESET_MASK, 0) ||
	    a733_usb3_update(data->reg[A733_REQUEST], A733_REQUEST_MASK, 0))
		return a733_usb3_poison(data);
	if (readl_poll_timeout(data->reg[A733_STATUS], status,
			       !(status & A733_PMA_READY), 5, 10000))
		return a733_usb3_poison(data);

	writew(data->saved_c008, data->reg[A733_PMA] + A733_PMA_C008);
	if (readw(data->reg[A733_PMA] + A733_PMA_C008) != data->saved_c008)
		ret = -EIO;
	while (data->written) {
		unsigned int i = --data->written;
		void __iomem *reg = data->reg[A733_PMA] + a733_usb3_profile[i].offset;
		u16 mask = a733_usb3_pma_mask(a733_usb3_profile[i].offset);

		writew((readw(reg) & ~mask) | (data->saved_pma[i] & mask), reg);
		if ((readw(reg) & mask) != (data->saved_pma[i] & mask))
			ret = -EIO;
	}
	if (a733_usb3_update(data->reg[A733_LANES], A733_DP_CONVERSION,
			     data->saved_lanes))
		ret = -EIO;
	if (a733_usb3_update(data->reg[A733_POWER], GENMASK(1, 0), data->saved_power))
		ret = -EIO;
	if (a733_usb3_update(data->reg[A733_REQUEST], A733_REQUEST_MASK,
			     data->saved_request))
		ret = -EIO;
	if (a733_usb3_update(data->reg[A733_RESET], A733_CTRL_MASK, data->saved_reset))
		ret = -EIO;
	if (ret)
		return a733_usb3_poison(data);
	data->initialized = false;
	clk_bulk_disable_unprepare(ARRAY_SIZE(data->clocks), data->clocks);
	dev_notice(data->dev, "A733_USB3_PHY restored cold state\n");
	return 0;
}

static int a733_usb3_init(struct phy *phy)
{
	struct a733_combo0_usb3 *data = phy_get_drvdata(phy);
	u32 status;
	unsigned int i;
	int ret;

	if (data->poisoned)
		return -EIO;
	ret = clk_bulk_prepare_enable(ARRAY_SIZE(data->clocks), data->clocks);
	if (ret)
		return ret;
	/* This checks the upstream oscillator vote, not a claimed PMA input rate. */
	if (clk_get_rate(data->clocks[1].clk) != 24000000) {
		ret = -EINVAL;
		goto disable;
	}
	data->saved_reset = readl(data->reg[A733_RESET]) & A733_CTRL_MASK;
	data->saved_request = readl(data->reg[A733_REQUEST]) & A733_REQUEST_MASK;
	status = readl(data->reg[A733_STATUS]);
	if ((data->saved_reset & A733_RESET_MASK) || data->saved_request ||
	    (status & A733_PMA_READY)) {
		ret = -EBUSY;
		goto disable;
	}
	data->saved_power = readl(data->reg[A733_POWER]) & GENMASK(1, 0);
	data->saved_lanes = readl(data->reg[A733_LANES]) & A733_DP_CONVERSION;
	data->saved_c008 = readw(data->reg[A733_PMA] + A733_PMA_C008);
	data->written = 0;
	/* Fixed upper Type-A wiring: NONE/NORMAL orientation. */
	ret = a733_usb3_update(data->reg[A733_RESET], A733_ORIENTATION, 0);
	if (ret)
		goto restore;
	ret = a733_usb3_update(data->reg[A733_POWER], GENMASK(1, 0), 0);
	if (ret)
		goto restore;
	/* CTRL1/PIPE map are already held by the separate control clock owner. */
	for (i = 0; i < ARRAY_SIZE(a733_usb3_profile); i++) {
		void __iomem *reg = data->reg[A733_PMA] + a733_usb3_profile[i].offset;
		u16 observed;
		u16 mask = a733_usb3_pma_mask(a733_usb3_profile[i].offset);

		data->saved_pma[i] = readw(reg);
		data->written++;
		writew((data->saved_pma[i] & ~mask) | (a733_usb3_profile[i].value & mask), reg);
		observed = readw(reg);
		if ((observed & mask) != (a733_usb3_profile[i].value & mask)) {
			dev_err(data->dev, "PMA offset=%#x expected=%04x observed=%04x\n",
				a733_usb3_profile[i].offset,
				a733_usb3_profile[i].value, observed);
			ret = -EIO;
		}
	}
	if (ret)
		goto restore;
	/* Shipped reset release, with fatal rather than warn-only readiness. */
	usleep_range(1000, 2000);
	ret = a733_usb3_update(data->reg[A733_RESET], A733_PHY_RESET_N, A733_PHY_RESET_N);
	if (ret)
		goto restore;
	ret = a733_usb3_update(data->reg[A733_LANES], A733_DP_CONVERSION,
			       A733_DP_CONVERSION);
	if (ret)
		goto restore;
	usleep_range(1000, 2000);
	ret = a733_usb3_update(data->reg[A733_RESET], A733_PIPE_RESET_N, A733_PIPE_RESET_N);
	if (ret)
		goto restore;
	ret = a733_usb3_update(data->reg[A733_REQUEST], BIT(0), BIT(0));
	if (ret)
		goto restore;
	ret = a733_usb3_update(data->reg[A733_REQUEST], GENMASK(9, 4), BIT(4));
	if (ret)
		goto restore;
	ret = a733_usb3_update(data->reg[A733_RESET], A733_DP_RESET_N, A733_DP_RESET_N);
	if (ret)
		goto restore;
	if (!(readl(data->reg[A733_STATUS]) & A733_PMA_READY)) {
		usleep_range(10000, 11000);
		writew(readw(data->reg[A733_PMA] + A733_PMA_C008) & ~GENMASK(11, 8),
		       data->reg[A733_PMA] + A733_PMA_C008);
	}
	ret = readl_poll_timeout(data->reg[A733_STATUS], status,
				status & A733_PMA_READY, 5, 5000);
	if (ret) {
		dev_err(data->dev, "A733_USB3_PHY PMA readiness timed out\n");
		goto restore;
	}
	data->initialized = true;
	dev_notice(data->dev, "A733_USB3_PHY ready status=%08x profile=shipped-normal\n", status);
	return 0;
restore:
	if (a733_usb3_restore(data))
		return -EIO;
	return ret;
disable:
	clk_bulk_disable_unprepare(ARRAY_SIZE(data->clocks), data->clocks);
	return ret;
}

static int a733_usb3_exit(struct phy *phy)
{
	struct a733_combo0_usb3 *data = phy_get_drvdata(phy);

	if (data->poisoned)
		return -EIO;
	return data->initialized ? a733_usb3_restore(data) : 0;
}

static int a733_usb3_set_mode(struct phy *phy, enum phy_mode mode, int submode)
{
	return mode == PHY_MODE_USB_HOST ? 0 : -EINVAL;
}

static const struct phy_ops a733_usb3_ops = {
	.init = a733_usb3_init,
	.exit = a733_usb3_exit,
	.set_mode = a733_usb3_set_mode,
	.owner = THIS_MODULE,
};

static int a733_usb3_probe(struct platform_device *pdev)
{
	static const resource_size_t addresses[] = {
		0x06c01000, 0x06c01008, 0x06c0100c, 0x06c01900, 0x06c06004, 0x06c80000,
	};
	struct device *dev = &pdev->dev;
	struct a733_combo0_usb3 *data;
	struct phy_provider *provider;
	struct phy *phy;
	unsigned int i;
	int ret;

	data = devm_kzalloc(dev, sizeof(*data), GFP_KERNEL);
	if (!data)
		return -ENOMEM;
	data->dev = dev;
	for (i = 0; i < A733_REGISTER_COUNT; i++) {
		struct resource *res = platform_get_resource(pdev, IORESOURCE_MEM, i);

		if (!res || res->start != addresses[i] ||
		    resource_size(res) != (i == A733_PMA ? 0x20000 : 4))
			return -EINVAL;
		data->reg[i] = devm_platform_ioremap_resource(pdev, i);
		if (IS_ERR(data->reg[i]))
			return PTR_ERR(data->reg[i]);
	}
	data->clocks[0].id = "control";
	data->clocks[1].id = "ref";
	ret = devm_clk_bulk_get(dev, ARRAY_SIZE(data->clocks), data->clocks);
	if (ret)
		return dev_err_probe(dev, ret, "missing PHY clock owners\n");
	phy = devm_phy_create(dev, NULL, &a733_usb3_ops);
	if (IS_ERR(phy))
		return PTR_ERR(phy);
	phy_set_drvdata(phy, data);
	provider = devm_of_phy_provider_register(dev, of_phy_simple_xlate);
	return PTR_ERR_OR_ZERO(provider);
}

static int a733_usb3_suspend(struct device *dev)
{
	if (pm_suspend_target_state == PM_SUSPEND_TO_IDLE)
		return 0;

	return -EBUSY;
}

static DEFINE_SIMPLE_DEV_PM_OPS(a733_usb3_pm, a733_usb3_suspend, NULL);

static const struct of_device_id a733_usb3_match[] = {
	{ .compatible = "allwinner,sun60i-a733-combo0-usb3-phy-lab" },
	{}
};
MODULE_DEVICE_TABLE(of, a733_usb3_match);

static struct platform_driver a733_usb3_driver = {
	.probe = a733_usb3_probe,
	.driver = {
		.name = "a733-combo0-usb3-phy-lab",
		.of_match_table = a733_usb3_match,
		.pm = pm_sleep_ptr(&a733_usb3_pm),
		.suppress_bind_attrs = true,
	},
};
builtin_platform_driver(a733_usb3_driver);
MODULE_DESCRIPTION("Exclusive A733 combo0 SuperSpeed PHY trial");
MODULE_LICENSE("GPL");
