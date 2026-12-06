// SPDX-License-Identifier: GPL-2.0-only
/*
 * Laboratory USB bus prerequisite, not a complete SerDes/PHY driver.
 * Own resource-0 offset-8 bus bits 16/17, optional release bit 4 and
 * optional USB2-only PIPE / USB3-only UTMI selectors bits 20/21.
 * DP, PCIe, suspend and lane/PMA initialization are deliberately unsupported.
 * No MMIO occurs until a clock consumer prepares this provider.
 */
#include <linux/clk.h>
#include <linux/clk-provider.h>
#include <linux/delay.h>
#include <linux/io.h>
#include <linux/jiffies.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/notifier.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/pm.h>
#include <linux/pm_runtime.h>
#include <linux/regulator/consumer.h>
#include <linux/reset.h>
#include <linux/slab.h>
#include <linux/string.h>
#include <linux/suspend.h>
#include <linux/usb.h>
#include <linux/usb/hcd.h>
#include <linux/workqueue.h>

#define A733_USB_BUS_CTRL	0x8
#define A733_USB_BUS_MASK	(BIT(16) | BIT(17))
#define A733_USB2_RELEASE	BIT(4)
#define A733_USB2_PIPE_SELECT	BIT(20)
#define A733_USB3_UTMI_SELECT	BIT(21)

struct a733_usb_bus {
	struct clk_hw hw;
	struct device *dev;
	struct device_node *handoff_node;
	struct device_node *handoff_hosts[4];
	unsigned int num_handoff_hosts;
	u32 hosts_bound;
	bool xhci_bound;
	struct device *xhci_dev;
	struct device *handoff_root;
	bool handoff_complete;
	struct notifier_block handoff_notifier;
	struct delayed_work handoff_work;
	/* Serialize CCF prepare/unprepare with the platform-bus notifier. */
	struct mutex lock;
	void __iomem *base;
	struct regulator *supply;
	struct reset_control *reset;
	struct clk_bulk_data access_clks[2];
	int num_access_clks;
	u32 saved;
	bool reset_changed;
	bool prepared;
	bool enable_gates;
	bool release_usb2;
	bool select_usb2_pipe;
	bool select_usb3_pipe;
	bool select_usb3_utmi;
	bool restore_failed;
};

static u32 a733_usb_bus_owned_mask(struct a733_usb_bus *bus)
{
	return A733_USB_BUS_MASK | (bus->release_usb2 ? A733_USB2_RELEASE : 0) |
		((bus->select_usb2_pipe || bus->select_usb3_pipe) ?
		 A733_USB2_PIPE_SELECT : 0) |
		(bus->select_usb3_utmi ? A733_USB3_UTMI_SELECT : 0);
}

static u32 a733_usb_bus_enabled_value(struct a733_usb_bus *bus)
{
	return a733_usb_bus_owned_mask(bus) &
		~(bus->select_usb3_pipe ? A733_USB2_PIPE_SELECT : 0);
}

static int a733_usb_bus_restore(struct a733_usb_bus *bus)
{
	u32 value = readl(bus->base + A733_USB_BUS_CTRL);
	u32 mask = a733_usb_bus_owned_mask(bus);

	writel((value & ~mask) | bus->saved, bus->base + A733_USB_BUS_CTRL);
	value = readl(bus->base + A733_USB_BUS_CTRL);
	return (value & mask) == bus->saved ? 0 : -EIO;
}

