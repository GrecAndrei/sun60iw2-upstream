/* SPDX-License-Identifier: MIT */
/*
 * Shared A733 BXM lab helpers for the powervr-lab tools (pvr-smoke and
 * relief). Derived from vktest.c in CheezeCS/armbian-a733-gpu @
 * 6960be5081795368f697a8da772f76d71a5203ff (MIT, see LICENSE.vktest).
 */
#ifndef PVR_DEVICE_H
#define PVR_DEVICE_H

#include <vulkan/vulkan.h>

#include <inttypes.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#ifndef PATH_MAX
#define PATH_MAX 4096
#endif

#define MAX_FILE_BUF 4096
#define MAX_SPV_SIZE (1024U * 1024U)
/* Fence wait limit in nanoseconds (5 s). */
#define FENCE_TIMEOUT_NS UINT64_C(5000000000)

#define A733_VENDOR_ID 0x1010
/* The A733 BXM, BVNC 36.56.104.183 (RESULTS.md). */
#define A733_DEVICE_ID 0x36104183
#define A733_COMPATIBLE "allwinner,sun60i-a733-gpu"
#define BOARD_COMPATIBLE "xunlong,orangepi-4-pro"

static inline int fail(const char *msg)
{
	fprintf(stderr, "%s\n", msg);
	return 1;
}

/* Read a whole small file (max MAX_FILE_BUF) into buf; returns length or -1. */
static inline long read_small_file(const char *path, char *buf, size_t cap)
{
	FILE *f = fopen(path, "rb");
	size_t n;

	if (!f)
		return -1;
	n = fread(buf, 1, cap, f);
	if (ferror(f)) {
		fclose(f);
		return -1;
	}
	if (n == cap && fgetc(f) != EOF) {
		fclose(f);
		return -1;
	}
	fclose(f);
	return (long)n;
}

/*
 * True if a NUL-separated file (e.g. a DT compatible string list) contains
 * the exact segment `want`. Never a substring match.
 */
static inline int has_compatible_segment(const char *buf, long n,
					 const char *want)
{
	size_t wlen = strlen(want);
	long off = 0;

	while (off < n) {
		const char *z = memchr(buf + off, '\0', (size_t)(n - off));
		size_t seglen;

		if (!z)
			return 0;
		seglen = (size_t)(z - (buf + off));
		if (seglen == wlen && !memcmp(buf + off, want, wlen))
			return 1;
		off += (long)seglen + 1;
	}
	return 0;
}

static inline int env_nonempty(const char *name)
{
	const char *v = getenv(name);

	return v && v[0] != '\0';
}

/* Fail-closed gate for hardware modes, run before vkCreateInstance. */
static inline int board_gate(void)
{
	char buf[MAX_FILE_BUF];
	long n = read_small_file("/proc/device-tree/compatible", buf,
				 sizeof(buf));

	if (n <= 0 || !has_compatible_segment(buf, n, BOARD_COMPATIBLE))
		return fail("not running on xunlong,orangepi-4-pro; "
			    "refusing hardware test");
	if (env_nonempty("LD_PRELOAD") || env_nonempty("LD_AUDIT") ||
	    env_nonempty("VK_INSTANCE_LAYERS") ||
	    env_nonempty("VK_LOADER_LAYERS_ENABLE") ||
	    env_nonempty("PVR_SHIM_DEVICE_BVNC") ||
	    env_nonempty("PVR_SHIM_ENHANCEMENTS"))
		return fail("shim/layer environment present; "
			    "refusing hardware test");
	return 0;
}

/* True if the device exposes VK_EXT_physical_device_drm. */
static inline int has_drm_properties(VkPhysicalDevice pd)
{
	uint32_t n = 0;
	VkExtensionProperties *ep;
	int found = 0;

	if (vkEnumerateDeviceExtensionProperties(pd, NULL, &n, NULL) !=
	    VK_SUCCESS)
		return 0;
	ep = calloc(n ? n : 1, sizeof(*ep));
	if (!ep)
		return 0;
	if (vkEnumerateDeviceExtensionProperties(pd, NULL, &n, ep) ==
	    VK_SUCCESS)
		for (uint32_t i = 0; i < n; i++)
			if (!strcmp(ep[i].extensionName,
				    VK_EXT_PHYSICAL_DEVICE_DRM_EXTENSION_NAME))
				found = 1;
	free(ep);
	return found;
}

/*
 * Proof that the matched physical device is backed by the real upstream
 * powervr DRM node for the lab compatible. Requires VK_EXT_physical_device_drm.
 */
static inline int real_node_gate(VkPhysicalDevice pd)
{
	VkPhysicalDeviceDrmPropertiesEXT drm = {
		.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_DRM_PROPERTIES_EXT,
	};
	VkPhysicalDeviceProperties2 p2 = {
		.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PROPERTIES_2,
		.pNext = &drm,
	};
	char sys[PATH_MAX];
	char *rp;
	const char *base;
	char buf[MAX_FILE_BUF];
	long n;

	vkGetPhysicalDeviceProperties2(pd, &p2);
	if (drm.hasRender != VK_TRUE)
		return fail("matched device has no render node");

	snprintf(sys, sizeof(sys), "/sys/dev/char/%u:%u/device/driver",
		 (unsigned)drm.renderMajor, (unsigned)drm.renderMinor);
	rp = realpath(sys, NULL);
	base = rp ? strrchr(rp, '/') : NULL;
	if (!rp || !base || strcmp(base + 1, "powervr")) {
		free(rp);
		return fail("render node is not bound to the powervr driver");
	}
	free(rp);

	snprintf(sys, sizeof(sys),
		 "/sys/dev/char/%u:%u/device/of_node/compatible",
		 (unsigned)drm.renderMajor, (unsigned)drm.renderMinor);
	n = read_small_file(sys, buf, sizeof(buf));
	if (n <= 0 || !has_compatible_segment(buf, n, A733_COMPATIBLE))
		return fail("render node platform is not " A733_COMPATIBLE);
	return 0;
}

/* Load a SPIR-V module; frees the buffer after vkCreateShaderModule. */
static inline int load_shader(VkDevice dev, const char *path,
			      VkShaderModule *out)
{
	FILE *f = fopen(path, "rb");
	long sz;
	uint32_t *code;
	VkShaderModuleCreateInfo smci;
	int ret = 1;

	if (!f)
		return fail("cannot open SPIR-V file");
	if (fseek(f, 0, SEEK_END))
		goto out_close;
	sz = ftell(f);
	if (sz < 20 || sz > (long)MAX_SPV_SIZE || (sz % 4))
		goto out_close;
	if (fseek(f, 0, SEEK_SET))
		goto out_close;

	code = malloc((size_t)sz);
	if (!code)
		goto out_close;
	if (fread(code, 1, (size_t)sz, f) != (size_t)sz)
		goto out_free;
	if (code[0] != 0x07230203) {
		fputs("not a SPIR-V module (bad magic)\n", stderr);
		goto out_free;
	}

	smci = (VkShaderModuleCreateInfo){
		.sType = VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO,
		.codeSize = (uint32_t)sz,
		.pCode = code,
	};
	ret = vkCreateShaderModule(dev, &smci, NULL, out) ? 1 : 0;
out_free:
	free(code);
out_close:
	fclose(f);
	return ret;
}

#endif /* PVR_DEVICE_H */
