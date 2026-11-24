// SPDX-License-Identifier: MIT
/*
 * pvr-smoke: A733 BXM Vulkan smoke test.
 *
 * Derived from tools/vktest/vktest.c in CheezeCS/armbian-a733-gpu @
 * 6960be5081795368f697a8da772f76d71a5203ff (MIT, see LICENSE.vktest).
 * Reworked into an opt-in lab probe:
 *   pvr-smoke --pipeline-only    <shader.comp.spv>
 *   pvr-smoke --hardware-compute <shader.comp.spv>
 * --pipeline-only builds a compute pipeline and never submits work.
 * --hardware-compute additionally requires the real Orange Pi 4 Pro board,
 * the upstream powervr DRM driver and the lab compatible before dispatching
 * a single 64-element compute job.
 */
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

#define N 64
#define MAX_FILE_BUF 4096
#define MAX_SPV_SIZE (1024U * 1024U)
#define FENCE_TIMEOUT_NS UINT64_C(5000000000)

#define A733_VENDOR_ID 0x1010
#define A733_DEVICE_ID 0x36104183
#define A733_COMPATIBLE "allwinner,sun60i-a733-gpu"
#define BOARD_COMPATIBLE "xunlong,orangepi-4-pro"

static int fail(const char *msg)
{
	fprintf(stderr, "%s\n", msg);
	return 1;
}

/* Read a whole small file (max MAX_FILE_BUF) into buf; returns length or -1. */
static long read_small_file(const char *path, char *buf, size_t cap)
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
static int has_compatible_segment(const char *buf, long n, const char *want)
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

static int env_nonempty(const char *name)
{
	const char *v = getenv(name);

	return v && v[0] != '\0';
}

/* Fail-closed gate for --hardware-compute, run before vkCreateInstance. */
static int board_gate(void)
{
	char buf[MAX_FILE_BUF];
	long n = read_small_file("/proc/device-tree/compatible", buf, sizeof(buf));

	if (n <= 0 || !has_compatible_segment(buf, n, BOARD_COMPATIBLE))
		return fail("not running on xunlong,orangepi-4-pro; refusing hardware test");
	if (env_nonempty("LD_PRELOAD") || env_nonempty("VK_INSTANCE_LAYERS") ||
	    env_nonempty("PVR_SHIM_DEVICE_BVNC"))
		return fail("shim/layer environment present; refusing hardware test");
	return 0;
}

/* True if the device exposes VK_EXT_physical_device_drm. */
static int has_drm_properties(VkPhysicalDevice pd)
{
	uint32_t n = 0;
	VkExtensionProperties *ep;
	int found = 0;

	if (vkEnumerateDeviceExtensionProperties(pd, NULL, &n, NULL) != VK_SUCCESS)
		return 0;
	ep = calloc(n ? n : 1, sizeof(*ep));
	if (!ep)
		return 0;
	if (vkEnumerateDeviceExtensionProperties(pd, NULL, &n, ep) == VK_SUCCESS)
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
static int real_node_gate(VkPhysicalDevice pd)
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

	snprintf(sys, sizeof(sys), "/sys/dev/char/%u:%u/device/of_node/compatible",
		 (unsigned)drm.renderMajor, (unsigned)drm.renderMinor);
	n = read_small_file(sys, buf, sizeof(buf));
	if (n <= 0 || !has_compatible_segment(buf, n, A733_COMPATIBLE))
		return fail("render node platform is not " A733_COMPATIBLE);
	return 0;
}

/* Load a SPIR-V module; frees the buffer after vkCreateShaderModule. */
static int load_shader(VkDevice dev, const char *path, VkShaderModule *out)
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

