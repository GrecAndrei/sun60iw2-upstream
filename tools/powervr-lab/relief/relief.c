// SPDX-License-Identifier: MIT
/*
 * relief: one-shot offscreen A733 BXM render probe.
 *
 *   relief --pipeline-only SHADER_DIR {direct|tiled|raster|export}
 *   relief {--software|--board} SHADER_DIR {direct|tiled|raster|export} \
 *          WIDTH HEIGHT HEIGHTS.u8 NEW.rgba
 *
 * --pipeline-only creates the requested pipelines on the BXM
 * without ever submitting work. --software submits exactly once under
 * lavapipe; --board requires the real Orange Pi 4 Pro powervr node and
 * refuses any shim/layer environment. Only the written file is advertised;
 * pixel contents are never claimed verified here. Shares helpers with
 * pvr-smoke via ../pvr-device.h (MIT, see ../LICENSE.vktest).
 */
#include "../pvr-device.h"

#include <errno.h>
#include <stdbool.h>
#include <sys/stat.h>
#include <time.h>

#define MODE_PIPELINE 0
#define MODE_SOFTWARE 1
#define MODE_BOARD 2

#define MAX_DIM_SOFTWARE 4096
/* Board mode limits each side to 257 (relief/README.md). */
#define MAX_DIM_BOARD 257
/* Size for --pipeline-only: small and asymmetric. */
#define PIPE_DIM_W 17
#define PIPE_DIM_H 13

struct dim {
	uint32_t w;
	uint32_t h;
};

/* True on little-endian hosts; the packed upload assumes byte order. */
static int little_endian(void)
{
	uint32_t v = 1;

	return *(uint8_t *)&v == 1;
}

/* First memory type matching bits and required props, preferring extra. */
static uint32_t memory_type(VkPhysicalDevice pd, uint32_t bits,
			    VkFlags required, VkFlags prefer)
{
	VkPhysicalDeviceMemoryProperties mp;
	uint32_t best = UINT32_MAX;

	vkGetPhysicalDeviceMemoryProperties(pd, &mp);
	for (uint32_t i = 0; i < mp.memoryTypeCount; i++) {
		VkFlags flags = mp.memoryTypes[i].propertyFlags;

		if (!(bits & (1u << i)) || (flags & required) != required)
			continue;
		if ((flags & prefer) == prefer)
			return i;
		if (best == UINT32_MAX)
			best = i;
	}
	return best;
}

static int make_buffer(VkDevice dev, VkDeviceSize size, VkFlags usage,
		       VkBuffer *out)
{
	VkBufferCreateInfo bci = {
		.sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO,
		.size = size,
		.usage = usage,
		.sharingMode = VK_SHARING_MODE_EXCLUSIVE,
	};

	return vkCreateBuffer(dev, &bci, NULL, out) ? 1 : 0;
}

static int alloc_for_buffer(VkDevice dev, VkPhysicalDevice pd, VkBuffer buf,
			    VkFlags required, VkFlags prefer,
			    VkDeviceMemory *out)
{
	VkMemoryRequirements mr;
	uint32_t mt;
	VkMemoryAllocateInfo mai;

	vkGetBufferMemoryRequirements(dev, buf, &mr);
	mt = memory_type(pd, mr.memoryTypeBits, required, prefer);
	if (mt == UINT32_MAX)
		return 1;
	mai = (VkMemoryAllocateInfo){
		.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,
		.allocationSize = mr.size,
		.memoryTypeIndex = mt,
	};
	if (vkAllocateMemory(dev, &mai, NULL, out))
		return 1;
	return vkBindBufferMemory(dev, buf, *out, 0) ? 1 : 0;
}

static int alloc_for_image(VkDevice dev, VkPhysicalDevice pd, VkImage img,
			   VkDeviceMemory *out)
{
	VkMemoryRequirements mr;
	uint32_t mt;
	VkMemoryAllocateInfo mai;

	vkGetImageMemoryRequirements(dev, img, &mr);
	mt = memory_type(pd, mr.memoryTypeBits,
			 VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT, 0);
	if (mt == UINT32_MAX)
		return 1;
	mai = (VkMemoryAllocateInfo){
		.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,
		.allocationSize = mr.size,
		.memoryTypeIndex = mt,
	};
	if (vkAllocateMemory(dev, &mai, NULL, out))
		return 1;
	return vkBindImageMemory(dev, img, *out, 0) ? 1 : 0;
}

/* Read an exact-size regular file straight into `dst`. */
static int read_into(const char *path, size_t exact, uint8_t *dst)
{
	FILE *f = fopen(path, "rb");
	struct stat st;

	if (!f)
		return fail("cannot open input file");
	if (fstat(fileno(f), &st) || !S_ISREG(st.st_mode) ||
	    (uintmax_t)st.st_size != (uintmax_t)exact ||
	    fread(dst, 1, exact, f) != exact || fgetc(f) != EOF ||
	    ferror(f)) {
		fclose(f);
		return fail("input is not a regular exact-size file");
	}
	fclose(f);
	return 0;
}

