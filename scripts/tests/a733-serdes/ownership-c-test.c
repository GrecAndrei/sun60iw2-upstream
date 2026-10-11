// SPDX-License-Identifier: GPL-2.0-only
/* Runs real driver callbacks against host-only mocks, never real MMIO. */
#include "kernel-shim.h"
#include A733_DRIVER_SOURCE

static unsigned cases;
static unsigned char aperture[0x400];
static struct device device;
static struct regulator supply;
static struct reset_control reset;
static struct clk_bulk_data clocks[2];

static struct a733_usb_bus setup(u32 value, bool asserted, bool gates,
				 enum fault fault)
{
	memset(&mock, 0, sizeof(mock));
	mock.reg = value;
	mock.reset = asserted;
	mock.voltage = 1800000;
	mock.fault = fault;
	return (struct a733_usb_bus){ .dev = &device,
				      .base = aperture,
				      .supply = &supply,
				      .reset = &reset,
#ifndef A733_STRICT_PROBE
				      .access_clks = clocks,
#endif
				      .num_access_clks = 2,
				      .enable_gates = gates };
}

static void test_balanced(void)
{
	const u32 masks[] = { 0, BIT(16), BIT(17), A733_USB_BUS_MASK };
	for (unsigned i = 0; i < 4; i++)
		for (unsigned r = 0; r < 2; r++)
			for (unsigned g = 0; g < 2; g++) {
				u32 initial = 0x80402010 | masks[i];
				struct a733_usb_bus bus =
					setup(initial, r, g, NONE);
				assert(a733_usb_bus_prepare(&bus.hw) == 0);
				assert(a733_usb_bus_is_prepared(&bus.hw));
				assert(mock.reg ==
				       (g ? initial | A733_USB_BUS_MASK :
					    initial));
				assert(mock.reset_deasserts == r);
				mock.reg ^= BIT(
					25); /* unrelated owner's field change */
				a733_usb_bus_unprepare(&bus.hw);
				assert(mock.reg == (initial ^ BIT(25)));
				assert(mock.reset == r &&
				       mock.reset_asserts == r);
				assert(!a733_usb_bus_is_prepared(&bus.hw));
				assert(mock.rail_votes == 0 &&
				       mock.access_votes == 0 &&
				       mock.warnings == 0);
				cases++;
			}
}

static void test_prepare_faults(void)
{
	const enum fault faults[] = { VOLTAGE_READ,   SUPPLY_ENABLE,
				      ACCESS_ENABLE,  RESET_STATUS,
				      RESET_DEASSERT, GATE_READBACK };
	for (unsigned f = 0; f < sizeof(faults) / sizeof(faults[0]); f++)
		for (unsigned r = 0; r < 2; r++) {
			if (faults[f] == RESET_DEASSERT && !r)
				continue;
			struct a733_usb_bus bus =
				setup(0x12345678, r, true, faults[f]);
			assert(a733_usb_bus_prepare(&bus.hw) < 0);
			assert(mock.reg == 0x12345678 && mock.reset == r);
			assert(mock.rail_votes == 0 && mock.access_votes == 0);
			assert(!bus.prepared);
			cases++;
		}
}

static void test_voltage_rejection(void)
{
	const int values[] = { 0, 1700000, 1900000 };
	for (unsigned i = 0; i < 3; i++) {
		struct a733_usb_bus bus = setup(0, true, true, NONE);
		mock.voltage = values[i];
		assert(a733_usb_bus_prepare(&bus.hw) == -EINVAL);
		assert(mock.rail_votes == 0 && mock.access_votes == 0 &&
		       mock.reads == 0 && mock.writes == 0);
		assert(mock.reset);
		cases++;
	}
}

static void test_control_does_not_write(void)
{
	struct a733_usb_bus bus = setup(0x12345678, true, false, NONE);
	assert(a733_usb_bus_prepare(&bus.hw) == 0);
	mock.reg ^= A733_USB_BUS_MASK;
	a733_usb_bus_unprepare(&bus.hw);
	assert(mock.reg == (0x12345678 ^ A733_USB_BUS_MASK));
	assert(mock.writes == 0);
	cases++;
}

#ifdef A733_HARDENED
static void assert_retry_blocked(struct a733_usb_bus *bus)
{
	unsigned char prior[sizeof(mock)];
	mock.fault = NONE;
	memcpy(prior, &mock, sizeof(mock));
	assert(bus->restore_failed);
	assert(a733_usb_bus_prepare(&bus->hw) == -EIO);
	assert(memcmp(prior, &mock, sizeof(mock)) ==
	       0); /* no primitive was touched */
}
#endif

static void test_cleanup_errors_are_not_clean_restore(void)
{
	struct a733_usb_bus bus = setup(0, true, true, NONE);
	assert(a733_usb_bus_prepare(&bus.hw) == 0);
	mock.fault = RESET_ASSERT;
	a733_usb_bus_unprepare(&bus.hw);
	assert(mock.warnings == 1 && !mock.reset);
	puts("AUDIT: reset-restore failure logs an error but reset remains released");
#ifdef A733_HARDENED
	assert_retry_blocked(&bus);
#endif
	cases++;
	bus = setup(0, true, true, NONE);
	assert(a733_usb_bus_prepare(&bus.hw) == 0);
	mock.fault = SUPPLY_DISABLE;
	a733_usb_bus_unprepare(&bus.hw);
	assert(mock.warnings == 1 && mock.rail_votes == 1);
	puts("AUDIT: rail-release failure logs an error but retains its rail vote");
#ifdef A733_HARDENED
	assert_retry_blocked(&bus);
#endif
	cases++;
}

