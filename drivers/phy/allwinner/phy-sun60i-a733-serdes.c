// SPDX-License-Identifier: GPL-2.0-only
/*
 * Allwinner A733 SerDes subsystem
 *
 * The control block holds the bus gates of the USB 3.1 controller and the
 * reset of its USB2 PHY. Combo PHY 0 is only used as a USB 3 host lane and
 * combo PHY 1 as a PCIe lane. DisplayPort on combo PHY 0 and USB 3 on combo
 * PHY 1 are not supported.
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
#define SYS_PCIE_CTRL			0x04
#define SYS_PCIE_CLK_EN			GENMASK(18, 16)
#define SYS_USB_CTRL			0x08
#define SYS_USB2_PHY_RSTN		BIT(4)
#define SYS_USB3_HCLK_EN		16
#define SYS_USB3_ACLK_EN		17

#define SYS_CLK_GATING			0xf0
#define SYS_COMBO1_REF_AUTO_OFF_DIS	BIT(29)

/* Combo PHY wrapper */
#define COMBO_RESET			0x000
#define COMBO_PHY_RSTN			BIT(0)
#define COMBO_PIPE_RSTN			BIT(4)
#define COMBO_DP_RSTN			BIT(8)
#define COMBO_ORIENTATION		BIT(12)
#define COMBO_CLK_CTRL			0x004
#define COMBO_USB_CLK_EN		(BIT(24) | BIT(20) | BIT(0))
#define COMBO_PCIE_CLK_EN		(BIT(24) | BIT(20) | BIT(0))
#define COMBO_PCIE_REFCLK_OUT_EN	BIT(28)
#define COMBO_POWER			0x008
#define COMBO_POWER_DOWN_1		BIT(1)
#define COMBO_POWER_DOWN_0		BIT(0)
#define COMBO_REQUEST			0x00c
#define COMBO_REQUEST_EN		BIT(0)
#define COMBO_REQUEST_MODE		GENMASK(9, 4)
#define COMBO_REQUEST_MODE_USB		BIT(4)
#define COMBO_PCIE_LANE			0x100
#define COMBO_PCIE_LANE_MODE		GENMASK(5, 4)
#define COMBO_PCIE_LANE_EN		BIT(0)
#define COMBO_STATUS			0x900
#define COMBO_PMA_READY			BIT(0)

/* Common block shared by the combo PHYs */
#define COMMON_LANE_CTRL		0x004
#define COMMON_LANE_CTRL_COMBO0		0xff1
#define COMMON_CLK_DIS0			0x100
#define COMMON_CLK_DIS1			0x104
#define COMMON_CLK_DIS_COMBO0		GENMASK(3, 0)
#define COMMON_COMBO1_PIPE		0xc44
#define COMMON_COMBO1_PIPE_PCIE		BIT(0)

/*
 * Combo PHY 0 PMA. Not documented: the vendor kernel clears this field if
 * the PMA takes long to get ready, and sets it again on power-down.
 */
#define PMA_OVERRIDE			0x18010
#define PMA_OVERRIDE_FIELD		GENMASK(11, 8)

/*
 * Combo PHY 1 PMA, undocumented as well. The first three registers are
 * accessed as 32-bit words, the others as 16-bit ones.
 */
#define PMA_PCIE_CLK_SEL0		0x00098
#define PMA_PCIE_CLK_SEL1		0x000a8
#define PMA_PCIE_CLK_SEL2		0x000d8
#define PMA_PCIE_CLK_SEL		GENMASK(1, 0)
#define PMA_PCIE_CLK_SEL_REF		BIT(1)
#define PMA_PCIE_REFCLK_CFG		0x000a0
#define PMA_PCIE_REFCLK_CFG_VAL		0x0270
#define PMA_PCIE_REFCLK_CTRL		0x00098
#define PMA_PCIE_REFCLK_CTRL_EN		BIT(4)
#define PMA_PCIE_REFCLK_PAD		0x18000
#define PMA_PCIE_REFCLK_PAD_EN		BIT(0)

struct sun60i_serdes_pma_setting {
	u32 offset;
	u16 value;
};