static int a733_usb_bus_prepare_locked(struct clk_hw *hw)
{
	struct a733_usb_bus *bus = container_of(hw, struct a733_usb_bus, hw);
	u32 value;
	int ret, status, cleanup;

	if (bus->restore_failed)
		return dev_err_probe(bus->dev, -EIO,
				     "prior cleanup failed; reset recovery required\n");

	/* Do not silently use a dummy rail or change a shared rail's voltage. */
	ret = regulator_get_voltage(bus->supply);
	if (ret != 1800000)
		return dev_err_probe(bus->dev, ret < 0 ? ret : -EINVAL,
				     "SerDes rail must already be 1.8 V\n");

	ret = regulator_enable(bus->supply);
	if (ret)
		return ret;
	ret = clk_bulk_prepare_enable(bus->num_access_clks, bus->access_clks);
	if (ret)
		goto disable_supply;

	status = reset_control_status(bus->reset);
	if (status < 0) {
		ret = status;
		goto disable_access;
	}
	bus->reset_changed = status != 0;
	if (bus->reset_changed) {
		ret = reset_control_deassert(bus->reset);
		if (ret) {
			/* A failed write does not establish the resulting reset state. */
			bus->restore_failed = true;
			dev_err(bus->dev, "SerDes reset release failed: %d\n", ret);
			goto disable_access;
		}
	}

	value = readl(bus->base + A733_USB_BUS_CTRL);
	bus->saved = value & a733_usb_bus_owned_mask(bus);
	if (bus->enable_gates) {
		/* The native PMA PIPE and synthetic USB2-only PIPE are exclusive. */
		if (bus->select_usb2_pipe)
			value |= A733_USB2_PIPE_SELECT;
		if (bus->select_usb3_pipe)
			value &= ~A733_USB2_PIPE_SELECT;
		if (bus->select_usb3_utmi)
			value |= A733_USB3_UTMI_SELECT;
		writel(value | A733_USB_BUS_MASK, bus->base + A733_USB_BUS_CTRL);
		value = readl(bus->base + A733_USB_BUS_CTRL);
		/* Shipped combo_usb2_clk_set releases bit 4 after the bus gates. */
		if (bus->release_usb2 &&
		    (value & A733_USB_BUS_MASK) == A733_USB_BUS_MASK)
			writel(value | A733_USB2_RELEASE, bus->base + A733_USB_BUS_CTRL);
	}
	value = readl(bus->base + A733_USB_BUS_CTRL);
	if (bus->enable_gates &&
	    (value & a733_usb_bus_owned_mask(bus)) !=
	    a733_usb_bus_enabled_value(bus)) {
		ret = -EIO;
		cleanup = a733_usb_bus_restore(bus);
		if (cleanup) {
			bus->restore_failed = true;
			dev_err(bus->dev, "failed to restore SerDes USB gates: %d\n", cleanup);
		}
		if (bus->reset_changed) {
			cleanup = reset_control_assert(bus->reset);
			if (cleanup) {
				bus->restore_failed = true;
				dev_err(bus->dev,
					"failed to restore SerDes reset: %d\n", cleanup);
			}
		}
		goto disable_access;
	}
	bus->prepared = true;
	bus->handoff_complete = false;
	dev_info(bus->dev,
		 "USB bus prepared: prior=%08x observed=%08x reset-released=%u gates-trial=%u\n",
		 bus->saved, value, bus->reset_changed, bus->enable_gates);
	return 0;

disable_access:
	clk_bulk_disable_unprepare(bus->num_access_clks, bus->access_clks);
disable_supply:
	cleanup = regulator_disable(bus->supply);
	if (cleanup) {
		bus->restore_failed = true;
		dev_err(bus->dev, "failed to release SerDes rail vote: %d\n", cleanup);
	}
	return ret;
}

static void a733_usb_bus_put_handoff_root(struct a733_usb_bus *bus)
{
	if (!bus->handoff_root)
		return;

	pm_runtime_put(bus->handoff_root);
	put_device(bus->handoff_root);
	bus->handoff_root = NULL;
}