static void test_compound_failures(void)
{
	struct a733_usb_bus bus =
		setup(0, true, true, GATE_READBACK | RESET_ASSERT);
	assert(a733_usb_bus_prepare(&bus.hw) == -EIO);
	assert(!mock.reset && mock.rail_votes == 0 && mock.access_votes == 0);
#ifdef A733_HARDENED
	assert(mock.warnings == 1);
	assert_retry_blocked(&bus);
#else
	assert(mock.warnings == 0);
	puts("BASELINE GAP: readback failure hides reset-restore failure");
#endif
	cases++;
	bus = setup(0, true, true, ACCESS_ENABLE | SUPPLY_DISABLE);
	assert(a733_usb_bus_prepare(&bus.hw) == -EIO);
	assert(mock.rail_votes == 1 && mock.access_votes == 0);
#ifdef A733_HARDENED
	assert(mock.warnings == 1);
	assert_retry_blocked(&bus);
#else
	assert(mock.warnings == 0);
	puts("BASELINE GAP: access-clock failure hides rail-release failure");
#endif
	cases++;
	bus = setup(0, true, true, NONE);
	assert(a733_usb_bus_prepare(&bus.hw) == 0);
	mock.fault = GATE_RESTORE;
	a733_usb_bus_unprepare(&bus.hw);
#ifdef A733_HARDENED
	assert(mock.warnings == 1);
	assert_retry_blocked(&bus);
#else
	assert(mock.warnings == 0);
	puts("BASELINE GAP: gate restoration discards mismatching readback");
#endif
	cases++;
#ifdef A733_HARDENED
	bus = setup(0, true, true, RESET_DEASSERT);
	assert(a733_usb_bus_prepare(&bus.hw) == -EIO);
	assert_retry_blocked(&bus);
	cases++;
#endif
}

static void test_probe(void)
{
	struct platform_device pdev = {};

	for (unsigned scenario = 0; scenario < 19; scenario++) {
		memset(&mock, 0, sizeof(mock));
		mock.resource_present = mock.explicit_supply = true;
		mock.ahb_present = mock.mbus_present = true;
		mock.resource_length = 0x400;
		int expected = 0;
		switch (scenario) {
		case 0:
			break; /* complete provider */
		case 1:
			mock.resource_present = false;
			expected = -EINVAL;
			break;
		case 2:
			mock.resource_length = 11;
			expected = -EINVAL;
			break;
		case 3:
			mock.explicit_supply = false;
			expected = -EINVAL;
			break;
		case 4:
			mock.allocation_failure = true;
			expected = -ENOMEM;
			break;
		case 5:
			mock.mapping_error = -EBUSY;
			expected = -EBUSY;
			break;
		case 6:
			mock.regulator_error = -EPROBE_DEFER;
			expected = -EPROBE_DEFER;
			break;
		case 7:
			mock.regulator_error = -ENODEV;
			expected = -ENODEV;
			break;
		case 8:
			mock.reset_error = -EPROBE_DEFER;
			expected = -EPROBE_DEFER;
			break;
		case 9:
			mock.reset_error = -ENOENT;
			expected = -ENOENT;
			break;
		case 10:
			mock.clock_get_error = -EPROBE_DEFER;
			expected = -EPROBE_DEFER;
			break;
		case 11:
			mock.clock_get_error = -ENOENT;
			expected = -ENOENT;
			break;
		case 12:
			mock.clock_register_error = -EIO;
			expected = -EIO;
			break;
		case 13:
			mock.provider_error = -EIO;
			expected = -EIO;
			break;
		case 14:
			mock.ahb_present = false;
			break;
		case 15:
			mock.mbus_present = false;
			break;
		case 16:
			mock.ahb_present = mock.mbus_present = false;
			expected = -EINVAL;
			break;
		case 17:
			mock.wrong_clock_names = true;
			break;
		case 18:
			mock.resource_length = 12;
			break; /* footprint boundary */
		}
#ifdef A733_STRICT_PROBE
		if (scenario >= 14 && scenario <= 17)
			expected = -ENOENT;
#endif
		assert(a733_usb_bus_probe(&pdev) == expected);
		assert(!mock.reads && !mock.writes && !mock.reset_asserts &&
		       !mock.reset_deasserts && !mock.rail_votes &&
		       !mock.access_votes);
		if (scenario <= 3 && scenario != 0)
			assert(!mock.mappings && !mock.registrations &&
			       !mock.exports);
		if (!expected)
			assert(mock.registrations == 1 && mock.exports == 1);
		free(mock.allocation); /* only the host allocation, not devres simulation */
		mock.allocation = NULL;
		cases++;
	}
#ifndef A733_STRICT_PROBE
	puts("BASELINE GAP: probe accepts a single access clock or wrong clock names");
#endif
}

int main(void)
{
	test_balanced();
	test_prepare_faults();
	test_voltage_rejection();
	test_control_does_not_write();
	test_cleanup_errors_are_not_clean_restore();
	test_compound_failures();
	assert(a733_usb_bus_suspend(&device) == -EBUSY);
	test_probe();
	printf("PASS %u real-C mocked ownership/probe cases; no hardware execution\n",
	       cases);
	return 0;
}