/*
 * PMA settings for USB 3 in the normal orientation. The registers are not
 * documented, the values and their order are those the vendor kernel uses.
 */
static const struct sun60i_serdes_pma_setting sun60i_serdes_usb3_profile[] = {
	{ 0x1c00a, 0x0003 },
	{ 0x1c00c, 0x1124 },
	{ 0x08200, 0x00ff },
	{ 0x08600, 0x00ff },
	{ 0x08204, 0x04ae },
	{ 0x08604, 0x04ae },
	{ 0x08206, 0x04ae },
	{ 0x08606, 0x04ae },
	{ 0x10000, 0x0000 },
	{ 0x10400, 0x091d },
	{ 0x10004, 0x0000 },
	{ 0x10404, 0x0900 },
	{ 0x10006, 0x0000 },
	{ 0x10406, 0x0000 },
	{ 0x1000c, 0x0000 },
	{ 0x1040c, 0x010f },
	{ 0x081d4, 0x00ff },
	{ 0x085d4, 0x00ff },
	{ 0x10210, 0x0000 },
	{ 0x10610, 0x0009 },
	{ 0x10220, 0x0000 },
	{ 0x10620, 0x0009 },
	{ 0x10230, 0x0000 },
	{ 0x10630, 0x000d },
	{ 0x08080, 0x2a84 },
	{ 0x08480, 0x2a84 },
	{ 0x0818c, 0x00a3 },
	{ 0x0858c, 0x00a3 },
	{ 0x080a0, 0x0000 },
	{ 0x084a0, 0x0000 },
	{ 0x08098, 0x001c },
	{ 0x08498, 0x001c },
	{ 0x00044, 0x001a },
	{ 0x00054, 0x0034 },
	{ 0x00058, 0x00da },
	{ 0x00064, 0x0034 },
	{ 0x00068, 0x00da },
	{ 0x000c8, 0x0082 },
	{ 0x000ca, 0x0082 },
	{ 0x000e8, 0x001a },
	{ 0x00208, 0x0020 },
	{ 0x0020a, 0x0007 },
	{ 0x00218, 0x0020 },
	{ 0x0021a, 0x0007 },
	{ 0x00228, 0x030c },
	{ 0x0022a, 0x0007 },
	{ 0x00248, 0x0007 },
	{ 0x0024a, 0x0003 },
	{ 0x0024c, 0x000f },
	{ 0x00250, 0x0132 },
	{ 0x10488, 0x001a },
	{ 0x10888, 0x001a },
	{ 0x1048a, 0x0082 },
	{ 0x1088a, 0x0082 },
	{ 0x10498, 0x001a },
	{ 0x10898, 0x001a },
	{ 0x1049a, 0x0082 },
	{ 0x1089a, 0x0082 },
	{ 0x08246, 0x0a28 },
	{ 0x08646, 0x0a28 },
	{ 0x08a46, 0x0a28 },
	{ 0x08e46, 0x0a28 },
	{ 0x00342, 0x8600 },
	{ 0x00382, 0x0701 },
	{ 0x089ca, 0x0012 },
	{ 0x08dca, 0x0012 },
	{ 0x081cc, 0x0000 },
	{ 0x085cc, 0x0000 },
	{ 0x081ce, 0x0001 },
	{ 0x085ce, 0x0001 },
	{ 0x081ca, 0x0012 },
	{ 0x085ca, 0x0012 },
	{ 0x081ca, 0x0041 },
	{ 0x085ca, 0x0041 },
	{ 0x089cc, 0x0001 },
	{ 0x08dcc, 0x0001 },
	{ 0x089ce, 0x0001 },
	{ 0x08dce, 0x0001 },
	{ 0x089ca, 0x0019 },
	{ 0x08dca, 0x0019 },
	{ 0x00128, 0x0004 },
	{ 0x001a8, 0x0004 },
	{ 0x00348, 0x0509 },
	{ 0x00388, 0x0509 },
	{ 0x0034a, 0x0f00 },
	{ 0x0038a, 0x0f00 },
	{ 0x0034c, 0x0f08 },
	{ 0x0038c, 0x0f08 },
	{ 0x00120, 0x0180 },
	{ 0x001a0, 0x019f },
	{ 0x00122, 0x9d8a },
	{ 0x001a2, 0x6276 },
	{ 0x00124, 0x0002 },
	{ 0x001a4, 0x0002 },
	{ 0x00126, 0x0102 },
	{ 0x001a6, 0x0116 },
	{ 0x00340, 0x0002 },
	{ 0x00380, 0x0002 },
	{ 0x00130, 0x0001 },
	{ 0x001b0, 0x0002 },
	{ 0x00132, 0x045f },
	{ 0x001b2, 0x04c4 },
	{ 0x00134, 0x006b },
	{ 0x001b4, 0x006a },
	{ 0x00136, 0x0004 },
	{ 0x001b6, 0x0004 },
	{ 0x00108, 0x0104 },
	{ 0x00188, 0x0104 },
	{ 0x0010a, 0x0005 },
	{ 0x0018a, 0x0005 },
	{ 0x0010c, 0x0337 },
	{ 0x0018c, 0x0337 },
	{ 0x00110, 0x0335 },
	{ 0x00190, 0x0335 },
	{ 0x00104, 0x0003 },
	{ 0x00184, 0x0003 },
	{ 0x00138, 0x00cf },
	{ 0x001b8, 0x00cf },
	{ 0x0013c, 0x00ce },
	{ 0x001bc, 0x00ce },
	{ 0x0013e, 0x0005 },
	{ 0x001be, 0x0005 },
	{ 0x18020, 0x5100 },
	{ 0x18022, 0x0100 },
	{ 0x18030, 0x0a0a },
	{ 0x18034, 0x1000 },
	{ 0x18036, 0x0010 },
	{ 0x00082, 0x8200 },
	{ 0x0008e, 0x8200 },
	{ 0x08e00, 0x00ff },
	{ 0x08e02, 0x04af },
	{ 0x08e04, 0x04ae },
	{ 0x08e06, 0x04ae },
	{ 0x10800, 0x091d },
	{ 0x10802, 0x091d },
	{ 0x10804, 0x0900 },
	{ 0x10806, 0x0000 },
	{ 0x08c80, 0x2a84 },
	{ 0x08c9a, 0x0011 },
	{ 0x10920, 0x000c },
	{ 0x10a10, 0x0009 },
	{ 0x10a92, 0x0c02 },
	{ 0x10aee, 0x06f6 },
	{ 0x10af0, 0x4606 },
	{ 0x089d6, 0x0006 },
	{ 0x10ae2, 0x0519 },
	{ 0x10ae4, 0x0519 },
	{ 0x10bd0, 0x1002 },
	{ 0x10bca, 0x0b98 },
	{ 0x10bc4, 0x0c01 },
	{ 0x10bc6, 0x0000 },
	{ 0x10bea, 0x0000 },
	{ 0x10be8, 0x0311 },
	{ 0x10bfe, 0x0000 },
	{ 0x10ffe, 0x0000 },
	{ 0x10900, 0x010a },
	{ 0x10904, 0x0003 },
	{ 0x08dd4, 0x00ff },
	{ 0x089d4, 0x00ff },
	{ 0x08200, 0x02ff },
	{ 0x08202, 0x06af },
	{ 0x08204, 0x06ae },
	{ 0x08206, 0x06ae },
	{ 0x10400, 0x0d1d },
	{ 0x10402, 0x0d1d },
	{ 0x10404, 0x0d00 },
	{ 0x10406, 0x0500 },
	{ 0x08080, 0x2a82 },
	{ 0x0809a, 0x0014 },
	{ 0x10520, 0x0013 },
	{ 0x10610, 0x0000 },
	{ 0x10692, 0x0c02 },
	{ 0x106ee, 0x0330 },
	{ 0x106f0, 0x0300 },
	{ 0x085d6, 0x0003 },
	{ 0x106e2, 0x0019 },
	{ 0x106e4, 0x0019 },
	{ 0x107d0, 0x1004 },
	{ 0x107ca, 0x00f9 },
	{ 0x107c4, 0x0c01 },
	{ 0x107c6, 0x0002 },
	{ 0x107ea, 0x0000 },
	{ 0x107e8, 0x0031 },
	{ 0x107fe, 0x0001 },
	{ 0x103fe, 0x0002 },
	{ 0x10500, 0x018c },
	{ 0x10504, 0x0003 },
	{ 0x081d4, 0x000f },
	{ 0x085d4, 0x00f0 },
	{ 0x1c00a, 0x000b },
	{ 0x1c00c, 0x2224 },
	{ 0x08a00, 0x00fb },
	{ 0x08e00, 0x00fb },
	{ 0x08a04, 0x04aa },
	{ 0x08e04, 0x04aa },
	{ 0x08a06, 0x04aa },
	{ 0x08e06, 0x04aa },
	{ 0x10800, 0x0000 },
	{ 0x10c00, 0x0000 },
	{ 0x10804, 0x0000 },
	{ 0x10c04, 0x0000 },
	{ 0x10806, 0x0000 },
	{ 0x10c06, 0x0000 },
	{ 0x1080c, 0x0000 },
	{ 0x10c0c, 0x0000 },
	{ 0x089d4, 0x000f },
	{ 0x08dd4, 0x000f },
	{ 0x10a10, 0x0000 },
	{ 0x10e10, 0x0000 },
	{ 0x10a20, 0x0000 },
	{ 0x10e20, 0x0000 },
	{ 0x10a30, 0x0000 },
	{ 0x10e30, 0x0000 },
	{ 0x08880, 0x08a4 },
	{ 0x08c80, 0x08a4 },
	{ 0x0898c, 0x0003 },
	{ 0x08d8c, 0x0003 },
	{ 0x088a0, 0x002a },
	{ 0x08ca0, 0x002a },
	{ 0x08898, 0x0000 },
	{ 0x08c98, 0x0000 },
	{ 0x00206, 0x007f },
	{ 0x00216, 0x007f },
};