/* Never overwrite: create output only after the run succeeds. */
static int write_rgba(const char *path, const void *data, size_t size)
{
	FILE *f = fopen(path, "wbx");
	int err;

	if (!f)
		return fail("cannot create output (exists or unwritable)");
	err = fwrite(data, 1, size, f) != size;
	if (fclose(f) || err) {
		unlink(path);
		return fail("output write failed; partial file removed");
	}
	return 0;
}

/* binding 0 = read-only palette and heights; binding 1 = compute-to-fragment field */
static int make_layouts(VkDevice dev, VkDescriptorSetLayout *dsl,
			VkPipelineLayout *pl)
{
	VkDescriptorSetLayoutBinding lb[2] = {
		{
			.binding = 0,
			.descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,
			.descriptorCount = 1,
			.stageFlags = VK_SHADER_STAGE_COMPUTE_BIT |
				      VK_SHADER_STAGE_FRAGMENT_BIT,
		},
		{
			.binding = 1,
			.descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,
			.descriptorCount = 1,
			.stageFlags = VK_SHADER_STAGE_COMPUTE_BIT |
				      VK_SHADER_STAGE_FRAGMENT_BIT,
		},
	};
	VkDescriptorSetLayoutCreateInfo dlci = {
		.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO,
		.bindingCount = 2,
		.pBindings = lb,
	};
	VkPushConstantRange pc = {
		.stageFlags = VK_SHADER_STAGE_COMPUTE_BIT |
			      VK_SHADER_STAGE_FRAGMENT_BIT,
		.offset = 0,
		.size = 8,
	};
	VkPipelineLayoutCreateInfo plci = {
		.sType = VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO,
		.setLayoutCount = 1,
		.pSetLayouts = dsl,
		.pushConstantRangeCount = 1,
		.pPushConstantRanges = &pc,
	};

	if (vkCreateDescriptorSetLayout(dev, &dlci, NULL, dsl))
		return 1;
	return vkCreatePipelineLayout(dev, &plci, NULL, pl) ? 1 : 0;
}

static int asset_path(char *out, size_t cap, const char *dir,
		      const char *name, const char *suffix)
{
	int n = snprintf(out, cap, "%s/%s%s", dir, name, suffix);

	return n < 0 || (size_t)n >= cap;
}

/* Render pass: single R8G8B8A8_UINT color attachment ending TRANSFER_SRC. */
static int make_render_pass(VkDevice dev, VkRenderPass *out)
{
	VkAttachmentDescription att = {
		.format = VK_FORMAT_R8G8B8A8_UINT,
		.samples = VK_SAMPLE_COUNT_1_BIT,
		.loadOp = VK_ATTACHMENT_LOAD_OP_DONT_CARE,
		.storeOp = VK_ATTACHMENT_STORE_OP_STORE,
		.stencilLoadOp = VK_ATTACHMENT_LOAD_OP_DONT_CARE,
		.stencilStoreOp = VK_ATTACHMENT_STORE_OP_DONT_CARE,
		.initialLayout = VK_IMAGE_LAYOUT_UNDEFINED,
		.finalLayout = VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,
	};
	VkAttachmentReference ref = {
		.attachment = 0,
		.layout = VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL,
	};
	VkSubpassDescription sub = {
		.pipelineBindPoint = VK_PIPELINE_BIND_POINT_GRAPHICS,
		.colorAttachmentCount = 1,
		.pColorAttachments = &ref,
	};
	VkSubpassDependency deps[2] = {
		{
			.srcSubpass = VK_SUBPASS_EXTERNAL,
			.dstSubpass = 0,
			.srcStageMask = VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT,
			.dstStageMask =
				VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT,
			.srcAccessMask = 0,
			.dstAccessMask = VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT,
		},
		{
			.srcSubpass = 0,
			.dstSubpass = VK_SUBPASS_EXTERNAL,
			.srcStageMask =
				VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT,
			.dstStageMask = VK_PIPELINE_STAGE_TRANSFER_BIT,
			.srcAccessMask = VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT,
			.dstAccessMask = VK_ACCESS_TRANSFER_READ_BIT,
		},
	};
	VkRenderPassCreateInfo rpci = {
		.sType = VK_STRUCTURE_TYPE_RENDER_PASS_CREATE_INFO,
		.attachmentCount = 1,
		.pAttachments = &att,
		.subpassCount = 1,
		.pSubpasses = &sub,
		.dependencyCount = 2,
		.pDependencies = deps,
	};

	return vkCreateRenderPass(dev, &rpci, NULL, out) ? 1 : 0;
}

