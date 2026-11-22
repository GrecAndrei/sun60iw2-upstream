/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * Startup and safe CSR trap handler for Allwinner A733 XuanTie E902 (RV32EMC).
 * Uses only RV32E registers x0..x15.
 */

	.section .text.entry, "ax"
	.globl _start
	.type _start, @function
_start:
	.option push
	.option norelax
	li	ra, 0
	li	sp, 0
	li	gp, 0
	li	tp, 0
	li	t0, 0
	li	t1, 0
	li	t2, 0
	li	s0, 0
	li	s1, 0
	li	a0, 0
	li	a1, 0
	li	a2, 0
	li	a3, 0
	li	a4, 0
	li	a5, 0

	la	sp, _stack_top
	la	t0, _trap_handler
	csrw	mtvec, t0

	/* Zero .bss and .trace_buffer */
	la	a0, _sbss
	la	a1, _trace_end
1:
	bgeu	a0, a1, 2f
	sw	zero, 0(a0)
	addi	a0, a0, 4
	j	1b
2:
	call	e902_main

3:
	wfi
	j	3b
	.option pop
	.size _start, .-_start

	.section .text, "ax"
	.balign 64
	.globl _trap_handler
	.type _trap_handler, @function
_trap_handler:
	addi	sp, sp, -16
	sw	t0, 0(sp)
	sw	t1, 4(sp)
	sw	t2, 8(sp)

	csrr	t0, mcause
	li	t1, 2			/* Illegal instruction */
	bne	t0, t1, _trap_halt

	/* Mark CSR probe fault, zero return register a0, skip 32-bit insn */
	la	t2, e902_csr_fault
	li	t1, 1
	sw	t1, 0(t2)
	li	a0, 0

	csrr	t0, mepc
	addi	t0, t0, 4
	csrw	mepc, t0

	lw	t0, 0(sp)
	lw	t1, 4(sp)
	lw	t2, 8(sp)
	addi	sp, sp, 16
	mret

_trap_halt:
	wfi
	j	_trap_halt
	.size _trap_handler, .-_trap_handler

	.macro DEF_SAFE_CSR name, csr
	.globl \name
	.type \name, @function
\name:
	la	t0, e902_csr_fault
	sw	zero, 0(t0)
	.option push
	.option norvc
	csrr	a0, \csr
	.option pop
	ret
	.size \name, .-\name
	.endm

	DEF_SAFE_CSR e902_read_misa, misa
	DEF_SAFE_CSR e902_read_mvendorid, mvendorid
	DEF_SAFE_CSR e902_read_marchid, marchid
	DEF_SAFE_CSR e902_read_mimpid, mimpid
	DEF_SAFE_CSR e902_read_mcycle, mcycle
	DEF_SAFE_CSR e902_read_mhcr, 0x7c1

	.section .bss
	.balign 4
	.globl e902_csr_fault
e902_csr_fault:
	.word 0
