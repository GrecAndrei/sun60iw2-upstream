// SPDX-License-Identifier: GPL-2.0-only
/*
 * PWM controller driver for the Allwinner D1-style PWM block, as found in
 * the A733 (sun60i) SoC.
 *
 * Each controller drives up to 16 channels. Channels are paired: both
 * members of a pair share one clock source and power-of-two divider, while
 * each channel has its own 8-bit prescaler and 16-bit period/duty counters.
 *
 * Limitations:
 * - Only the HOSC clock source is used.
 * - When a channel is disabled the output is held at the inactive level
 *   once the current period has completed.
 * - Changing the period or duty cycle takes effect at the end of the
 *   current period.
 */

#include <linux/bitfield.h>
#include <linux/bits.h>
#include <linux/clk.h>
#include <linux/err.h>
#include <linux/io.h>
#include <linux/math64.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/pwm.h>
#include <linux/reset.h>
#include <linux/spinlock.h>
#include <linux/time.h>

#define SUN20I_PWM_PCCR(pair)		(0x20 + 4 * (pair))
#define SUN20I_PWM_PCCR_CLK_SRC		GENMASK(8, 7)
#define SUN20I_PWM_PCCR_CLK_SRC_HOSC	0
#define SUN20I_PWM_PCCR_DIV_M		GENMASK(3, 0)
/* Driver limit. The DIV_M field itself is 4 bits wide. */
#define SUN20I_PWM_PCCR_DIV_M_MAX	8

#define SUN20I_PWM_PCGR			0x40
#define SUN20I_PWM_PCGR_GATE(ch)	BIT(ch)
#define SUN20I_PWM_PCGR_BYPASS(ch)	BIT(16 + (ch))

#define SUN20I_PWM_PER			0x80
#define SUN20I_PWM_PER_EN(ch)		BIT(ch)

#define SUN20I_PWM_PCR_PRESCAL_K	GENMASK(7, 0)
#define SUN20I_PWM_PCR_ACT_STA		BIT(8)

#define SUN20I_PWM_PPR_ENTIRE_CYCLE	GENMASK(31, 16)
#define SUN20I_PWM_PPR_ACT_CYCLE	GENMASK(15, 0)

/* The active-cycle field must also hold a 100% duty cycle. */
#define SUN20I_PWM_CYCLES_MAX		0xffffU
#define SUN20I_PWM_PRESCAL_MAX		256U

struct sun20i_pwm_data {
	unsigned int npwm;
	unsigned int chan_stride;
};

struct sun20i_pwm_chip {
	void __iomem *base;
	unsigned long hosc_rate;
	const struct sun20i_pwm_data *data;
	/* Serialises access to the registers shared between channels. */
	spinlock_t lock;
};

static inline struct sun20i_pwm_chip *to_sun20i_pwm_chip(struct pwm_chip *chip)
{
	return pwmchip_get_drvdata(chip);
}

static u32 sun20i_pwm_pcr(struct sun20i_pwm_chip *sp, unsigned int ch)
{
	return 0x100 + sp->data->chan_stride * ch;
}

static u32 sun20i_pwm_ppr(struct sun20i_pwm_chip *sp, unsigned int ch)
{
	return 0x104 + sp->data->chan_stride * ch;
}

static int sun20i_pwm_get_state(struct pwm_chip *chip, struct pwm_device *pwm,
				struct pwm_state *state)
{
	struct sun20i_pwm_chip *sp = to_sun20i_pwm_chip(chip);
	unsigned int ch = pwm->hwpwm;
	u32 pccr, pcr, ppr, per, pcgr;
	u64 rate, ticks, prescale;
	unsigned long flags;

	spin_lock_irqsave(&sp->lock, flags);
	pccr = readl(sp->base + SUN20I_PWM_PCCR(ch / 2));
	pcr = readl(sp->base + sun20i_pwm_pcr(sp, ch));
	ppr = readl(sp->base + sun20i_pwm_ppr(sp, ch));
	per = readl(sp->base + SUN20I_PWM_PER);
	pcgr = readl(sp->base + SUN20I_PWM_PCGR);
	spin_unlock_irqrestore(&sp->lock, flags);

	state->enabled = (per & SUN20I_PWM_PER_EN(ch)) &&
			 (pcgr & SUN20I_PWM_PCGR_GATE(ch));
	state->polarity = (pcr & SUN20I_PWM_PCR_ACT_STA) ?
			  PWM_POLARITY_NORMAL : PWM_POLARITY_INVERSED;

	/* Only the HOSC source is supported; report anything else as off. */
	if (FIELD_GET(SUN20I_PWM_PCCR_CLK_SRC, pccr) != SUN20I_PWM_PCCR_CLK_SRC_HOSC ||
	    (pcgr & SUN20I_PWM_PCGR_BYPASS(ch))) {
		state->enabled = false;
		state->period = 0;
		state->duty_cycle = 0;
		return 0;
	}

