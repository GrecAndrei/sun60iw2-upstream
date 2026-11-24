/* SPDX-License-Identifier: MIT */
/* Private software capture frontend for Zink's two dlopen entry points.
 * Use only in the lavapipe container, never in the BXM replay environment. */
#include <dlfcn.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <vulkan/vulkan.h>

static pthread_once_t once = PTHREAD_ONCE_INIT;
static PFN_vkGetInstanceProcAddr get_instance;
static PFN_vkGetDeviceProcAddr get_device;
static PFN_vkEnumerateDeviceExtensionProperties enumerate;
static PFN_vkGetPhysicalDeviceProperties properties;

static void init(void)
{
	void *h = dlopen("/v12/libvulkan.so.1.2.162", RTLD_LOCAL | RTLD_NOW);
	if (!h || !(get_instance = (PFN_vkGetInstanceProcAddr)dlsym(h, "vkGetInstanceProcAddr")) ||
	    !(get_device = (PFN_vkGetDeviceProcAddr)dlsym(h, "vkGetDeviceProcAddr")) ||
	    !(enumerate = (PFN_vkEnumerateDeviceExtensionProperties)dlsym(h, "vkEnumerateDeviceExtensionProperties")) ||
	    !(properties = (PFN_vkGetPhysicalDeviceProperties)dlsym(h, "vkGetPhysicalDeviceProperties"))) {
		fprintf(stderr, "private loader unavailable\n");
		abort();
	}
}

static VkResult VKAPI_CALL narrowed(VkPhysicalDevice pd, const char *name,
				    uint32_t *count, VkExtensionProperties *out)
{
	VkPhysicalDeviceProperties p;
	properties(pd, &p);
	if (p.deviceType != VK_PHYSICAL_DEVICE_TYPE_CPU || !strstr(p.deviceName, "llvmpipe"))
		return VK_ERROR_INITIALIZATION_FAILED;
	if (name)
		return enumerate(pd, name, count, out);
	static const char *const omit[] = {
		"VK_EXT_extended_dynamic_state3", "VK_EXT_vertex_input_dynamic_state",
		"VK_EXT_graphics_pipeline_library", "VK_EXT_shader_object",
		"VK_EXT_descriptor_buffer", "VK_EXT_mesh_shader", "VK_EXT_primitives_generated_query",
		"VK_EXT_attachment_feedback_loop_dynamic_state", "VK_EXT_pipeline_robustness",
		"VK_EXT_attachment_feedback_loop_layout",
		"VK_EXT_extended_dynamic_state2", "VK_EXT_depth_clip_control",
	};
	uint32_t n = 0, used = 0, cap = out ? *count : 0;
	VkResult rc = enumerate(pd, NULL, &n, NULL);
	if (rc != VK_SUCCESS)
		return rc;
	VkExtensionProperties *exts = calloc(n ? n : 1, sizeof(*exts));
	if (!exts)
		return VK_ERROR_OUT_OF_HOST_MEMORY;
	rc = enumerate(pd, NULL, &n, exts);
	if (rc == VK_SUCCESS) {
		for (uint32_t i = 0; i < n; i++) {
			unsigned j = 0;
			for (; j < sizeof(omit)/sizeof(*omit); j++)
				if (!strcmp(exts[i].extensionName, omit[j]))
					break;
			if (j != sizeof(omit)/sizeof(*omit))
				continue;
			if (out && used < cap)
				out[used] = exts[i];
			used++;
		}
		*count = out && used > cap ? cap : used;
		if (out && used > cap)
			rc = VK_INCOMPLETE;
		fprintf(stderr, "software capture: exposing %u/%u extensions\n", used, n);
	}
	free(exts);
	return rc;
}

VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL vkGetInstanceProcAddr(VkInstance inst, const char *name)
{
	pthread_once(&once, init);
	if (inst && !strcmp(name, "vkEnumerateDeviceExtensionProperties"))
		return (PFN_vkVoidFunction)narrowed;
	return get_instance(inst, name);
}

VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL vkGetDeviceProcAddr(VkDevice dev, const char *name)
{
	pthread_once(&once, init);
	return get_device(dev, name);
}
