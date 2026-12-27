// SPDX-License-Identifier: GPL-2.0
/*
 * GENERATED FILE - DO NOT EDIT MANUALLY
 * Source: generators/data/ccu-sun60i-a733-cpupll.c
 */
/*
 * Copyright (C) 2026 Alexander Grec
 */

#include <linux/clk.h>
#include <linux/clk-provider.h>
#include <linux/io.h>
#include <linux/module.h>
#include <linux/platform_device.h>

#include <dt-bindings/clock/sun60i-a733-cpupll-ccu.h>

#include "../clk.h"

#include "ccu_common.h"
#include "ccu_mux.h"
#include "ccu_nkmp.h"
#include "ccu_nm.h"

static const struct clk_parent_data pll_parents[] = {
	{ .fw_name = "dcxo" },
};

/* Only this PLL has an M divider and the wider N range. */
static struct ccu_nm pll_cpu_back_clk = {
	.enable		= BIT(31),
	.lock		= BIT(28),
	.n		= _SUNXI_CCU_MULT_OFFSET_MIN_MAX(8, 8, 0, 53, 105),
	.m		= _SUNXI_CCU_DIV(0, 4),
	.min_rate	= 159000000,
	.max_rate	= 2520000000,
	.common		= {
		.reg		= 0x000,
		.features	= CCU_FEATURE_CLEAR_MOD,
		.clear		= BIT(26),
		.hw.init	= CLK_HW_INIT_PARENTS_DATA("pll-cpu-back",
							   pll_parents,
							   &ccu_nm_ops,
							   CLK_SET_RATE_UNGATE |
							   CLK_IS_CRITICAL),
	},
};

/*
 * The P divider sits in p_reg (0x101c), not in the PLL's own register; the
 * cpu_l mux shares that register. The B and DSU PLLs follow the same layout.
 */
static struct ccu_nkmp pll_cpu_l_clk = {
	.enable		= BIT(31),
	.lock		= BIT(28),
	.p_reg		= 0x101c,
	.n		= _SUNXI_CCU_MULT_OFFSET_MIN_MAX(8, 8, 0, 28, 94),
	.p		= _SUNXI_CCU_DIV(16, 2),
	.max_rate	= 2256000000,
	.common		= {
		.reg		= 0x1000,
		.features	= CCU_FEATURE_CLEAR_MOD,
		.clear		= BIT(26),
		.hw.init	= CLK_HW_INIT_PARENTS_DATA("pll-cpu-l",
							   pll_parents,
							   &ccu_nkmp_ops,
							   CLK_SET_RATE_UNGATE |
							   CLK_IS_CRITICAL),
	},
};

static struct ccu_nkmp pll_cpu_b_clk = {
	.enable		= BIT(31),
	.lock		= BIT(28),
	.p_reg		= 0x201c,
	.n		= _SUNXI_CCU_MULT_OFFSET_MIN_MAX(8, 8, 0, 28, 94),
	.p		= _SUNXI_CCU_DIV(16, 2),
	.max_rate	= 2256000000,
	.common		= {
		.reg		= 0x2000,
		.features	= CCU_FEATURE_CLEAR_MOD,
		.clear		= BIT(26),
		.hw.init	= CLK_HW_INIT_PARENTS_DATA("pll-cpu-b",
							   pll_parents,
							   &ccu_nkmp_ops,
							   CLK_SET_RATE_UNGATE |
							   CLK_IS_CRITICAL),
	},
};

static struct ccu_nkmp pll_cpu_dsu_clk = {
	.enable		= BIT(31),
	.lock		= BIT(28),
	.p_reg		= 0x301c,
	.n		= _SUNXI_CCU_MULT_OFFSET_MIN_MAX(8, 8, 0, 28, 94),
	.p		= _SUNXI_CCU_DIV(16, 2),
	.max_rate	= 2256000000,
	.common		= {
		.reg		= 0x3000,
		.features	= CCU_FEATURE_CLEAR_MOD,
		.clear		= BIT(26),
		.hw.init	= CLK_HW_INIT_PARENTS_DATA("pll-cpu-dsu",
							   pll_parents,
							   &ccu_nkmp_ops,
							   CLK_SET_RATE_UNGATE |
							   CLK_IS_CRITICAL),
	},
};

/*
 * A rate change must stay on the cluster's own PLL: pll-cpu-back is shared,
 * so a cluster moved there would follow the other one's rate requests.
 */
#define CPU_MUX_FLAGS	(CLK_SET_RATE_PARENT | CLK_SET_RATE_NO_REPARENT | \
			 CLK_IS_CRITICAL)

/*
 * The list follows the 3-bit mux field at bit 24 of 0x101c, so values 0 to 2
 * all select dcxo. cpu_b and cpu_dsu use the same layout.
 */
static const struct clk_parent_data cpu_l_parents[] = {
	{ .fw_name = "dcxo", .name = "dcxo" },
	{ .fw_name = "dcxo", .name = "dcxo" },
	{ .fw_name = "dcxo", .name = "dcxo" },
	{ .hw = &pll_cpu_l_clk.common.hw },
	{ .fw_name = "pll-periph0-2x", .name = "pll-periph0-2x" },
	{ .hw = &pll_cpu_back_clk.common.hw },
};

static SUNXI_CCU_MUX_DATA(cpu_l_clk, "cpu_l", cpu_l_parents,
			  0x101c, 24, 3,
			  CPU_MUX_FLAGS);