	rate = sp->hosc_rate;
	prescale = (u64)(FIELD_GET(SUN20I_PWM_PCR_PRESCAL_K, pcr) + 1) <<
		   FIELD_GET(SUN20I_PWM_PCCR_DIV_M, pccr);

	ticks = FIELD_GET(SUN20I_PWM_PPR_ENTIRE_CYCLE, ppr) + 1;
	state->period = DIV64_U64_ROUND_UP(ticks * prescale * NSEC_PER_SEC, rate);

	ticks = min_t(u64, FIELD_GET(SUN20I_PWM_PPR_ACT_CYCLE, ppr), ticks);
	state->duty_cycle = DIV64_U64_ROUND_UP(ticks * prescale * NSEC_PER_SEC,
					       rate);

	return 0;
}

static void sun20i_pwm_disable(struct sun20i_pwm_chip *sp, unsigned int ch)
{
	u32 val;

	val = readl(sp->base + SUN20I_PWM_PER);
	writel(val & ~SUN20I_PWM_PER_EN(ch), sp->base + SUN20I_PWM_PER);

	val = readl(sp->base + SUN20I_PWM_PCGR);
	writel(val & ~SUN20I_PWM_PCGR_GATE(ch), sp->base + SUN20I_PWM_PCGR);
}

static int sun20i_pwm_apply(struct pwm_chip *chip, struct pwm_device *pwm,
			    const struct pwm_state *state)
{
	struct sun20i_pwm_chip *sp = to_sun20i_pwm_chip(chip);
	unsigned int ch = pwm->hwpwm, pair_ch = ch ^ 1;
	u64 rate, cycles, duty_cycles, div;
	unsigned int div_m, prescal_k;
	u32 val, pccr, period_ticks, duty_ticks;
	unsigned long flags;
	bool pair_busy;
	int ret = 0;

	if (!state->enabled) {
		spin_lock_irqsave(&sp->lock, flags);
		sun20i_pwm_disable(sp, ch);
		spin_unlock_irqrestore(&sp->lock, flags);
		return 0;
	}

	rate = sp->hosc_rate;
	cycles = mul_u64_u64_div_u64(state->period, rate, NSEC_PER_SEC);
	if (cycles < 2)
		return -EINVAL;

	duty_cycles = mul_u64_u64_div_u64(state->duty_cycle, rate, NSEC_PER_SEC);

	/* Smallest total prescaler keeping the period within 16 bits. */
	div = DIV_ROUND_UP_ULL(cycles, SUN20I_PWM_CYCLES_MAX);
	div = min_t(u64, div, SUN20I_PWM_PRESCAL_MAX << SUN20I_PWM_PCCR_DIV_M_MAX);
	div_m = div > SUN20I_PWM_PRESCAL_MAX ?
		fls64(DIV_ROUND_UP_ULL(div, SUN20I_PWM_PRESCAL_MAX) - 1) : 0;

	spin_lock_irqsave(&sp->lock, flags);

	pccr = readl(sp->base + SUN20I_PWM_PCCR(ch / 2));
	pair_busy = pair_ch < chip->npwm &&
		    (readl(sp->base + SUN20I_PWM_PER) & SUN20I_PWM_PER_EN(pair_ch));

	if (pair_busy) {
		/* The other channel of the pair owns the shared divider. */
		if (FIELD_GET(SUN20I_PWM_PCCR_CLK_SRC, pccr) !=
		    SUN20I_PWM_PCCR_CLK_SRC_HOSC ||
		    FIELD_GET(SUN20I_PWM_PCCR_DIV_M, pccr) < div_m) {
			ret = -EBUSY;
			goto out_unlock;
		}
		div_m = FIELD_GET(SUN20I_PWM_PCCR_DIV_M, pccr);
	}

	prescal_k = DIV_ROUND_UP_ULL(div, 1U << div_m);
	prescal_k = clamp(prescal_k, 1U, SUN20I_PWM_PRESCAL_MAX);

	div = (u64)prescal_k << div_m;
	period_ticks = min_t(u64, div64_u64(cycles, div), SUN20I_PWM_CYCLES_MAX);
	duty_ticks = min_t(u64, div64_u64(duty_cycles, div), period_ticks);
	if (!period_ticks) {
		ret = -EINVAL;
		goto out_unlock;
	}

	if (!pair_busy) {
		pccr &= ~(SUN20I_PWM_PCCR_CLK_SRC | SUN20I_PWM_PCCR_DIV_M);
		pccr |= FIELD_PREP(SUN20I_PWM_PCCR_CLK_SRC,
				   SUN20I_PWM_PCCR_CLK_SRC_HOSC) |
			FIELD_PREP(SUN20I_PWM_PCCR_DIV_M, div_m);
		writel(pccr, sp->base + SUN20I_PWM_PCCR(ch / 2));
	}

	val = readl(sp->base + sun20i_pwm_pcr(sp, ch));
	val &= ~(SUN20I_PWM_PCR_PRESCAL_K | SUN20I_PWM_PCR_ACT_STA);
	val |= FIELD_PREP(SUN20I_PWM_PCR_PRESCAL_K, prescal_k - 1);
	if (state->polarity == PWM_POLARITY_NORMAL)
		val |= SUN20I_PWM_PCR_ACT_STA;
	writel(val, sp->base + sun20i_pwm_pcr(sp, ch));

	writel(FIELD_PREP(SUN20I_PWM_PPR_ENTIRE_CYCLE, period_ticks - 1) |
	       FIELD_PREP(SUN20I_PWM_PPR_ACT_CYCLE, duty_ticks),
	       sp->base + sun20i_pwm_ppr(sp, ch));

	val = readl(sp->base + SUN20I_PWM_PCGR);
	val &= ~SUN20I_PWM_PCGR_BYPASS(ch);
	writel(val | SUN20I_PWM_PCGR_GATE(ch), sp->base + SUN20I_PWM_PCGR);

	val = readl(sp->base + SUN20I_PWM_PER);
	writel(val | SUN20I_PWM_PER_EN(ch), sp->base + SUN20I_PWM_PER);

out_unlock:
	spin_unlock_irqrestore(&sp->lock, flags);
	return ret;
}