static int make_compute_pipeline(VkDevice dev, VkPipelineLayout pl,
				 VkShaderModule mod, VkPipeline *out)
{
	VkComputePipelineCreateInfo pci = {
		.sType = VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO,
		.stage = {
			.sType =
			VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,
			.stage = VK_SHADER_STAGE_COMPUTE_BIT,
			.module = mod,
			.pName = "main",
		},
		.layout = pl,
	};

	return vkCreateComputePipelines(dev, 0, 1, &pci, NULL, out) ? 1 : 0;
}

/* Fullscreen triangle, static W x H viewport, R8G8B8A8_UINT output. */
static int make_gfx_pipeline(VkDevice dev, VkPipelineLayout pl,
			     VkRenderPass rp, VkShaderModule vert,
			     VkShaderModule frag, uint32_t w, uint32_t h,
			     VkPipeline *out)
{
	VkPipelineShaderStageCreateInfo stages[2] = {
		{
			.sType =
			VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,
			.stage = VK_SHADER_STAGE_VERTEX_BIT,
			.module = vert,
			.pName = "main",
		},
		{
			.sType =
			VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,
			.stage = VK_SHADER_STAGE_FRAGMENT_BIT,
			.module = frag,
			.pName = "main",
		},
	};
	VkPipelineVertexInputStateCreateInfo vi = {
		.sType =
		VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO,
	};
	VkPipelineInputAssemblyStateCreateInfo ia = {
		.sType =
		VK_STRUCTURE_TYPE_PIPELINE_INPUT_ASSEMBLY_STATE_CREATE_INFO,
		.topology = VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST,
	};
	VkViewport vp = {
		.x = 0, .y = 0,
		.width = (float)w, .height = (float)h,
		.minDepth = 0.0f, .maxDepth = 1.0f,
	};
	VkRect2D sc = {
		.offset = {0, 0},
		.extent = {w, h},
	};
	VkPipelineViewportStateCreateInfo vps = {
		.sType =
		VK_STRUCTURE_TYPE_PIPELINE_VIEWPORT_STATE_CREATE_INFO,
		.viewportCount = 1,
		.pViewports = &vp,
		.scissorCount = 1,
		.pScissors = &sc,
	};
	VkPipelineRasterizationStateCreateInfo rs = {
		.sType =
		VK_STRUCTURE_TYPE_PIPELINE_RASTERIZATION_STATE_CREATE_INFO,
		.polygonMode = VK_POLYGON_MODE_FILL,
		.cullMode = VK_CULL_MODE_NONE,
		.frontFace = VK_FRONT_FACE_COUNTER_CLOCKWISE,
		.lineWidth = 1.0f,
	};
	VkPipelineMultisampleStateCreateInfo ms = {
		.sType =
		VK_STRUCTURE_TYPE_PIPELINE_MULTISAMPLE_STATE_CREATE_INFO,
		.rasterizationSamples = VK_SAMPLE_COUNT_1_BIT,
	};
	VkPipelineColorBlendAttachmentState cba = {
		.blendEnable = VK_FALSE,
		.colorWriteMask = VK_COLOR_COMPONENT_R_BIT |
				  VK_COLOR_COMPONENT_G_BIT |
				  VK_COLOR_COMPONENT_B_BIT |
				  VK_COLOR_COMPONENT_A_BIT,
	};
	VkPipelineColorBlendStateCreateInfo cb = {
		.sType =
		VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO,
		.attachmentCount = 1,
		.pAttachments = &cba,
	};
	VkGraphicsPipelineCreateInfo gpci = {
		.sType = VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO,
		.stageCount = 2,
		.pStages = stages,
		.pVertexInputState = &vi,
		.pInputAssemblyState = &ia,
		.pViewportState = &vps,
		.pRasterizationState = &rs,
		.pMultisampleState = &ms,
		.pColorBlendState = &cb,
		.layout = pl,
		.renderPass = rp,
		.subpass = 0,
	};

	return vkCreateGraphicsPipelines(dev, 0, 1, &gpci, NULL, out) ? 1 : 0;
}

static int parse_dim(const char *s, uint32_t max, uint32_t *out)
{
	char *end = NULL;
	unsigned long v;

	errno = 0;
	v = strtoul(s, &end, 10);
	if (errno || !end || *end || v < 1 || v > max)
		return 1;
	*out = (uint32_t)v;
	return 0;
}

