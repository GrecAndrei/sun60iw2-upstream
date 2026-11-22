// SPDX-License-Identifier: GPL-2.0-only
/* Host-only primitive mocks for executing the unmodified laboratory C driver. */
#ifndef A733_TEST_KERNEL_SHIM_H
#define A733_TEST_KERNEL_SHIM_H
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef uint32_t u32;
#define __iomem
#define BIT(n) (1UL << (n))
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define EPROBE_DEFER 517
#define GFP_KERNEL 0
#define IORESOURCE_MEM 0
#define container_of(p, t, m) ((t *)((char *)(p) - offsetof(t, m)))
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define pm_sleep_ptr(p) (p)
#define MODULE_DEVICE_TABLE(a, b)
#define module_platform_driver(a)
#define MODULE_DESCRIPTION(a)
#define MODULE_LICENSE(a)

struct device_node {
	int dummy;
};
struct device {
	struct device_node *of_node;
};
struct regulator {
	int dummy;
};
struct reset_control {
	int dummy;
};
struct clk_bulk_data {
	const char *id;
};
struct clk_ops;
struct clk_init_data {
	const char *name;
	const struct clk_ops *ops;
};
struct clk_hw {
	const struct clk_init_data *init;
};
struct clk_ops {
	int (*prepare)(struct clk_hw *);
	void (*unprepare)(struct clk_hw *);
	int (*is_prepared)(struct clk_hw *);
};
struct resource {
	size_t size;
};
struct platform_device {
	struct device dev;
};
struct of_device_id {
	const char *compatible;
};
struct dev_pm_ops {
	int (*suspend)(struct device *);
	int (*resume)(struct device *);
};
struct platform_driver {
	int (*probe)(struct platform_device *);
	struct {
		const char *name;
		const struct of_device_id *of_match_table;
		bool suppress_bind_attrs;
		const struct dev_pm_ops *pm;
	} driver;
};
#define DEFINE_SIMPLE_DEV_PM_OPS(n, s, r) \
	const struct dev_pm_ops n = { .suspend = s, .resume = r }

enum fault {
	NONE = 0,
	VOLTAGE_READ = BIT(0),
	SUPPLY_ENABLE = BIT(1),
	ACCESS_ENABLE = BIT(2),
	RESET_STATUS = BIT(3),
	RESET_DEASSERT = BIT(4),
	GATE_READBACK = BIT(5),
	RESET_ASSERT = BIT(6),
	SUPPLY_DISABLE = BIT(7),
	GATE_RESTORE = BIT(8)
};
static struct {
	enum fault fault;
	u32 reg;
	unsigned writes, reads, reset_deasserts, reset_asserts;
	int rail_votes, access_votes, voltage;
	bool reset;
	unsigned warnings;
	bool resource_present, explicit_supply, ahb_present, mbus_present;
	bool wrong_clock_names, allocation_failure;
	size_t resource_length;
	int mapping_error, regulator_error, reset_error, clock_get_error;
	int clock_register_error, provider_error;
	unsigned mappings, registrations, exports, clock_gets;
	void *allocation;
} mock;

static int regulator_get_voltage(struct regulator *r)
{
	(void)r;
	return (mock.fault & VOLTAGE_READ) ? -EIO : mock.voltage;
}
static int regulator_enable(struct regulator *r)
{
	(void)r;
	if ((mock.fault & SUPPLY_ENABLE))
		return -EIO;
	mock.rail_votes++;
	return 0;
}
static int regulator_disable(struct regulator *r)
{
	(void)r;
	if ((mock.fault & SUPPLY_DISABLE))
		return -EIO;
	assert(mock.rail_votes > 0);
	mock.rail_votes--;
	return 0;
}
static int clk_bulk_prepare_enable(int n, struct clk_bulk_data *c)
{
	(void)n;
	(void)c;
	if ((mock.fault & ACCESS_ENABLE))
		return -EIO;
	mock.access_votes++;
	return 0;
}
static void clk_bulk_disable_unprepare(int n, struct clk_bulk_data *c)
{
	(void)n;
	(void)c;
	assert(mock.access_votes > 0);
	mock.access_votes--;
}
static int reset_control_status(struct reset_control *r)
{
	(void)r;
	return (mock.fault & RESET_STATUS) ? -EIO : mock.reset;
}
static int reset_control_deassert(struct reset_control *r)
{
	(void)r;
	if ((mock.fault & RESET_DEASSERT))
		return -EIO;
	mock.reset_deasserts++;
	mock.reset = false;
	return 0;
}
static int reset_control_assert(struct reset_control *r)
{
	(void)r;
	if ((mock.fault & RESET_ASSERT))
		return -EIO;
	mock.reset_asserts++;
	mock.reset = true;
	return 0;
}
static u32 readl(void *p)
{
	(void)p;
	assert(mock.rail_votes > 0 && mock.access_votes > 0 && !mock.reset);
	mock.reads++;
	if ((mock.fault & GATE_READBACK) && mock.writes == 1)
		return mock.reg & ~BIT(16);
	if ((mock.fault & GATE_RESTORE) && mock.writes >= 2)
		return mock.reg ^ BIT(16);
	return mock.reg;
}
static void writel(u32 value, void *p)
{
	(void)p;
	assert(mock.rail_votes > 0 && mock.access_votes > 0 && !mock.reset);
	mock.reg = value;
	mock.writes++;
}
#define dev_err_probe(d, e, ...) ((void)(d), (e))
#define dev_info(d, ...) ((void)(d))
#define dev_err(d, ...) ((void)(d), mock.warnings++)