static void a733_usb_bus_unprepare_locked(struct clk_hw *hw)
{
	struct a733_usb_bus *bus = container_of(hw, struct a733_usb_bus, hw);
	int ret;

	if (bus->enable_gates) {
		ret = a733_usb_bus_restore(bus);
		if (ret) {
			bus->restore_failed = true;
			dev_err(bus->dev, "failed to restore SerDes USB gates: %d\n", ret);
		}
	}
	if (bus->reset_changed) {
		ret = reset_control_assert(bus->reset);
		if (ret) {
			bus->restore_failed = true;
			dev_err(bus->dev, "failed to restore SerDes reset: %d\n", ret);
		}
	}
	bus->prepared = false;
	bus->xhci_bound = false;
	clk_bulk_disable_unprepare(bus->num_access_clks, bus->access_clks);
	ret = regulator_disable(bus->supply);
	if (ret) {
		bus->restore_failed = true;
		dev_err(bus->dev, "failed to release SerDes rail vote: %d\n", ret);
	}
}

static int a733_usb_bus_prepare(struct clk_hw *hw)
{
	struct a733_usb_bus *bus = container_of(hw, struct a733_usb_bus, hw);
	int ret;

	mutex_lock(&bus->lock);
	ret = a733_usb_bus_prepare_locked(hw);
	mutex_unlock(&bus->lock);
	return ret;
}

static void a733_usb_bus_unprepare(struct clk_hw *hw)
{
	struct a733_usb_bus *bus = container_of(hw, struct a733_usb_bus, hw);

	cancel_delayed_work_sync(&bus->handoff_work);
	mutex_lock(&bus->lock);
	a733_usb_bus_put_handoff_root(bus);
	a733_usb_bus_unprepare_locked(hw);
	mutex_unlock(&bus->lock);
}

/*
 * Lab-only sequencing hook: a bound xHCI has completed its native CMD_RESET.
 * Both alternate clocks allowed that reset in this cohort, but leaving bit
 * 21 set prevented USB2 attachment. Return UTMI to the real PHY only after
 * the named legacy hosts have rebound and completed their shared PHY setup.
 * Keep the clock votes and PIPE selection; restore inherited fields on exit.
 * This is not a stable binding or a validated suspend/reset-resume contract.
 */
static bool a733_usb_bus_handoff_ready(struct a733_usb_bus *bus)
{
	return bus->prepared && !bus->restore_failed && !bus->handoff_complete &&
		bus->xhci_bound && bus->hosts_bound == BIT(bus->num_handoff_hosts) - 1;
}

/* Caller holds the state lock and has verified all prerequisites remain held. */
static int a733_usb_bus_switch_utmi(struct a733_usb_bus *bus)
{
	u32 mask = a733_usb_bus_owned_mask(bus);
	u32 expected = a733_usb_bus_enabled_value(bus);
	u32 value = readl(bus->base + A733_USB_BUS_CTRL);
	u32 observed;

	if ((value & mask) != expected) {
		/* A repeated bind must not manufacture another clock transition. */
		if ((value & mask) == (expected & ~A733_USB3_UTMI_SELECT))
			return NOTIFY_DONE;
		bus->restore_failed = true;
		dev_err(bus->dev, "UTMI handoff ownership mismatch: %08x\n", value);
		return NOTIFY_BAD;
	}
	writel(value & ~A733_USB3_UTMI_SELECT, bus->base + A733_USB_BUS_CTRL);
	observed = readl(bus->base + A733_USB_BUS_CTRL);
	if ((observed & mask) != (expected & ~A733_USB3_UTMI_SELECT)) {
		/* Preserve other fields while returning the previous UTMI source. */
		writel(observed | A733_USB3_UTMI_SELECT, bus->base + A733_USB_BUS_CTRL);
		bus->restore_failed = true;
		dev_err(bus->dev, "UTMI handoff readback failed: %08x\n", observed);
		return NOTIFY_BAD;
	}
	dev_info(bus->dev, "A733_UTMI_HANDOFF after-native-xhci-bind hosts=%x %08x -> %08x\n",
		 bus->hosts_bound, value, observed);
	return NOTIFY_OK;
}

/*
 * Reproduce the two short reset assertions verified on the guarded board.
 * The 20 ms interval is between assertions, with reset released. Preserve
 * every other field, including the just-restored PHY UTMI source.
 */