/* Select the single allowed device; returns VK_NULL_HANDLE on failure. */
static VkPhysicalDevice select_device(VkInstance inst, int mode)
{
	uint32_t ndev = 0;
	VkPhysicalDevice *pdev, pd = VK_NULL_HANDLE;
	int is_gpu;

	if (vkEnumeratePhysicalDevices(inst, &ndev, NULL) || !ndev) {
		fputs("no Vulkan devices\n", stderr);
		return VK_NULL_HANDLE;
	}
	pdev = calloc(ndev, sizeof(*pdev));
	if (!pdev) {
		fputs("out of memory\n", stderr);
		return VK_NULL_HANDLE;
	}
	if (vkEnumeratePhysicalDevices(inst, &ndev, pdev)) {
		fputs("vkEnumeratePhysicalDevices failed\n", stderr);
		free(pdev);
		return VK_NULL_HANDLE;
	}
	is_gpu = mode != MODE_SOFTWARE;
	for (uint32_t i = 0; i < ndev; ++i) {
		VkPhysicalDeviceDriverProperties drv = {
			.sType =
			VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_DRIVER_PROPERTIES,
		};
		VkPhysicalDeviceProperties2 p = {
			.sType =
			VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PROPERTIES_2,
			.pNext = &drv,
		};
		int match;

		vkGetPhysicalDeviceProperties2(pdev[i], &p);
		/* A733 GPU: BXM .183, device 0x36104183 (not BXS .796). */
		if (is_gpu)
			match = p.properties.vendorID == A733_VENDOR_ID &&
				p.properties.deviceID == A733_DEVICE_ID &&
				p.properties.deviceType ==
					VK_PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU &&
				drv.driverID ==
					VK_DRIVER_ID_IMAGINATION_OPEN_SOURCE_MESA;
		else
			match = p.properties.deviceType ==
					VK_PHYSICAL_DEVICE_TYPE_CPU &&
				drv.driverID == VK_DRIVER_ID_MESA_LLVMPIPE;
		if (!match)
			continue;
		if (pd) {
			fputs(is_gpu ? "ambiguous A733 device\n"
				     : "ambiguous software device\n", stderr);
			free(pdev);
			return VK_NULL_HANDLE;
		}
		pd = pdev[i];
		printf("device: %s driver=%s vendor=%#x device=%#x\n",
		       p.properties.deviceName, drv.driverName,
		       p.properties.vendorID, p.properties.deviceID);
	}
	free(pdev);
	if (!pd)
		fputs(is_gpu ? "no matching open Mesa BXM .183\n"
			     : "no lavapipe device\n", stderr);
	return pd;
}

/* Draw-only framebuffer resources (color image, view, framebuffer). */
struct frame {
	VkImage img;
	VkDeviceMemory imem;
	VkImageView view;
	VkFramebuffer fb;
};

static int make_frame(VkDevice dev, VkPhysicalDevice pd, VkRenderPass rp,
		      uint32_t w, uint32_t h, struct frame *f)
{
	VkImageCreateInfo ici2 = {
		.sType = VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO,
		.imageType = VK_IMAGE_TYPE_2D,
		.format = VK_FORMAT_R8G8B8A8_UINT,
		.extent = {w, h, 1},
		.mipLevels = 1,
		.arrayLayers = 1,
		.samples = VK_SAMPLE_COUNT_1_BIT,
		.tiling = VK_IMAGE_TILING_OPTIMAL,
		.usage = VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT |
			 VK_IMAGE_USAGE_TRANSFER_SRC_BIT,
		.sharingMode = VK_SHARING_MODE_EXCLUSIVE,
	};
	VkImageViewCreateInfo ivci = {
		.sType = VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO,
		.viewType = VK_IMAGE_VIEW_TYPE_2D,
		.format = VK_FORMAT_R8G8B8A8_UINT,
		.subresourceRange = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1},
	};
	VkFramebufferCreateInfo fbci = {
		.sType = VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO,
		.renderPass = rp,
		.attachmentCount = 1,
		.pAttachments = &f->view,
		.width = w,
		.height = h,
		.layers = 1,
	};

	if (vkCreateImage(dev, &ici2, NULL, &f->img) ||
	    alloc_for_image(dev, pd, f->img, &f->imem))
		return 1;
	ivci.image = f->img;
	if (vkCreateImageView(dev, &ivci, NULL, &f->view))
		return 1;
	return vkCreateFramebuffer(dev, &fbci, NULL, &f->fb) ? 1 : 0;
}

static void destroy_frame(VkDevice dev, struct frame *f)
{
	if (f->fb)
		vkDestroyFramebuffer(dev, f->fb, NULL);
	if (f->view)
		vkDestroyImageView(dev, f->view, NULL);
	if (f->img)
		vkDestroyImage(dev, f->img, NULL);
	if (f->imem)
		vkFreeMemory(dev, f->imem, NULL);
}

