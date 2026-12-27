/* SPDX-License-Identifier: MIT */
/* Fixture-only: describe unbound Vulkan images, never create a command buffer. */
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <vulkan/vulkan.h>

static int layout(VkPhysicalDevice pd, VkDevice dev, const char *name,
		  VkFormat format, uint32_t side, uint32_t levels, int cube)
{
	VkImageCreateInfo ci = {
		.sType = VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO,
		.flags = cube ? VK_IMAGE_CREATE_CUBE_COMPATIBLE_BIT : 0,
		.imageType = VK_IMAGE_TYPE_2D, .format = format,
		.extent = {side, side, 1}, .mipLevels = levels,
		.arrayLayers = cube ? 6u : 1u, .samples = VK_SAMPLE_COUNT_1_BIT,
		.tiling = VK_IMAGE_TILING_OPTIMAL,
		.usage = VK_IMAGE_USAGE_TRANSFER_DST_BIT | VK_IMAGE_USAGE_SAMPLED_BIT,
		.sharingMode = VK_SHARING_MODE_EXCLUSIVE,
	};
	VkImageFormatProperties props;
	VkMemoryRequirements mem;
	VkImage img;
	VkResult rc = vkGetPhysicalDeviceImageFormatProperties(pd, format,
		ci.imageType, ci.tiling, ci.usage, ci.flags, &props);

	/* Native 24-bit RGB is optional. Report it, don't silently use RGBA. */
	if (rc == VK_ERROR_FORMAT_NOT_SUPPORTED && format == VK_FORMAT_R8G8B8_UNORM) {
		printf("%s unsupported\n", name);
		return 0;
	}
	if (rc || side > props.maxExtent.width || side > props.maxExtent.height ||
	    levels > props.maxMipLevels || ci.arrayLayers > props.maxArrayLayers ||
	    vkCreateImage(dev, &ci, NULL, &img))
		return 1;
	vkGetImageMemoryRequirements(dev, img, &mem);
	printf("%s side=%u levels=%u layers=%u bytes=%" PRIu64 " align=%" PRIu64 "\n",
	       name, side, levels, ci.arrayLayers, mem.size, mem.alignment);
	vkDestroyImage(dev, img, NULL);
	return !mem.size;
}

int main(void)
{
	/* Needs the .183 no-op shim: BVNC set and LD_PRELOAD in place. */
	const char *bvnc = getenv("PVR_SHIM_DEVICE_BVNC");
	VkApplicationInfo app = {.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO,
				 .apiVersion = VK_API_VERSION_1_2};
	VkInstanceCreateInfo ici = {.sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO,
				    .pApplicationInfo = &app};
	VkInstance inst;
	VkPhysicalDevice pd = VK_NULL_HANDLE;
	uint32_t count = 0;
	if (!bvnc || strcmp(bvnc, "36.56.104.183") || !getenv("LD_PRELOAD") ||
	    vkCreateInstance(&ici, NULL, &inst))
		return 1;
	if (vkEnumeratePhysicalDevices(inst, &count, NULL) || !count)
		return 1;
	VkPhysicalDevice *all = calloc(count, sizeof(*all));
	if (!all || vkEnumeratePhysicalDevices(inst, &count, all))
		return 1;
	for (uint32_t i = 0; i < count; i++) {
		VkPhysicalDeviceDriverProperties driver = {
			.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_DRIVER_PROPERTIES};
		VkPhysicalDeviceProperties2 props = {
			.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PROPERTIES_2, .pNext = &driver};
		vkGetPhysicalDeviceProperties2(all[i], &props);
		if (props.properties.vendorID == 0x1010 && props.properties.deviceID == 0x36104183 &&
		    driver.driverID == VK_DRIVER_ID_IMAGINATION_OPEN_SOURCE_MESA) {
			if (pd)
				return 1;
			pd = all[i];
			printf("fixture: %s (%s)\n", props.properties.deviceName, driver.driverName);
		}
	}
	free(all);
	if (!pd)
		return 1;
	VkPhysicalDeviceFeatures features;
	VkFormatProperties fp;
	VkFormatFeatureFlags need = VK_FORMAT_FEATURE_SAMPLED_IMAGE_BIT |
		VK_FORMAT_FEATURE_SAMPLED_IMAGE_FILTER_LINEAR_BIT | VK_FORMAT_FEATURE_TRANSFER_DST_BIT;
	vkGetPhysicalDeviceFeatures(pd, &features);
	vkGetPhysicalDeviceFormatProperties(pd, VK_FORMAT_ETC2_R8G8B8_UNORM_BLOCK, &fp);
	if (!features.textureCompressionETC2 || (fp.optimalTilingFeatures & need) != need)
		return 1;
	float priority = 1;
	VkDeviceQueueCreateInfo queue = {.sType = VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO,
		.queueFamilyIndex = 0, .queueCount = 1, .pQueuePriorities = &priority};
	VkPhysicalDeviceFeatures enabled = {.textureCompressionETC2 = VK_TRUE};
	VkDeviceCreateInfo dci = {.sType = VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO,
		.queueCreateInfoCount = 1, .pQueueCreateInfos = &queue, .pEnabledFeatures = &enabled};
	VkDevice dev;
	if (vkCreateDevice(pd, &dci, NULL, &dev))
		return 1;
	int rc = layout(pd, dev, "height-base", VK_FORMAT_R8_UNORM, 256, 1, 0) ||
		layout(pd, dev, "height-chain", VK_FORMAT_R8_UNORM, 256, 9, 0) ||
		layout(pd, dev, "material-rgba", VK_FORMAT_R8G8B8A8_UNORM, 256, 9, 0) ||
		layout(pd, dev, "material-etc2", VK_FORMAT_ETC2_R8G8B8_UNORM_BLOCK, 256, 9, 0) ||
		layout(pd, dev, "sky-rgb", VK_FORMAT_R8G8B8_UNORM, 128, 8, 1) ||
		layout(pd, dev, "sky-rgba", VK_FORMAT_R8G8B8A8_UNORM, 128, 8, 1) ||
		layout(pd, dev, "sky-etc2", VK_FORMAT_ETC2_R8G8B8_UNORM_BLOCK, 128, 8, 1);
	vkDestroyDevice(dev, NULL);
	vkDestroyInstance(inst, NULL);
	return rc;
}