static int a733_usb_bus_reset_usb2(struct a733_usb_bus *bus)
{
	u32 before = readl(bus->base + A733_USB_BUS_CTRL);
	u32 mask = a733_usb_bus_owned_mask(bus);
	u32 expected = a733_usb_bus_enabled_value(bus) & ~A733_USB3_UTMI_SELECT;
	u32 value, observed;
	int i;

	if ((before & mask) != expected)
		goto failed;

	for (i = 0; i < 4; i++) {
		value = readl(bus->base + A733_USB_BUS_CTRL);
		if ((value & mask) != expected)
			goto restore;
		value &= ~A733_USB2_RELEASE;
		if (i & 1)
			value |= A733_USB2_RELEASE;
		writel(value, bus->base + A733_USB_BUS_CTRL);
		observed = readl(bus->base + A733_USB_BUS_CTRL);
		expected = (expected & ~A733_USB2_RELEASE) |
			   (value & A733_USB2_RELEASE);
		if ((observed & mask) != expected)
			goto restore;
		if (i == 1)
			msleep(20);
	}
	dev_info(bus->dev, "A733_USB2_RESET kernel-owned pulses=2 interval-ms=20 %08x -> %08x\n",
		 before, observed);
	return 0;

restore:
	/* Restore only reset release, never overwrite another field on failure. */
	value = readl(bus->base + A733_USB_BUS_CTRL);
	writel((value & ~A733_USB2_RELEASE) | (before & A733_USB2_RELEASE),
	       bus->base + A733_USB_BUS_CTRL);
	observed = readl(bus->base + A733_USB_BUS_CTRL);
	if ((observed ^ before) & A733_USB2_RELEASE)
		dev_err(bus->dev, "USB2 reset release restoration failed: %08x\n",
			observed);
failed:
	bus->restore_failed = true;
	dev_err(bus->dev, "USB2 reset sequence failed; reset recovery required\n");
	return -EIO;
}

static void a733_usb_bus_handoff_work(struct work_struct *work)
{
	struct a733_usb_bus *bus =
		container_of(work, struct a733_usb_bus, handoff_work.work);
	struct usb_device *root, *child;
	struct usb_hcd *hcd;
	struct device *xhci;
	int port;

	mutex_lock(&bus->lock);
	if (!a733_usb_bus_handoff_ready(bus))
		goto unlock;
	xhci = bus->xhci_dev;
	/*
	 * Driver removal and hub events can enter CCF with these device locks
	 * held. Never wait for either lock from this CCF-owned worker: unprepare
	 * synchronously drains it while holding the CCF prepare lock.
	 */
	if (!xhci || !device_trylock(xhci))
		goto busy;
	hcd = dev_get_drvdata(xhci);
	if (!hcd || !hcd->self.root_hub)
		goto unlock_xhci;
	root = hcd->self.root_hub;
	if (root->speed != USB_SPEED_HIGH || !usb_trylock_device(root))
		goto unlock_xhci;
	/* Pin active devices without resuming them or entering CCF callbacks. */
	if (pm_runtime_get_if_active(xhci) <= 0)
		goto unlock_root;
	if (bus->handoff_root != &root->dev ||
	    pm_runtime_get_if_active(&root->dev) <= 0) {
		dev_err(bus->dev, "native USB2 root hub inactive; no handoff/reset performed\n");
		goto put_xhci;
	}
	/* Transfer the queued vote to the active reference under the root lock. */
	a733_usb_bus_put_handoff_root(bus);
	if (root->state != USB_STATE_CONFIGURED)
		goto put_root;
	usb_hub_for_each_child(root, port, child) {
		dev_err(bus->dev, "native USB child already present; refusing handoff/reset\n");
		goto put_root;
	}
	/*
	 * hub_event() holds this root-hub lock while enumerating. Keep it across
	 * handoff and both reset pulses so enumeration cannot race the interval.
	 */
	if (a733_usb_bus_switch_utmi(bus) == NOTIFY_OK &&
	    !a733_usb_bus_reset_usb2(bus))
		bus->handoff_complete = true;
put_root:
	pm_runtime_put(&root->dev);
put_xhci:
	pm_runtime_put(xhci);
unlock_root:
	usb_unlock_device(root);
unlock_xhci:
	device_unlock(xhci);
	goto unlock;
busy:
	dev_err(bus->dev, "native USB device lock busy; no handoff/reset performed\n");
unlock:
	a733_usb_bus_put_handoff_root(bus);
	mutex_unlock(&bus->lock);
}