/* Record dispatch, optional compute->fragment barrier, draw and copyback. */
static void record_run(VkCommandBuffer cb, int dispatch, int draw, int split,
		       struct dim d, VkPipelineLayout pl, VkDescriptorSet ds,
		       VkPipeline cpipe, VkPipeline gpipe, VkRenderPass rp,
		       VkFramebuffer fb, VkImage img, VkBuffer rbuf)
{
	uint32_t push[2] = {d.w, d.h};

	if (dispatch) {
		vkCmdBindPipeline(cb, VK_PIPELINE_BIND_POINT_COMPUTE, cpipe);
		vkCmdBindDescriptorSets(cb, VK_PIPELINE_BIND_POINT_COMPUTE,
					pl, 0, 1, &ds, 0, NULL);
	}
	vkCmdPushConstants(cb, pl,
			   VK_SHADER_STAGE_COMPUTE_BIT |
			   VK_SHADER_STAGE_FRAGMENT_BIT,
			   0, 8, push);
	/* relief.comp uses 8x8 workgroups, so round the counts up. */
	if (dispatch)
		vkCmdDispatch(cb, (d.w + 7) / 8, (d.h + 7) / 8, 1);

	if (split) {
		VkMemoryBarrier mb = {
			.sType = VK_STRUCTURE_TYPE_MEMORY_BARRIER,
			.srcAccessMask = VK_ACCESS_SHADER_WRITE_BIT,
			.dstAccessMask = VK_ACCESS_SHADER_READ_BIT,
		};

		vkCmdPipelineBarrier(cb,
				     VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT,
				     VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT,
				     0, 1, &mb, 0, NULL, 0, NULL);
	}

	if (draw) {
		VkClearValue clear = {0};
		VkRenderPassBeginInfo rpbi = {
			.sType = VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO,
			.renderPass = rp,
			.framebuffer = fb,
			.renderArea = {{0, 0}, {d.w, d.h}},
			.clearValueCount = 1,
			.pClearValues = &clear,
		};
		VkBufferImageCopy copy = {
			.bufferOffset = 0,
			.bufferRowLength = 0,
			.bufferImageHeight = 0,
			.imageSubresource = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1},
			.imageExtent = {d.w, d.h, 1},
		};

		vkCmdBeginRenderPass(cb, &rpbi, VK_SUBPASS_CONTENTS_INLINE);
		vkCmdBindPipeline(cb, VK_PIPELINE_BIND_POINT_GRAPHICS, gpipe);
		vkCmdBindDescriptorSets(cb, VK_PIPELINE_BIND_POINT_GRAPHICS,
					pl, 0, 1, &ds, 0, NULL);
		vkCmdDraw(cb, 3, 1, 0, 0);
		vkCmdEndRenderPass(cb);
		vkCmdCopyImageToBuffer(cb, img,
				       VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,
				       rbuf, 1, &copy);
	}

	vkCmdPipelineBarrier(cb,
			     draw ? VK_PIPELINE_STAGE_TRANSFER_BIT
				  : VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT,
			     VK_PIPELINE_STAGE_HOST_BIT, 0, 1,
			     &(VkMemoryBarrier){
				     .sType =
					     VK_STRUCTURE_TYPE_MEMORY_BARRIER,
				     .srcAccessMask =
					     draw ? VK_ACCESS_TRANSFER_WRITE_BIT
						  : VK_ACCESS_SHADER_WRITE_BIT,
				     .dstAccessMask = VK_ACCESS_HOST_READ_BIT,
			     },
			     0, NULL, 0, NULL);
}

/* Queue family covering all `needed` bits, UINT32_MAX when absent. */
static uint32_t queue_family(VkPhysicalDevice pd, VkQueueFlags needed,
			     uint32_t *timestamp_bits)
{
	uint32_t nq = 0, qf = UINT32_MAX;
	VkQueueFamilyProperties *qfp;

	vkGetPhysicalDeviceQueueFamilyProperties(pd, &nq, NULL);
	qfp = calloc(nq ? nq : 1, sizeof(*qfp));
	if (!qfp)
		return UINT32_MAX;
	vkGetPhysicalDeviceQueueFamilyProperties(pd, &nq, qfp);
	for (uint32_t i = 0; i < nq; i++)
		if (qfp[i].queueCount > 0 &&
		    (qfp[i].queueFlags & needed) == needed) {
			qf = i;
			*timestamp_bits = qfp[i].timestampValidBits;
			break;
		}
	free(qfp);
	return qf;
}

static int64_t elapsed_ns(struct timespec begin, struct timespec end)
{
	return (int64_t)(end.tv_sec - begin.tv_sec) * INT64_C(1000000000) +
	       end.tv_nsec - begin.tv_nsec;
}

/* R8G8B8A8_UINT optimal color attachment + transfer src required. */
static int format_ok(VkPhysicalDevice pd)
{
	VkFormatProperties fp;
	VkFlags need = VK_FORMAT_FEATURE_COLOR_ATTACHMENT_BIT |
		       VK_FORMAT_FEATURE_TRANSFER_SRC_BIT;

	vkGetPhysicalDeviceFormatProperties(pd, VK_FORMAT_R8G8B8A8_UINT, &fp);
	return (fp.optimalTilingFeatures & need) == need;
}

