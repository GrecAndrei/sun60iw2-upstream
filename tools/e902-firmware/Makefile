# SPDX-License-Identifier: GPL-2.0-only
# Build Allwinner A733 XuanTie E902 (RV32EMC) bare-metal VirtIO RPMsg firmware.

CLANG ?= clang
LLD ?= $(shell command -v ld.lld 2>/dev/null || find "$$(rustc --print sysroot 2>/dev/null)" -name ld.lld 2>/dev/null | head -n 1)
OUT_DIR ?= ../../../../artifacts/builds/e902-firmware
ELF := $(OUT_DIR)/a733-e902.elf

CFLAGS := --target=riscv32 -march=rv32emc_zicsr -mabi=ilp32e \
	-ffreestanding -nostdlib -fno-builtin -fno-pic -fno-pie \
	-Os -Wall -Wextra -Werror
ASFLAGS := --target=riscv32 -march=rv32emc_zicsr -mabi=ilp32e \
	-ffreestanding -nostdlib
LDFLAGS := -T e902.ld --gc-sections -nostdlib -m elf32lriscv

OBJS := $(OUT_DIR)/start.o $(OUT_DIR)/main.o

.PHONY: all clean

all: $(ELF)

$(OUT_DIR):
	mkdir -p $(OUT_DIR)

$(OUT_DIR)/start.o: start.S | $(OUT_DIR)
	$(CLANG) $(ASFLAGS) -c $< -o $@

$(OUT_DIR)/main.o: main.c | $(OUT_DIR)
	$(CLANG) $(CFLAGS) -c $< -o $@

$(ELF): $(OBJS) e902.ld
	@test -n "$(LLD)" || { echo "error: ld.lld not found" >&2; exit 1; }
	$(LLD) $(LDFLAGS) $(OBJS) -o $@
	llvm-readelf -h -S -l $@ | grep -E 'Class|Machine|Flags|Entry|resource_table|trace_buffer|LOAD'

clean:
	rm -f $(OBJS) $(ELF)