static void a733_usb_bus_queue_handoff(struct a733_usb_bus *bus)
{
	struct usb_device *root;
	struct usb_hcd *hcd;

	/* UNBIND clears xhci_dev under bus->lock before driver removal. */
	hcd = dev_get_drvdata(bus->xhci_dev);
	root = hcd ? hcd->self.root_hub : NULL;

	if (!root || root->speed != USB_SPEED_HIGH)
		return;

	if (!bus->handoff_root) {
		bus->handoff_root = get_device(&root->dev);
		pm_runtime_get_noresume(bus->handoff_root);
		/*
		 * Resume asynchronously, outside the USB device and CCF locks.
		 * Keep the root awake through settling and the reset pulses.
		 */
		pm_request_resume(bus->handoff_root);
	}
	/* Experimental settling interval, not a specified PHY timing. */
	mod_delayed_work(system_dfl_wq, &bus->handoff_work, msecs_to_jiffies(100));
}

static int a733_usb_bus_handoff(struct notifier_block *nb,
				unsigned long action, void *data)
{
	struct a733_usb_bus *bus =
		container_of(nb, struct a733_usb_bus, handoff_notifier);
	struct device *dev = data;
	unsigned int i;
	bool relevant = false;
	bool unbinding = action == BUS_NOTIFY_UNBIND_DRIVER ||
			 action == BUS_NOTIFY_UNBOUND_DRIVER;
	int ret = NOTIFY_DONE;

	if (action != BUS_NOTIFY_BOUND_DRIVER && !unbinding)
		return NOTIFY_DONE;

	mutex_lock(&bus->lock);
	/* Invalidate readiness before PM callbacks and driver removal begin. */
	if (dev->parent && dev->parent->of_node == bus->handoff_node &&
	    (unbinding ||
	     (dev->driver && !strcmp(dev->driver->name, "xhci-hcd")))) {
		bus->xhci_bound = action == BUS_NOTIFY_BOUND_DRIVER;
		if (bus->xhci_bound && !bus->xhci_dev)
			bus->xhci_dev = get_device(dev);
		else if (unbinding && bus->xhci_dev == dev) {
			a733_usb_bus_put_handoff_root(bus);
			put_device(bus->xhci_dev);
			bus->xhci_dev = NULL;
		}
		relevant = true;
	}
	for (i = 0; i < bus->num_handoff_hosts; i++) {
		if (dev->of_node != bus->handoff_hosts[i])
			continue;
		if (unbinding)
			bus->hosts_bound &= ~BIT(i);
		else if (dev->driver &&
			 (!strcmp(dev->driver->name, "ehci-platform") ||
			  !strcmp(dev->driver->name, "ohci-platform")))
			bus->hosts_bound |= BIT(i);
		relevant = true;
	}
	if (relevant && action == BUS_NOTIFY_BOUND_DRIVER &&
	    a733_usb_bus_handoff_ready(bus)) {
		if (bus->num_handoff_hosts)
			a733_usb_bus_queue_handoff(bus);
		else
			ret = a733_usb_bus_switch_utmi(bus);
	}
	mutex_unlock(&bus->lock);
	return ret;
}

