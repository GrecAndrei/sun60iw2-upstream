/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * Linker script for Allwinner A733 XuanTie E902 (RV32EMC) firmware.
 *
 * Host SRAM A2 0x00044000..0x00053FFF (64 KiB) is mapped at
 * 0x40004000..0x40013FFF in the E902 address space.
 * The remaining 128 KiB (0x40014000..0x40033FFF) is reserved for
 * remoteproc VirtIO vrings and RPMsg coherent buffers.
 */

OUTPUT_ARCH("riscv")
ENTRY(_start)

MEMORY
{
	SRAM_A2 (rwx) : ORIGIN = 0x40004000, LENGTH = 64K
}

SECTIONS
{
	.text : ALIGN(4)
	{
		KEEP(*(.text.entry))
		*(.text .text.*)
		. = ALIGN(4);
	} > SRAM_A2

	.rodata : ALIGN(4)
	{
		*(.rodata .rodata.*)
		. = ALIGN(4);
	} > SRAM_A2

	.resource_table : ALIGN(4)
	{
		KEEP(*(.resource_table))
		. = ALIGN(4);
	} > SRAM_A2

	.data : ALIGN(4)
	{
		*(.data .data.*)
		*(.sdata .sdata.*)
		. = ALIGN(4);
	} > SRAM_A2

	.bss (NOLOAD) : ALIGN(4)
	{
		_sbss = .;
		*(.bss .bss.*)
		*(.sbss .sbss.*)
		*(COMMON)
		. = ALIGN(4);
		_ebss = .;
	} > SRAM_A2

	.trace_buffer (NOLOAD) : ALIGN(16)
	{
		_trace_start = .;
		KEEP(*(.trace_buffer))
		. = ALIGN(16);
		_trace_end = .;
	} > SRAM_A2

	.stack (NOLOAD) : ALIGN(16)
	{
		_stack_bottom = .;
		. += 0x2000;
		. = ALIGN(16);
		_stack_top = .;
	} > SRAM_A2

	/DISCARD/ :
	{
		*(.eh_frame)
		*(.eh_frame_hdr)
		*(.comment)
	}
}