int main(int argc, char **argv)
{
	int mode;
	const char *dir, *variant, *out_path = NULL;
	struct dim d;
	uint32_t max_dim;
	bool sample = false;

	if (argc < 4)
		return fail("usage: relief --pipeline-only SHADER_DIR {direct|tiled|raster|export|raster-table|export-table}\n"
			    "       relief {--software|--board} SHADER_DIR VARIANT WIDTH HEIGHT HEIGHTS.u8 NEW.rgba [--sample]");
	if (!strcmp(argv[1], "--pipeline-only"))
		mode = MODE_PIPELINE;
	else if (!strcmp(argv[1], "--software"))
		mode = MODE_SOFTWARE;
	else if (!strcmp(argv[1], "--board"))
		mode = MODE_BOARD;
	else
		return fail("unknown mode");
	dir = argv[2];
	variant = argv[3];

	bool table = !strcmp(variant, "raster-table") ||
		     !strcmp(variant, "export-table");
	/* direct and tiled: compute writes the field, then a draw reads it. */
	bool split = !strcmp(variant, "direct") || !strcmp(variant, "tiled");
	bool draw = split || !strcmp(variant, "raster") ||
		    (table && !strcmp(variant, "raster-table"));
	bool dispatch = split || !strcmp(variant, "export") ||
			!strcmp(variant, "export-table");

	if (!dispatch && !draw)
		return fail("variant must be direct, tiled, raster, export, "
			    "raster-table or export-table");

	d.w = PIPE_DIM_W;
	d.h = PIPE_DIM_H;
	max_dim = mode == MODE_BOARD ? MAX_DIM_BOARD : MAX_DIM_SOFTWARE;
	if (mode != MODE_PIPELINE) {
		uint32_t w, h;

		if (argc == 9 && !strcmp(argv[8], "--sample"))
			sample = true;
		else if (argc != 8)
			return fail("expected WIDTH HEIGHT HEIGHTS.u8 NEW.rgba [--sample]");
		if (parse_dim(argv[4], max_dim, &w) ||
		    parse_dim(argv[5], max_dim, &h))
			return fail("dimensions out of range");
		out_path = argv[7];
		if (access(out_path, F_OK) == 0)
			return fail("output file exists; refusing to overwrite");
		if (!little_endian())
			return fail("non-little-endian host unsupported");
		d.w = w;
		d.h = h;
	} else if (argc != 4)
		return fail("--pipeline-only takes SHADER_DIR {direct|tiled|raster|export|raster-table|export-table}");

	if (mode == MODE_BOARD && board_gate())
		return 1;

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

	VkPhysicalDevice pd = select_device(inst, mode);
	if (!pd)
		return 1;
	if (mode != MODE_SOFTWARE && !has_drm_properties(pd))
		return fail("missing VK_EXT_physical_device_drm");
	if (mode == MODE_BOARD && real_node_gate(pd))
		return 1;

	VkQueueFlags needed = (dispatch ? VK_QUEUE_COMPUTE_BIT : 0) |
			      (draw ? VK_QUEUE_GRAPHICS_BIT : 0);
	uint32_t timestamp_bits = 0;
	uint32_t qf = queue_family(pd, needed, &timestamp_bits);
	if (qf == UINT32_MAX)
		return fail("no queue family covering required bits");
	if (draw && !format_ok(pd))
		return fail("R8G8B8A8_UINT attachment/transfer unsupported");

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

	char path[PATH_MAX];
	VkShaderModule comp = VK_NULL_HANDLE, vert = VK_NULL_HANDLE;
	VkShaderModule frag = VK_NULL_HANDLE;
	if (dispatch &&
	    (asset_path(path, sizeof(path), dir, variant, ".spv") ||
	     load_shader(dev, path, &comp)))
		return fail("failed to load compute shader");
	if (draw) {
		if (asset_path(path, sizeof(path), dir, "screen", ".spv") ||
		    load_shader(dev, path, &vert))
			return fail("failed to load vertex shader");
		if (asset_path(path, sizeof(path), dir,
			       split ? "color" : variant, ".spv") ||
		    load_shader(dev, path, &frag))
			return fail("failed to load fragment shader");
	}

	VkDescriptorSetLayout dsl;
	VkPipelineLayout pl;
	if (make_layouts(dev, &dsl, &pl))
		return fail("failed to create layouts");

	VkRenderPass rp = VK_NULL_HANDLE;
	if (draw && make_render_pass(dev, &rp))
		return fail("failed to create render pass");

	VkPipeline cpipe = VK_NULL_HANDLE, gpipe = VK_NULL_HANDLE;
	if (dispatch && make_compute_pipeline(dev, pl, comp, &cpipe))
		return fail("failed to create compute pipeline");
	if (draw && make_gfx_pipeline(dev, pl, rp, vert, frag, d.w, d.h,
				      &gpipe))
		return fail("failed to create graphics pipeline");

	if (mode == MODE_PIPELINE) {
		printf("BXM PIPELINES CREATED (no submission)\n");
		if (gpipe)
			vkDestroyPipeline(dev, gpipe, NULL);
		if (cpipe)
			vkDestroyPipeline(dev, cpipe, NULL);
		if (rp)
			vkDestroyRenderPass(dev, rp, NULL);
		vkDestroyPipelineLayout(dev, pl, NULL);
		vkDestroyDescriptorSetLayout(dev, dsl, NULL);
		if (frag)
			vkDestroyShaderModule(dev, frag, NULL);
		if (vert)
			vkDestroyShaderModule(dev, vert, NULL);
		if (comp)
			vkDestroyShaderModule(dev, comp, NULL);
		vkDestroyDevice(dev, NULL);
		vkDestroyInstance(inst, NULL);
		return 0;
	}

	VkQueue queue;
	vkGetDeviceQueue(dev, qf, 0, &queue);

	size_t pixels = (size_t)d.w * d.h;
	/* Heights are read as packed u32 words: pad to 4 bytes. */
	size_t upload_size = (pixels + 3u) & ~(size_t)3;
	/* 1,024-byte palette, or 149 x 672 RGBA tone table (400,512 B). */
	size_t lut_size = table ? 149u * 672u * 4u : 1024u;
	const char *lut_name = table ? "tones.rgba" : "palette.rgba";
	char pal_path[PATH_MAX];
	if (asset_path(pal_path, sizeof(pal_path), dir, lut_name, ""))
		return fail("palette path too long");

	/* binding 0: palette or baked tone table, then packed u32 heights */
	VkBuffer hbuf;
	VkDeviceMemory hmem;
	if (make_buffer(dev, lut_size + upload_size,
			VK_BUFFER_USAGE_STORAGE_BUFFER_BIT, &hbuf) ||
	    alloc_for_buffer(dev, pd, hbuf,
			     VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT, 0, &hmem))
		return fail("failed to create heights buffer");
	void *hp;
	if (vkMapMemory(dev, hmem, 0, VK_WHOLE_SIZE, 0, &hp))
		return fail("vkMapMemory failed");
	{
		uint8_t *bytes = hp;

		if (read_into(pal_path, lut_size, bytes) ||
		    read_into(argv[6], pixels, bytes + lut_size))
			return 1;
		memset(bytes + lut_size + pixels, 0, upload_size - pixels);
	}
	VkMappedMemoryRange hrange = {
		.sType = VK_STRUCTURE_TYPE_MAPPED_MEMORY_RANGE,
		.memory = hmem,
		.offset = 0,
		.size = VK_WHOLE_SIZE,
	};
	if (vkFlushMappedMemoryRanges(dev, 1, &hrange))
		return fail("vkFlushMappedMemoryRanges failed");
	vkUnmapMemory(dev, hmem);

	/* binding 1: split uses a packed u32 field, export the result buffer */
	VkBuffer fbuf = VK_NULL_HANDLE;
	VkDeviceMemory fmem = VK_NULL_HANDLE;
	if (split &&
	    (make_buffer(dev, pixels * 4, VK_BUFFER_USAGE_STORAGE_BUFFER_BIT,
			 &fbuf) ||
	     alloc_for_buffer(dev, pd, fbuf, 0,
			      VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT, &fmem)))
		return fail("failed to create field buffer");

	/* result buffer: transfer-dst for draw, storage for export */
	VkBuffer rbuf;
	VkDeviceMemory rmem;
	VkBufferUsageFlags ruse = draw ? VK_BUFFER_USAGE_TRANSFER_DST_BIT
				     : VK_BUFFER_USAGE_STORAGE_BUFFER_BIT;
	VkFlags rprefer = VK_MEMORY_PROPERTY_HOST_CACHED_BIT;
	if (make_buffer(dev, pixels * 4, ruse, &rbuf) ||
	    alloc_for_buffer(dev, pd, rbuf,
			     VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT, rprefer,
			     &rmem))
		return fail("failed to create result buffer");

	struct frame fr = {0};
	if (draw && make_frame(dev, pd, rp, d.w, d.h, &fr))
		return fail("failed to create framebuffer");

	VkDescriptorPoolSize ps = {
		.type = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,
		.descriptorCount = 2,
	};
	VkDescriptorPoolCreateInfo dpci = {
		.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO,
		.maxSets = 1,
		.poolSizeCount = 1,
		.pPoolSizes = &ps,
	};
	VkDescriptorPool pool;
	VkDescriptorSet ds;
	if (vkCreateDescriptorPool(dev, &dpci, NULL, &pool))
		return fail("failed to create descriptor pool");
	VkDescriptorSetAllocateInfo dsai = {
		.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO,
		.descriptorPool = pool,
		.descriptorSetCount = 1,
		.pSetLayouts = &dsl,
	};
	if (vkAllocateDescriptorSets(dev, &dsai, &ds))
		return fail("failed to allocate descriptor set");

	VkBuffer b1buf = VK_NULL_HANDLE;
	VkDeviceSize b1size = 0;
	if (split) {
		b1buf = fbuf;
		b1size = pixels * 4;
	} else if (!draw) {
		b1buf = rbuf;
		b1size = pixels * 4;
	}
	VkDescriptorBufferInfo infos[2] = {
		{.buffer = hbuf, .offset = 0, .range = lut_size + upload_size},
		{.buffer = b1buf, .offset = 0, .range = b1size},
	};
	VkWriteDescriptorSet writes[2] = {
		{
			.sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET,
			.dstSet = ds,
			.dstBinding = 0,
			.descriptorCount = 1,
			.descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,
			.pBufferInfo = &infos[0],
		},
		{
			.sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET,
			.dstSet = ds,
			.dstBinding = 1,
			.descriptorCount = 1,
			.descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,
			.pBufferInfo = &infos[1],
		},
	};
	vkUpdateDescriptorSets(dev, b1buf ? 2 : 1, writes, 0, NULL);

	VkCommandPoolCreateInfo cpci = {
		.sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO,
		.queueFamilyIndex = qf,
	};
	VkCommandPool cpool;
	VkCommandBuffer cb;
	if (vkCreateCommandPool(dev, &cpci, NULL, &cpool))
		return fail("failed to create command pool");
	VkCommandBufferAllocateInfo cai = {
		.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,
		.commandPool = cpool,
		.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY,
		.commandBufferCount = 1,
	};
	if (vkAllocateCommandBuffers(dev, &cai, &cb))
		return fail("failed to allocate command buffer");

	VkCommandBufferBeginInfo beg = {
		.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO,
	};
	if (vkBeginCommandBuffer(cb, &beg))
		return fail("vkBeginCommandBuffer failed");

	record_run(cb, dispatch, draw, split, d, pl, ds, cpipe, gpipe, rp,
		   fr.fb, fr.img, rbuf);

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
	struct timespec before, submitted, signaled;
	if (sample && clock_gettime(CLOCK_MONOTONIC, &before))
		return fail("cannot start submit sample");
	if (vkQueueSubmit(queue, 1, &si, fence))
		return fail("vkQueueSubmit failed");
	if (sample && clock_gettime(CLOCK_MONOTONIC, &submitted))
		return fail("cannot sample submit return");
	VkResult wr = vkWaitForFences(dev, 1, &fence, VK_TRUE,
				      FENCE_TIMEOUT_NS);
	if (wr == VK_TIMEOUT)
		return fail("fence timeout; GPU did not signal completion");
	if (wr != VK_SUCCESS)
		return fail("vkWaitForFences failed");
	if (sample && clock_gettime(CLOCK_MONOTONIC, &signaled))
		return fail("cannot sample fence return");

	void *rp2;
	if (vkMapMemory(dev, rmem, 0, VK_WHOLE_SIZE, 0, &rp2))
		return fail("vkMapMemory failed");
	VkMappedMemoryRange rrange = {
		.sType = VK_STRUCTURE_TYPE_MAPPED_MEMORY_RANGE,
		.memory = rmem,
		.offset = 0,
		.size = VK_WHOLE_SIZE,
	};
	if (vkInvalidateMappedMemoryRanges(dev, 1, &rrange))
		return fail("vkInvalidateMappedMemoryRanges failed");

	int rc = write_rgba(out_path, rp2, pixels * 4);
	if (!rc)
		printf("relief output written: %s\n", out_path);
	if (!rc && sample)
		printf("host-fence-sample mode=%s variant=%s width=%u height=%u "
		       "queue_family=%u timestamp_valid_bits=%u submissions=1 "
		       "submit_call_ns=%" PRId64 " wait_call_ns=%" PRId64
		       " submit_to_fence_return_ns=%" PRId64 "\n",
		       mode == MODE_BOARD ? "board" : "software", variant,
		       d.w, d.h, qf, timestamp_bits, elapsed_ns(before, submitted),
		       elapsed_ns(submitted, signaled), elapsed_ns(before, signaled));

	vkUnmapMemory(dev, rmem);
	vkDestroyFence(dev, fence, NULL);
	vkDestroyCommandPool(dev, cpool, NULL);
	vkDestroyDescriptorPool(dev, pool, NULL);
	destroy_frame(dev, &fr);
	vkDestroyBuffer(dev, rbuf, NULL);
	vkFreeMemory(dev, rmem, NULL);
	if (fbuf)
		vkDestroyBuffer(dev, fbuf, NULL);
	if (fmem)
		vkFreeMemory(dev, fmem, NULL);
	vkDestroyBuffer(dev, hbuf, NULL);
	vkFreeMemory(dev, hmem, NULL);
	if (gpipe)
		vkDestroyPipeline(dev, gpipe, NULL);
	if (cpipe)
		vkDestroyPipeline(dev, cpipe, NULL);
	if (rp)
		vkDestroyRenderPass(dev, rp, NULL);
	vkDestroyPipelineLayout(dev, pl, NULL);
	vkDestroyDescriptorSetLayout(dev, dsl, NULL);
	if (frag)
		vkDestroyShaderModule(dev, frag, NULL);
	if (vert)
		vkDestroyShaderModule(dev, vert, NULL);
	if (comp)
		vkDestroyShaderModule(dev, comp, NULL);
	vkDestroyDevice(dev, NULL);
	vkDestroyInstance(inst, NULL);
	return rc;
}