static void a733_usb_bus_unregister_handoff(void *data)
{
	struct a733_usb_bus *bus = data;

	bus_unregister_notifier(&platform_bus_type, &bus->handoff_notifier);
	cancel_delayed_work_sync(&bus->handoff_work);
	a733_usb_bus_put_handoff_root(bus);
	put_device(bus->xhci_dev);
	bus->xhci_dev = NULL;
}

static void a733_usb_bus_put_handoff_node(void *data)
{
	of_node_put(data);
}

static int a733_usb_bus_is_prepared(struct clk_hw *hw)
{
	struct a733_usb_bus *bus = container_of(hw, struct a733_usb_bus, hw);

	return bus->prepared;
}

/* This paired bus prerequisite makes no assertion about either bus's rate. */
static const struct clk_ops a733_usb_bus_ops = {
	.prepare = a733_usb_bus_prepare,
	.unprepare = a733_usb_bus_unprepare,
	.is_prepared = a733_usb_bus_is_prepared,
};

static int a733_usb_bus_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct clk_init_data init = {};
	struct a733_usb_bus *bus;
	struct resource *res;
	int ret, i;

	res = platform_get_resource(pdev, IORESOURCE_MEM, 0);
	if (!res || resource_size(res) < A733_USB_BUS_CTRL + sizeof(u32))
		return dev_err_probe(dev, -EINVAL, "invalid SerDes control window\n");

	if (!of_find_property(dev->of_node, "serdes1v8-supply", NULL))
		return dev_err_probe(dev, -EINVAL, "explicit SerDes rail required\n");

	bus = devm_kzalloc(dev, sizeof(*bus), GFP_KERNEL);
	if (!bus)
		return -ENOMEM;
	bus->dev = dev;
	mutex_init(&bus->lock);
	INIT_DELAYED_WORK(&bus->handoff_work, a733_usb_bus_handoff_work);
	bus->enable_gates =
		of_property_read_bool(dev->of_node, "allwinner,enable-usb-bus-gates");
	bus->release_usb2 =
		of_property_read_bool(dev->of_node, "allwinner,release-usb2-reset");
	bus->select_usb2_pipe =
		of_property_read_bool(dev->of_node, "allwinner,select-usb2-pipe");
	bus->select_usb3_pipe =
		of_property_read_bool(dev->of_node, "allwinner,select-usb3-pipe");
	if (bus->select_usb2_pipe && bus->select_usb3_pipe)
		return dev_err_probe(dev, -EINVAL, "PIPE sources are mutually exclusive\n");
	bus->select_usb3_utmi =
		of_property_read_bool(dev->of_node, "allwinner,select-usb3-utmi");
	if ((bus->release_usb2 || bus->select_usb2_pipe ||
	     bus->select_usb3_pipe || bus->select_usb3_utmi) && !bus->enable_gates)
		return dev_err_probe(dev, -EINVAL, "USB release/selectors require bus gates\n");
	if (of_property_present(dev->of_node, "allwinner,utmi-handoff-controller")) {
		if (!bus->select_usb3_utmi ||
		    !(bus->select_usb2_pipe || bus->select_usb3_pipe) ||
		    !bus->release_usb2)
			return dev_err_probe(dev, -EINVAL,
					     "UTMI handoff requires a PIPE source and release\n");
		bus->handoff_node = of_parse_phandle(dev->of_node,
						     "allwinner,utmi-handoff-controller", 0);
		if (!bus->handoff_node)
			return dev_err_probe(dev, -EINVAL, "invalid UTMI handoff controller\n");
		ret = devm_add_action_or_reset(dev, a733_usb_bus_put_handoff_node,
					       bus->handoff_node);
		if (ret)
			return ret;
		/* This builtin provider observes the guarded helper's HCD rebinds. */
		if (of_property_present(dev->of_node,
					"allwinner,utmi-handoff-after-hosts")) {
			ret = of_count_phandle_with_args(dev->of_node,
							 "allwinner,utmi-handoff-after-hosts",
							 NULL);
			if (ret != ARRAY_SIZE(bus->handoff_hosts))
				return dev_err_probe(dev, -EINVAL, "four handoff hosts required\n");
			bus->num_handoff_hosts = ret;
			for (i = 0; i < bus->num_handoff_hosts; i++) {
				bus->handoff_hosts[i] =
					of_parse_phandle(dev->of_node,
							 "allwinner,utmi-handoff-after-hosts", i);
				if (!bus->handoff_hosts[i])
					return -EINVAL;
				ret = devm_add_action_or_reset(dev,
							       a733_usb_bus_put_handoff_node,
							       bus->handoff_hosts[i]);
				if (ret)
					return ret;
			}
		}
	} else if (of_property_present(dev->of_node,
				       "allwinner,utmi-handoff-after-hosts")) {
		return dev_err_probe(dev, -EINVAL, "handoff hosts require a controller\n");
	}
	bus->base = devm_platform_ioremap_resource(pdev, 0);
	if (IS_ERR(bus->base))
		return PTR_ERR(bus->base);
	bus->supply = devm_regulator_get(dev, "serdes1v8");
	if (IS_ERR(bus->supply))
		return dev_err_probe(dev, PTR_ERR(bus->supply), "missing SerDes rail\n");
	bus->reset = devm_reset_control_get_exclusive(dev, NULL);
	if (IS_ERR(bus->reset))
		return dev_err_probe(dev, PTR_ERR(bus->reset), "missing SerDes reset\n");
	bus->num_access_clks = ARRAY_SIZE(bus->access_clks);
	bus->access_clks[0].id = "ahb";
	bus->access_clks[1].id = "mbus";
	ret = devm_clk_bulk_get(dev, bus->num_access_clks, bus->access_clks);
	if (ret)
		return dev_err_probe(dev, ret,
				     "explicit AHB and MBUS access clocks required\n");

	init.name = devm_kasprintf(dev, GFP_KERNEL, "%s-usb-bus", dev_name(dev));
	if (!init.name)
		return -ENOMEM;
	init.ops = &a733_usb_bus_ops;
	bus->hw.init = &init;
	ret = devm_clk_hw_register(dev, &bus->hw);
	if (ret)
		return ret;
	if (bus->handoff_node) {
		bus->handoff_notifier.notifier_call = a733_usb_bus_handoff;
		ret = bus_register_notifier(&platform_bus_type, &bus->handoff_notifier);
		if (ret)
			return ret;
		ret = devm_add_action_or_reset(dev, a733_usb_bus_unregister_handoff, bus);
		if (ret)
			return ret;
	}
	return devm_of_clk_add_hw_provider(dev, of_clk_hw_simple_get, &bus->hw);
}

static const struct of_device_id a733_usb_bus_match[] = {
	{ .compatible = "allwinner,sun60i-a733-serdes-usb-bus-lab" },
	{}
};
MODULE_DEVICE_TABLE(of, a733_usb_bus_match);

static int a733_usb_bus_suspend(struct device *dev)
{
	if (pm_suspend_target_state == PM_SUSPEND_TO_IDLE)
		return 0;

	/* Retention and shared DP/PCIe state are not validated by this lab driver. */
	return -EBUSY;
}

static DEFINE_SIMPLE_DEV_PM_OPS(a733_usb_bus_pm, a733_usb_bus_suspend, NULL);

static struct platform_driver a733_usb_bus_driver = {
	.probe = a733_usb_bus_probe,
	.driver = {
		.name = "a733-serdes-usb-bus-lab",
		.of_match_table = a733_usb_bus_match,
		.suppress_bind_attrs = true,
		.pm = pm_sleep_ptr(&a733_usb_bus_pm),
	},
};
module_platform_driver(a733_usb_bus_driver);
MODULE_DESCRIPTION("A733 laboratory SerDes USB bus prerequisite");
MODULE_LICENSE("GPL");