static const struct pwm_ops sun20i_pwm_ops = {
	.apply = sun20i_pwm_apply,
	.get_state = sun20i_pwm_get_state,
};

static int sun20i_pwm_probe(struct platform_device *pdev)
{
	const struct sun20i_pwm_data *data;
	struct device *dev = &pdev->dev;
	struct reset_control *rst;
	struct sun20i_pwm_chip *sp;
	struct clk *clk_bus, *clk_hosc;
	struct pwm_chip *chip;
	int ret;

	data = of_device_get_match_data(dev);
	if (!data)
		return -ENODEV;

	chip = devm_pwmchip_alloc(dev, data->npwm, sizeof(*sp));
	if (IS_ERR(chip))
		return PTR_ERR(chip);
	sp = to_sun20i_pwm_chip(chip);
	sp->data = data;
	spin_lock_init(&sp->lock);

	sp->base = devm_platform_ioremap_resource(pdev, 0);
	if (IS_ERR(sp->base))
		return PTR_ERR(sp->base);

	clk_bus = devm_clk_get_enabled(dev, "bus");
	if (IS_ERR(clk_bus))
		return dev_err_probe(dev, PTR_ERR(clk_bus),
				     "failed to get bus clock\n");

	clk_hosc = devm_clk_get_enabled(dev, "hosc");
	if (IS_ERR(clk_hosc))
		return dev_err_probe(dev, PTR_ERR(clk_hosc),
				     "failed to get hosc clock\n");

	/* The oscillator is fixed; cache its rate for atomic callbacks. */
	sp->hosc_rate = clk_get_rate(clk_hosc);
	if (!sp->hosc_rate)
		return dev_err_probe(dev, -EINVAL, "invalid hosc rate\n");

	rst = devm_reset_control_get_exclusive_deasserted(dev, NULL);
	if (IS_ERR(rst))
		return dev_err_probe(dev, PTR_ERR(rst),
				     "failed to get reset control\n");

	chip->ops = &sun20i_pwm_ops;
	chip->atomic = true;

	ret = devm_pwmchip_add(dev, chip);
	if (ret)
		return dev_err_probe(dev, ret, "failed to add PWM chip\n");

	return 0;
}

static const struct sun20i_pwm_data sun60i_a733_pwm_data = {
	.npwm = 10,
	.chan_stride = 0x40,
};

static const struct of_device_id sun20i_pwm_dt_ids[] = {
	{ .compatible = "allwinner,sun60i-a733-pwm", .data = &sun60i_a733_pwm_data },
	{ }
};
MODULE_DEVICE_TABLE(of, sun20i_pwm_dt_ids);

static struct platform_driver sun20i_pwm_driver = {
	.driver = {
		.name = "sun20i-pwm",
		.of_match_table = sun20i_pwm_dt_ids,
	},
	.probe = sun20i_pwm_probe,
};
module_platform_driver(sun20i_pwm_driver);

MODULE_DESCRIPTION("Allwinner D1-style PWM driver");
MODULE_LICENSE("GPL");