#include "phy-sun60i-a733-serdes-pcie-profile.h"

struct sun60i_serdes {
	struct device *dev;
	void __iomem *sys;
	void __iomem *combo0;
	void __iomem *combo1;
	void __iomem *common;
	void __iomem *pma0;
	void __iomem *pma1;
	struct clk *cfg_clk;
	struct clk *ref_clk;
	struct clk *combo1_ref_clk;
	struct phy *usb3_phy;
	struct phy *pcie_phy;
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

static void sun60i_serdes_rmw16(void __iomem *reg, u16 clear, u16 set)
{
	writew((readw(reg) & ~clear) | set, reg);
}

static void sun60i_serdes_load_profile(void __iomem *pma,
				       const struct sun60i_serdes_pma_setting *profile,
				       unsigned int num)
{
	unsigned int i;

	for (i = 0; i < num; i++)
		writew(profile[i].value, pma + profile[i].offset);
}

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

	/* Active low: clearing the USB2 PHY reset bit asserts the reset. */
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
	/* Fixed Type-A wiring: normal orientation. */
	sun60i_serdes_rmw(serdes->combo0 + COMBO_RESET, COMBO_ORIENTATION, 0);

	sun60i_serdes_load_profile(serdes->pma0, sun60i_serdes_usb3_profile,
				   ARRAY_SIZE(sun60i_serdes_usb3_profile));
}