static const struct clk_parent_data cpu_b_parents[] = {
	{ .fw_name = "dcxo", .name = "dcxo" },
	{ .fw_name = "dcxo", .name = "dcxo" },
	{ .fw_name = "dcxo", .name = "dcxo" },
	{ .hw = &pll_cpu_b_clk.common.hw },
	{ .fw_name = "pll-periph0-2x", .name = "pll-periph0-2x" },
	{ .hw = &pll_cpu_back_clk.common.hw },
};

static SUNXI_CCU_MUX_DATA(cpu_b_clk, "cpu_b", cpu_b_parents,
			  0x201c, 24, 3,
			  CPU_MUX_FLAGS);

static const struct clk_parent_data cpu_dsu_parents[] = {
	{ .fw_name = "dcxo", .name = "dcxo" },
	{ .fw_name = "dcxo", .name = "dcxo" },
	{ .fw_name = "dcxo", .name = "dcxo" },
	{ .hw = &pll_cpu_dsu_clk.common.hw },
	{ .fw_name = "pll-periph0-2x", .name = "pll-periph0-2x" },
	{ .hw = &pll_cpu_back_clk.common.hw },
};

static SUNXI_CCU_MUX_DATA(cpu_dsu_clk, "cpu_dsu", cpu_dsu_parents,
			  0x301c, 24, 3,
			  CPU_MUX_FLAGS);

/*
 * A cluster waits on the DCXO while its PLL changes: the P divider takes
 * effect before a new N does, so the PLL can briefly run far above both the
 * old and the new rate.
 */
static struct ccu_mux_nb sun60i_a733_cpu_mux_nbs[] = {
	{ .common = &cpu_l_clk.common, .cm = &cpu_l_clk.mux, .delay_us = 1 },
	{ .common = &cpu_b_clk.common, .cm = &cpu_b_clk.mux, .delay_us = 1 },
	{ .common = &cpu_dsu_clk.common, .cm = &cpu_dsu_clk.mux, .delay_us = 1 },
};

static struct ccu_common *sun60i_a733_cpupll_ccu_clks[] = {
	&pll_cpu_back_clk.common,
	&pll_cpu_l_clk.common,
	&pll_cpu_b_clk.common,
	&pll_cpu_dsu_clk.common,
	&cpu_l_clk.common,
	&cpu_b_clk.common,
	&cpu_dsu_clk.common,
};

static struct clk_hw_onecell_data sun60i_a733_cpupll_ccu_hw_clks = {
	.num	= CLK_CPUPLL_NUMBER,
	.hws	= {
		[CLK_PLL_CPU_BACK]	= &pll_cpu_back_clk.common.hw,
		[CLK_PLL_CPU_L]		= &pll_cpu_l_clk.common.hw,
		[CLK_PLL_CPU_B]		= &pll_cpu_b_clk.common.hw,
		[CLK_PLL_CPU_DSU]	= &pll_cpu_dsu_clk.common.hw,
		[CLK_CPU_L]		= &cpu_l_clk.common.hw,
		[CLK_CPU_B]		= &cpu_b_clk.common.hw,
		[CLK_CPU_DSU]		= &cpu_dsu_clk.common.hw,
	},
};

static const struct sunxi_ccu_desc sun60i_a733_cpupll_ccu_desc = {
	.ccu_clks	= sun60i_a733_cpupll_ccu_clks,
	.num_ccu_clks	= ARRAY_SIZE(sun60i_a733_cpupll_ccu_clks),

	.hw_clks	= &sun60i_a733_cpupll_ccu_hw_clks,
};

static int sun60i_a733_cpupll_ccu_probe(struct platform_device *pdev)
{
	struct ccu_common *plls[] = {
		&pll_cpu_l_clk.common,
		&pll_cpu_b_clk.common,
		&pll_cpu_dsu_clk.common,
	};
	void __iomem *reg;
	int ret, i;

	reg = devm_platform_ioremap_resource(pdev, 0);
	if (IS_ERR(reg))
		return PTR_ERR(reg);

	ret = devm_sunxi_ccu_probe(&pdev->dev, reg,
				   &sun60i_a733_cpupll_ccu_desc);
	if (ret)
		return ret;

	for (i = 0; i < ARRAY_SIZE(plls); i++) {
		ret = ccu_mux_notifier_register(plls[i]->hw.clk,
						&sun60i_a733_cpu_mux_nbs[i]);
		if (ret)
			return ret;
	}

	return 0;
}

static const struct of_device_id sun60i_a733_cpupll_ccu_ids[] = {
	{ .compatible = "allwinner,sun60i-a733-cpupll-ccu" },
	{ }
};
MODULE_DEVICE_TABLE(of, sun60i_a733_cpupll_ccu_ids);

static struct platform_driver sun60i_a733_cpupll_ccu_driver = {
	.probe	= sun60i_a733_cpupll_ccu_probe,
	.driver	= {
		.name			= "sun60i-a733-cpupll-ccu",
		.suppress_bind_attrs	= true,
		.of_match_table		= sun60i_a733_cpupll_ccu_ids,
	},
};
module_platform_driver(sun60i_a733_cpupll_ccu_driver);

MODULE_IMPORT_NS("SUNXI_CCU");
MODULE_DESCRIPTION("Support for the Allwinner A733 CPUPLL CCU");
MODULE_LICENSE("GPL");