int main(int argc, char **argv)
{
	int hw;

	if (argc != 3)
		return fail("usage: pvr-smoke --pipeline-only|--hardware-compute <shader.comp.spv>");
	if (!strcmp(argv[1], "--pipeline-only"))
		hw = 0;
	else if (!strcmp(argv[1], "--hardware-compute"))
		hw = 1;
	else
		return fail("unknown mode");
	if (hw && board_gate())
		return 1;

	const char *spv = argv[2];
	VkInstance inst;
	VkApplicationInfo app = {
		.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO,
		.apiVersion = VK_API_VERSION_1_2,
	};
	VkInstanceCreateInfo ici = {
		.sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO,
		.pApplicationInfo = &app,
	};
	if (vkCreateInstance(&ici, NULL, &inst))
		return fail("vkCreateInstance failed");

	uint32_t ndev = 0;
	if (vkEnumeratePhysicalDevices(inst, &ndev, NULL) || !ndev)
		return fail("no Vulkan devices");
	VkPhysicalDevice *pdev = calloc(ndev, sizeof(*pdev));
	if (!pdev)
		return fail("out of memory");
	if (vkEnumeratePhysicalDevices(inst, &ndev, pdev))
		return fail("vkEnumeratePhysicalDevices failed");

	VkPhysicalDevice pd = VK_NULL_HANDLE;
	for (uint32_t i = 0; i < ndev; ++i) {
		VkPhysicalDeviceDriverProperties drv = {
			.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_DRIVER_PROPERTIES,
		};
		VkPhysicalDeviceProperties2 p = {
			.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PROPERTIES_2,
			.pNext = &drv,
		};

		vkGetPhysicalDeviceProperties2(pdev[i], &p);
		if (p.properties.vendorID != A733_VENDOR_ID ||
		    p.properties.deviceID != A733_DEVICE_ID ||
		    p.properties.deviceType != VK_PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU ||
		    drv.driverID != VK_DRIVER_ID_IMAGINATION_OPEN_SOURCE_MESA)
			continue;
		if (pd) {
			fputs("ambiguous A733 device\n", stderr);
			free(pdev);
			return 1;
		}
		pd = pdev[i];
		printf("device: %s driver=%s vendor=%#x device=%#x\n",
		       p.properties.deviceName, drv.driverName,
		       p.properties.vendorID, p.properties.deviceID);
	}
	free(pdev);
	if (!pd) {
		fputs("no matching open Mesa BXM .183\n", stderr);
		return 1;
	}
	if (!has_drm_properties(pd))
		return fail("missing VK_EXT_physical_device_drm");

	if (hw && real_node_gate(pd))
		return 1;

	uint32_t nq = 0, qf = UINT32_MAX;
	vkGetPhysicalDeviceQueueFamilyProperties(pd, &nq, NULL);
	VkQueueFamilyProperties *qfp = calloc(nq ? nq : 1, sizeof(*qfp));
	if (!qfp)
		return fail("out of memory");
	vkGetPhysicalDeviceQueueFamilyProperties(pd, &nq, qfp);
	for (uint32_t i = 0; i < nq; i++)
		if (qfp[i].queueCount > 0 &&
		    (qfp[i].queueFlags & VK_QUEUE_COMPUTE_BIT)) {
			qf = i;
			break;
		}
	free(qfp);
	if (qf == UINT32_MAX)
		return fail("no compute queue family");

	float prio = 1.0f;
	VkDeviceQueueCreateInfo qci = {
		.sType = VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO,
		.queueFamilyIndex = qf,
		.queueCount = 1,
		.pQueuePriorities = &prio,
	};
	VkDeviceCreateInfo dci = {
		.sType = VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO,
		.queueCreateInfoCount = 1,
		.pQueueCreateInfos = &qci,
	};
	VkDevice dev;
	if (vkCreateDevice(pd, &dci, NULL, &dev))
		return fail("vkCreateDevice failed");

	VkShaderModule mod;
	if (load_shader(dev, spv, &mod))
		return fail("failed to load shader");

	VkDescriptorSetLayoutBinding lb = {
		.binding = 0,
		.descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,
		.descriptorCount = 1,
		.stageFlags = VK_SHADER_STAGE_COMPUTE_BIT,
	};
	VkDescriptorSetLayoutCreateInfo dlci = {
		.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO,
		.bindingCount = 1,
		.pBindings = &lb,
	};
	VkDescriptorSetLayout dsl;
	if (vkCreateDescriptorSetLayout(dev, &dlci, NULL, &dsl))
		return fail("vkCreateDescriptorSetLayout failed");

	VkPipelineLayoutCreateInfo plci = {
		.sType = VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO,
		.setLayoutCount = 1,
		.pSetLayouts = &dsl,
	};
	VkPipelineLayout pl;
	if (vkCreatePipelineLayout(dev, &plci, NULL, &pl))
		return fail("vkCreatePipelineLayout failed");

	VkComputePipelineCreateInfo pci = {
		.sType = VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO,
		.stage = {
			.sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,
			.stage = VK_SHADER_STAGE_COMPUTE_BIT,
			.module = mod,
			.pName = "main",
		},
		.layout = pl,
	};
	VkPipeline pipe;
	if (vkCreateComputePipelines(dev, 0, 1, &pci, NULL, &pipe))
		return fail("vkCreateComputePipelines failed");

	if (!hw) {
		printf("PIPELINE CREATED (no submission; not a hardware result)\n");
		vkDestroyPipeline(dev, pipe, NULL);
		vkDestroyShaderModule(dev, mod, NULL);
		vkDestroyPipelineLayout(dev, pl, NULL);
		vkDestroyDescriptorSetLayout(dev, dsl, NULL);
		vkDestroyDevice(dev, NULL);
		vkDestroyInstance(inst, NULL);
		return 0;
	}

	VkQueue queue;
	vkGetDeviceQueue(dev, qf, 0, &queue);

	VkDescriptorPoolSize ps = {
		.type = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,
		.descriptorCount = 1,
	};
	VkDescriptorPoolCreateInfo dpci = {
		.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO,
		.maxSets = 1,
		.poolSizeCount = 1,
		.pPoolSizes = &ps,
	};
	VkDescriptorPool pool;
	if (vkCreateDescriptorPool(dev, &dpci, NULL, &pool))
		return fail("vkCreateDescriptorPool failed");

	VkDescriptorSetAllocateInfo dsai = {
		.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO,
		.descriptorPool = pool,
		.descriptorSetCount = 1,
		.pSetLayouts = &dsl,
	};
	VkDescriptorSet ds;
	if (vkAllocateDescriptorSets(dev, &dsai, &ds))
		return fail("vkAllocateDescriptorSets failed");

	uint32_t data[N];
	for (uint32_t i = 0; i < N; i++)
		data[i] = i;

	VkBufferCreateInfo bci = {
		.sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO,
		.size = sizeof(data),
		.usage = VK_BUFFER_USAGE_STORAGE_BUFFER_BIT,
		.sharingMode = VK_SHARING_MODE_EXCLUSIVE,
	};
	VkBuffer buf;
	if (vkCreateBuffer(dev, &bci, NULL, &buf))
		return fail("vkCreateBuffer failed");

	VkMemoryRequirements mr;
	vkGetBufferMemoryRequirements(dev, buf, &mr);
	VkPhysicalDeviceMemoryProperties mp;
	vkGetPhysicalDeviceMemoryProperties(pd, &mp);
	uint32_t mt = UINT32_MAX;
	for (uint32_t i = 0; i < mp.memoryTypeCount; i++)
		if ((mr.memoryTypeBits & (1u << i)) &&
		    (mp.memoryTypes[i].propertyFlags &
		     VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT)) {
			mt = i;
			break;
		}
	if (mt == UINT32_MAX)
		return fail("no host-visible memory type");

	VkMemoryAllocateInfo mai = {
		.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,
		.allocationSize = mr.size,
		.memoryTypeIndex = mt,
	};
	VkDeviceMemory mem;
	if (vkAllocateMemory(dev, &mai, NULL, &mem))
		return fail("vkAllocateMemory failed");
	if (vkBindBufferMemory(dev, buf, mem, 0))
		return fail("vkBindBufferMemory failed");

	void *p;
	if (vkMapMemory(dev, mem, 0, VK_WHOLE_SIZE, 0, &p))
		return fail("vkMapMemory failed");
	memcpy(p, data, sizeof(data));
	VkMappedMemoryRange range = {
		.sType = VK_STRUCTURE_TYPE_MAPPED_MEMORY_RANGE,
		.memory = mem,
		.offset = 0,
		.size = VK_WHOLE_SIZE,
	};
	if (vkFlushMappedMemoryRanges(dev, 1, &range))
		return fail("vkFlushMappedMemoryRanges failed");

	VkDescriptorBufferInfo dbi = {
		.buffer = buf,
		.offset = 0,
		.range = sizeof(data),
	};
	VkWriteDescriptorSet w = {
		.sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET,
		.dstSet = ds,
		.dstBinding = 0,
		.descriptorCount = 1,
		.descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,
		.pBufferInfo = &dbi,
	};
	vkUpdateDescriptorSets(dev, 1, &w, 0, NULL);

	VkCommandPoolCreateInfo cpi = {
		.sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO,
		.queueFamilyIndex = qf,
	};
	VkCommandPool cpool;
	if (vkCreateCommandPool(dev, &cpi, NULL, &cpool))
		return fail("vkCreateCommandPool failed");
	VkCommandBufferAllocateInfo cai = {
		.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,
		.commandPool = cpool,
		.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY,
		.commandBufferCount = 1,
	};
	VkCommandBuffer cb;
	if (vkAllocateCommandBuffers(dev, &cai, &cb))
		return fail("vkAllocateCommandBuffers failed");

	VkCommandBufferBeginInfo beg = {
		.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO,
	};
	if (vkBeginCommandBuffer(cb, &beg))
		return fail("vkBeginCommandBuffer failed");
	vkCmdBindPipeline(cb, VK_PIPELINE_BIND_POINT_COMPUTE, pipe);
	vkCmdBindDescriptorSets(cb, VK_PIPELINE_BIND_POINT_COMPUTE, pl, 0, 1,
				&ds, 0, NULL);
	vkCmdDispatch(cb, 1, 1, 1);
	VkMemoryBarrier barrier = {
		.sType = VK_STRUCTURE_TYPE_MEMORY_BARRIER,
		.srcAccessMask = VK_ACCESS_SHADER_WRITE_BIT,
		.dstAccessMask = VK_ACCESS_HOST_READ_BIT,
	};
	vkCmdPipelineBarrier(cb, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT,
			     VK_PIPELINE_STAGE_HOST_BIT, 0, 1, &barrier,
			     0, NULL, 0, NULL);
	if (vkEndCommandBuffer(cb))
		return fail("vkEndCommandBuffer failed");

	VkFence fence;
	VkFenceCreateInfo fci = { .sType = VK_STRUCTURE_TYPE_FENCE_CREATE_INFO };
	if (vkCreateFence(dev, &fci, NULL, &fence))
		return fail("vkCreateFence failed");
	VkSubmitInfo si = {
		.sType = VK_STRUCTURE_TYPE_SUBMIT_INFO,
		.commandBufferCount = 1,
		.pCommandBuffers = &cb,
	};
	if (vkQueueSubmit(queue, 1, &si, fence))
		return fail("vkQueueSubmit failed");

	VkResult wr = vkWaitForFences(dev, 1, &fence, VK_TRUE, FENCE_TIMEOUT_NS);
	if (wr == VK_TIMEOUT)
		return fail("fence timeout; GPU did not signal completion");
	if (wr != VK_SUCCESS)
		return fail("vkWaitForFences failed");

	if (vkInvalidateMappedMemoryRanges(dev, 1, &range))
		return fail("vkInvalidateMappedMemoryRanges failed");
	memcpy(data, p, sizeof(data));

	int ok = 1;
	for (uint32_t i = 0; i < N; i++)
		if (data[i] != i * 2 + 1) {
			ok = 0;
			printf("mismatch at %u: %u\n", i, data[i]);
			break;
		}

	if (ok)
		printf("A733 HARDWARE COMPUTE OK\n");
	else
		printf("A733 HARDWARE COMPUTE FAILED\n");

	vkUnmapMemory(dev, mem);
	vkDestroyFence(dev, fence, NULL);
	vkDestroyCommandPool(dev, cpool, NULL);
	vkDestroyBuffer(dev, buf, NULL);
	vkFreeMemory(dev, mem, NULL);
	vkDestroyDescriptorPool(dev, pool, NULL);
	vkDestroyPipeline(dev, pipe, NULL);
	vkDestroyShaderModule(dev, mod, NULL);
	vkDestroyPipelineLayout(dev, pl, NULL);
	vkDestroyDescriptorSetLayout(dev, dsl, NULL);
	vkDestroyDevice(dev, NULL);
	vkDestroyInstance(inst, NULL);
	return ok ? 0 : 1;
}