static int sun60i_serdes_usb3_reset_release(struct sun60i_serdes *serdes)
{
	void __iomem *reset = serdes->combo0 + COMBO_RESET;
	void __iomem *request = serdes->combo0 + COMBO_REQUEST;
	void __iomem *status = serdes->combo0 + COMBO_STATUS;
	u32 val;
	int ret;

	/* Reset sequence in the order the shipped image uses. */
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

/*
 * Combo PHY 1, PCIe function. The PHY also generates the 100 MHz reference
 * clock of the slot, and the subsystem gates the clocks of the PCIe
 * controller: its registers are only accessible while the PHY is on.
 */
static void sun60i_serdes_pcie_stop(struct sun60i_serdes *serdes)
{
	sun60i_serdes_rmw(serdes->combo1 + COMBO_CLK_CTRL,
			  COMBO_PCIE_REFCLK_OUT_EN, 0);
	sun60i_serdes_rmw16(serdes->pma1 + PMA_PCIE_REFCLK_PAD,
			    PMA_PCIE_REFCLK_PAD_EN, 0);
	sun60i_serdes_rmw16(serdes->pma1 + PMA_PCIE_REFCLK_CTRL,
			    PMA_PCIE_REFCLK_CTRL_EN, 0);

	/*
	 * The shipped kernel asserts the subsystem reset here. It is shared
	 * with combo PHY 0, so only undo what the PCIe function has set.
	 */
	sun60i_serdes_rmw(serdes->combo1 + COMBO_PCIE_LANE,
			  COMBO_PCIE_LANE_EN, 0);
	sun60i_serdes_rmw(serdes->combo1 + COMBO_RESET, COMBO_PHY_RSTN, 0);
	sun60i_serdes_rmw(serdes->combo1 + COMBO_CLK_CTRL,
			  COMBO_PCIE_CLK_EN, 0);
	sun60i_serdes_rmw(serdes->sys + SYS_CLK_GATING,
			  SYS_COMBO1_REF_AUTO_OFF_DIS, 0);
	sun60i_serdes_rmw(serdes->sys + SYS_PCIE_CTRL, SYS_PCIE_CLK_EN, 0);
}

static int sun60i_serdes_pcie_init(struct phy *phy)
{
	struct sun60i_serdes *serdes = phy_get_drvdata(phy);
	void __iomem *combo = serdes->combo1;
	void __iomem *pma = serdes->pma1;
	u32 val;
	int ret;

	ret = clk_prepare_enable(serdes->cfg_clk);
	if (ret)
		return ret;

	ret = clk_prepare_enable(serdes->combo1_ref_clk);
	if (ret)
		goto err_disable_cfg;

	sun60i_serdes_rmw(serdes->sys + SYS_PCIE_CTRL, 0, SYS_PCIE_CLK_EN);
	sun60i_serdes_rmw(serdes->sys + SYS_CLK_GATING, 0,
			  SYS_COMBO1_REF_AUTO_OFF_DIS);
	writel(COMMON_COMBO1_PIPE_PCIE, serdes->common + COMMON_COMBO1_PIPE);
	writel(COMBO_PCIE_CLK_EN, combo + COMBO_CLK_CTRL);

	sun60i_serdes_load_profile(pma, sun60i_serdes_pcie_pll_profile,
				   ARRAY_SIZE(sun60i_serdes_pcie_pll_profile));
	sun60i_serdes_rmw(combo + COMBO_PCIE_LANE, COMBO_PCIE_LANE_MODE, 0);
	sun60i_serdes_load_profile(pma, sun60i_serdes_pcie_lane_profile,
				   ARRAY_SIZE(sun60i_serdes_pcie_lane_profile));

	sun60i_serdes_rmw(pma + PMA_PCIE_CLK_SEL0, PMA_PCIE_CLK_SEL,
			  PMA_PCIE_CLK_SEL_REF);
	sun60i_serdes_rmw(pma + PMA_PCIE_CLK_SEL1, PMA_PCIE_CLK_SEL,
			  PMA_PCIE_CLK_SEL_REF);
	sun60i_serdes_rmw(pma + PMA_PCIE_CLK_SEL2, PMA_PCIE_CLK_SEL,
			  PMA_PCIE_CLK_SEL_REF);

	sun60i_serdes_rmw(combo + COMBO_RESET, 0, COMBO_PHY_RSTN);
	sun60i_serdes_rmw(combo + COMBO_PCIE_LANE, 0, COMBO_PCIE_LANE_EN);

	ret = readl_poll_timeout(combo + COMBO_STATUS, val,
				 val & COMBO_PMA_READY, 100, 100000);
	if (ret) {
		dev_err(serdes->dev, "PCIe PMA not ready: %d\n", ret);
		goto err_stop;
	}

	/* Send the reference clock to the slot. */
	writew(PMA_PCIE_REFCLK_CFG_VAL, pma + PMA_PCIE_REFCLK_CFG);
	sun60i_serdes_rmw16(pma + PMA_PCIE_REFCLK_CTRL, 0,
			    PMA_PCIE_REFCLK_CTRL_EN);
	sun60i_serdes_rmw16(pma + PMA_PCIE_REFCLK_PAD, 0,
			    PMA_PCIE_REFCLK_PAD_EN);
	sun60i_serdes_rmw(combo + COMBO_CLK_CTRL, 0, COMBO_PCIE_REFCLK_OUT_EN);

	return 0;

err_stop:
	sun60i_serdes_pcie_stop(serdes);
	clk_disable_unprepare(serdes->combo1_ref_clk);
err_disable_cfg:
	clk_disable_unprepare(serdes->cfg_clk);
	return ret;
}

static int sun60i_serdes_pcie_exit(struct phy *phy)
{
	struct sun60i_serdes *serdes = phy_get_drvdata(phy);

	sun60i_serdes_pcie_stop(serdes);

	clk_disable_unprepare(serdes->combo1_ref_clk);
	clk_disable_unprepare(serdes->cfg_clk);

	return 0;
}

static const struct phy_ops sun60i_serdes_pcie_ops = {
	.init		= sun60i_serdes_pcie_init,
	.exit		= sun60i_serdes_pcie_exit,
	.owner		= THIS_MODULE,
};

static struct phy *sun60i_serdes_xlate(struct device *dev,
				       const struct of_phandle_args *args)
{
	struct sun60i_serdes *serdes = dev_get_drvdata(dev);

	switch (args->args[0]) {
	case SERDES_PHY_COMBO0_USB3:
		return serdes->usb3_phy;
	case SERDES_PHY_COMBO1_PCIE:
		return serdes->pcie_phy;
	default:
		return ERR_PTR(-EINVAL);
	}
}

static int sun60i_serdes_register_clocks(struct sun60i_serdes *serdes)
{
	static const struct {
		const char *name;
		const char *parent;
		u8 bit;
	} gates[] = {
		[SERDES_CLK_USB3_HCLK] = { "serdes-usb3-hclk", "bus", SYS_USB3_HCLK_EN },
		[SERDES_CLK_USB3_ACLK] = { "serdes-usb3-aclk", "mbus", SYS_USB3_ACLK_EN },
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
	serdes->combo1 = devm_platform_ioremap_resource_byname(pdev, "combo1");
	if (IS_ERR(serdes->combo1))
		return PTR_ERR(serdes->combo1);
	serdes->pma1 = devm_platform_ioremap_resource_byname(pdev, "combo1-pma");
	if (IS_ERR(serdes->pma1))
		return PTR_ERR(serdes->pma1);

	serdes->cfg_clk = devm_clk_get(dev, "cfg");
	if (IS_ERR(serdes->cfg_clk))
		return dev_err_probe(dev, PTR_ERR(serdes->cfg_clk),
				     "failed to get cfg clock\n");
	serdes->ref_clk = devm_clk_get(dev, "ref");
	if (IS_ERR(serdes->ref_clk))
		return dev_err_probe(dev, PTR_ERR(serdes->ref_clk),
				     "failed to get ref clock\n");
	serdes->combo1_ref_clk = devm_clk_get(dev, "combo1-ref");
	if (IS_ERR(serdes->combo1_ref_clk))
		return dev_err_probe(dev, PTR_ERR(serdes->combo1_ref_clk),
				     "failed to get combo1-ref clock\n");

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

	serdes->pcie_phy = devm_phy_create(dev, NULL, &sun60i_serdes_pcie_ops);
	if (IS_ERR(serdes->pcie_phy))
		return dev_err_probe(dev, PTR_ERR(serdes->pcie_phy),
				     "failed to create PCIe PHY\n");
	phy_set_drvdata(serdes->pcie_phy, serdes);

	provider = devm_of_phy_provider_register(dev, sun60i_serdes_xlate);
	return PTR_ERR_OR_ZERO(provider);
}

/* The user of the PHY initializes it again, but not the gates and the reset */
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