/* Probe acquisition mocks never prepare clocks or dereference real MMIO. */
static struct resource *platform_get_resource(struct platform_device *p,
					      int type, int n)
{
	static struct resource r = { .size = 0x400 };
	(void)p;
	(void)type;
	(void)n;
	r.size = mock.resource_length;
	return mock.resource_present ? &r : NULL;
}
static size_t resource_size(struct resource *r)
{
	return r->size;
}
static void *of_find_property(struct device_node *n, const char *s, void *v)
{
	(void)n;
	(void)s;
	(void)v;
	return mock.explicit_supply ? (void *)1 : NULL;
}
static bool of_property_read_bool(struct device_node *n, const char *s)
{
	(void)n;
	(void)s;
	return false;
}
static bool of_property_present(const struct device_node *n, const char *s)
{
	(void)n;
	(void)s;
	return false;
}
static void *devm_kzalloc(struct device *d, size_t n, int flags)
{
	(void)d;
	(void)flags;
	if (mock.allocation_failure)
		return NULL;
	assert(!mock.allocation);
	mock.allocation = calloc(1, n);
	return mock.allocation;
}
static void *devm_platform_ioremap_resource(struct platform_device *p, int n)
{
	(void)p;
	(void)n;
	mock.mappings++;
	return mock.mapping_error ? (void *)(intptr_t)mock.mapping_error :
				    &mock.reg;
}
static struct regulator *devm_regulator_get(struct device *d, const char *n)
{
	static struct regulator r;
	(void)d;
	(void)n;
	return mock.regulator_error ? (void *)(intptr_t)mock.regulator_error :
				      &r;
}
static struct reset_control *devm_reset_control_get_exclusive(struct device *d,
							      const char *n)
{
	static struct reset_control r;
	(void)d;
	(void)n;
	return mock.reset_error ? (void *)(intptr_t)mock.reset_error : &r;
}
static int devm_clk_bulk_get_all(struct device *d, struct clk_bulk_data **c)
{
	static struct clk_bulk_data clocks[2];
	(void)d;
	mock.clock_gets++;
	*c = clocks;
	return mock.clock_get_error ?: mock.ahb_present + mock.mbus_present;
}
static int devm_clk_bulk_get(struct device *d, int n, struct clk_bulk_data *c)
{
	(void)d;
	mock.clock_gets++;
	assert(n == 2 && !strcmp(c[0].id, "ahb") && !strcmp(c[1].id, "mbus"));
	if (mock.clock_get_error)
		return mock.clock_get_error;
	return mock.ahb_present && mock.mbus_present &&
			       !mock.wrong_clock_names ?
		       0 :
		       -ENOENT;
}
static const char *dev_name(struct device *d)
{
	(void)d;
	return "mock";
}
static char *devm_kasprintf(struct device *d, int f, const char *fmt,
			    const char *name)
{
	(void)d;
	(void)f;
	(void)fmt;
	(void)name;
	return "mock-usb-bus";
}
static int devm_clk_hw_register(struct device *d, struct clk_hw *h)
{
	(void)d;
	(void)h;
	mock.registrations++;
	return mock.clock_register_error;
}
static void *of_clk_hw_simple_get;
static int devm_of_clk_add_hw_provider(struct device *d, void *get,
				       struct clk_hw *h)
{
	(void)d;
	(void)get;
	(void)h;
	mock.exports++;
	return mock.provider_error;
}
#endif
