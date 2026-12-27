#!/usr/bin/env python3
"""Rehearse a boot of our A733 SPL over USB, with the real sunxi-fel tool.

usage: emulate-a733-fel.py SUNXI-FEL U-BOOT-BUILD-DIR

sunxi-fel runs unchanged; a733-fel-usb-shim.c replaces its USB library and this
script answers like the boot ROM in USB recovery mode. The code that the tool
and the SPL run is executed in an emulator, in AArch32 and AArch64, on the board
model of a733_emulation.py. Needs unicorn, a C compiler, the libusb headers and
aarch64-linux-gnu-nm.

The boot ROM itself is not emulated. What it is assumed to do, and what the test
therefore cannot show:
  - it keeps data in 0x46e00-0x48bff (IRQ stack at 0x48c00) and its stack below
    0xf3400, as reported in sunxi-tools pull request 223; only 0x47000-0x48bff is
    saved by sunxi-fel, to 0x72400, so the SPL must not write the rest;
  - it runs with the MMU off;
  - after a warm reset into AArch32 it continues at the address in 0x070501c4 if
    0x070501c0 holds 0xfa50392f, as on the A523.

Environment: OUT = trace file (default fel-trace.txt), UNTIL = UART text that ends
the run (default "=> "), SECONDS_MAX = limit for each run of the processor.
"""
import ctypes
import mmap
import os
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import unicorn
from unicorn import arm64_const as arm64
from unicorn import arm_const as arm

from a733_emulation import (DRAM, DRAM_SIZE, MMIO, PLL_PERIPH0, SRAM_SIZE, Aarch64, Board,
                            read_symbols, time_limit)

SHIM = Path(__file__).resolve().parent / "a733-fel-usb-shim.c"
MAP_NORESERVE = 0x4000

# Memory of the boot ROM, as in sunxi-fel: the area that the tool saves, and
# where to. The SPL must write neither the copy nor the areas that are not saved.
ROM_DATA, ROM_DATA_SIZE, ROM_DATA_COPY = 0x47000, 0x1C00, 0x72400
ROM_NOT_SAVED = ((0x46E00, 0x200), (0xF2000, 0x1400))
ROM_DATA_PATTERN = bytes((i * 7 + 3) & 0xFF for i in range(ROM_DATA_SIZE))
ROM_FILL = b"\x5A"
# What the boot ROM has set when it starts code. All of it has to come back.
ROM_STATE = {"SP": 0xF3400, "SP_irq": 0x48C00, "VBAR": 0x20000, "ICC_PMR": 0xF0, "ICC_IGRPEN1": 1}

RETURN_ADDRESS = 0x20  # of code that the boot ROM starts
# the magic and the AArch32 entry after it, as on the A523 (not read from an A733 ROM)
HOTPLUG, HOTPLUG_MAGIC = 0x070501C0, 0xFA50392F
# where an earlier return_to_fel wrote the magic; the fault is recorded in
# docs/archive/2026-12-26-usb-boot-rehearsal.md
OLD_HOTPLUG = 0x080001AC
RVBAR = 0x08001004  # start address after a reset into AArch64

SVC_MODE, IRQ_MODE = 0x13, 0x12
INTERRUPTS_OFF = 0xC0
# SVC mode, with abort, IRQ and FIQ masked
RESET_CPSR = 0x1D3
VBAR = (15, 0, 0, 12, 0, 0, 0)
WFI_ARM, WFI_ARM64 = 0xE320F003, 0xD503207F
# Accesses to system registers that Unicorn lacks, by instruction
READ_ICC_SRE = 0xEE1CEFBC  # these read into LR,
READ_GIC = {0xEE14EF16: "ICC_PMR", 0xEE1CEFFC: "ICC_IGRPEN1"}
WRITE_GIC = {0xEE041F16: "ICC_PMR", 0xEE0C1FFC: "ICC_IGRPEN1"}  # these write R1,
READ_RMR, WRITE_RMR = 0xEE1C0F50, 0xEE0C0F50  # and these use R0
RMR_AARCH64, RMR_REQUEST = 1, 2


class Failure(Exception):
    """The board would not have started."""


def shared_memory(size):
    memory = mmap.mmap(-1, size, flags=mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS | MAP_NORESERVE)
    return memory, ctypes.addressof(ctypes.c_char.from_buffer(memory))


class Machine:
    """The boot core in both states, on the same memory."""

    def __init__(self, symbols, trace):
        self.symbols = symbols
        self.cpu64 = Aarch64()
        self.uc64 = self.cpu64.uc
        self.uc32 = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_ARM)
        self.uc32.ctl_set_cpu_model(arm.UC_CPU_ARM_MAX)
        self.memory = []
        for base, size in ((0, SRAM_SIZE), MMIO, (DRAM, DRAM_SIZE)):
            memory, pointer = shared_memory(size)
            self.memory.append(memory)
            self.uc64.mem_map_ptr(base, size, unicorn.UC_PROT_ALL, pointer)
            size = min(size, (1 << 32) - base)  # AArch32 sees up to 4 GiB
            self.uc32.mem_map_ptr(base, size, unicorn.UC_PROT_ALL, pointer)

        self.board = Board(self.uc32, arm.UC_ARM_REG_PC, arm.UC_ARM_REG_LR, trace)
        self.board.until = os.environ.get("UNTIL", "=> ").encode()
        for uc in (self.uc64, self.uc32):
            self.select(uc)
            self.board.attach()
        self.uc64.mem_write(PLL_PERIPH0[0], PLL_PERIPH0[1].to_bytes(4, "little"))

        self.gic = {name: ROM_STATE[name] for name in ("ICC_PMR", "ICC_IGRPEN1")}
        self.rmr = 0
        self.in_spl = False
        self.bad_writes = []  # address and PC
        self.started_uboot = False
        self.add_hooks()
        self.start_boot_rom()

    def add_hooks(self):
        self.uc32.hook_add(unicorn.UC_HOOK_CODE, self.step_arm, begin=0, end=0x100000 - 1)

        # the wfi of return_to_fel lies between that symbol and back_in_32
        for hook, begin, end in (
                (self.udelay, self.symbols["__udelay"], self.symbols["__udelay"]),
                (self.hang, self.symbols["hang"], self.symbols["hang"]),
                (self.step_return, self.symbols["return_to_fel"], self.symbols["back_in_32"] - 1)):
            self.uc64.hook_add(unicorn.UC_HOOK_CODE, hook, begin=begin, end=end)

        for start, size in ((ROM_DATA_COPY, ROM_DATA_SIZE), *ROM_NOT_SAVED):
            self.uc64.hook_add(unicorn.UC_HOOK_MEM_WRITE, self.rom_memory_written,
                               begin=start, end=start + size - 1)

    def start_boot_rom(self):
        self.uc32.reg_write(arm.UC_ARM_REG_CPSR, INTERRUPTS_OFF | SVC_MODE)
        self.uc32.reg_write(arm.UC_ARM_REG_SP, ROM_STATE["SP"])
        self.uc32.reg_write(arm.UC_ARM_REG_CP_REG, (*VBAR, ROM_STATE["VBAR"]))
        self.write_irq_sp(ROM_STATE["SP_irq"])
        self.uc32.mem_write(ROM_DATA, ROM_DATA_PATTERN)
        for start, size in ROM_NOT_SAVED:
            self.uc32.mem_write(start, ROM_FILL * size)

    # Hooks

    def step_arm(self, uc, addr, size, data):
        if addr == RETURN_ADDRESS:
            self.board.stop("returned")
            return
        word = int.from_bytes(uc.mem_read(addr, 4), "little")
        if word == READ_ICC_SRE:
            uc.reg_write(arm.UC_ARM_REG_LR, 1)  # enabled
        elif word in READ_GIC:
            uc.reg_write(arm.UC_ARM_REG_LR, self.gic[READ_GIC[word]])
        elif word in WRITE_GIC:
            self.gic[WRITE_GIC[word]] = uc.reg_read(arm.UC_ARM_REG_R1)
        elif word == READ_RMR:
            uc.reg_write(arm.UC_ARM_REG_R0, self.rmr)
        elif word == WRITE_RMR:
            self.rmr = uc.reg_read(arm.UC_ARM_REG_R0)
        # a WFI after an RMR request is the warm reset into the state it names
        elif word == WFI_ARM and self.rmr & RMR_REQUEST:
            state = "AArch64" if self.rmr & RMR_AARCH64 else "AArch32"
            self.board.stop(f"reset to {state}")
            return
        else:
            return
        uc.reg_write(arm.UC_ARM_REG_PC, addr + 4)

    def step_return(self, uc, addr, size, data):
        if self.cpu64.word(addr) == WFI_ARM64:
            self.board.stop("reset to AArch32")

    def udelay(self, uc, addr, size, data):
        self.board.delay(uc.reg_read(arm64.UC_ARM64_REG_X0))
        self.cpu64.skip_function()

    def hang(self, uc, addr, size, data):
        self.board.stop("hang")

    def rom_memory_written(self, uc, access, addr, size, value, data):
        if self.in_spl:
            self.bad_writes.append((addr, self.board.pc))

    # Running code

    def select(self, uc):
        """Point the board model at the processor that runs now."""
        self.board.uc = uc
        if uc is self.uc32:
            self.board.pc_reg, self.board.lr_reg = arm.UC_ARM_REG_PC, arm.UC_ARM_REG_LR
        else:
            self.board.pc_reg, self.board.lr_reg = arm64.UC_ARM64_REG_PC, arm64.UC_ARM64_REG_LR

    def forget_code(self):
        for uc in (self.uc32, self.uc64):
            uc.ctl_remove_cache(0, SRAM_SIZE)

    def run(self, uc, start):
        """Run until something stops the processor, and return what it was."""
        self.select(uc)
        self.board.why = ""
        try:
            uc.emu_start(start, 0xFFFFFFFF, timeout=time_limit(60))
        except unicorn.UcError as e:
            return f"{e} at pc={self.board.pc:#x} lr={self.board.lr:#x}"
        return self.board.why or f"no end within the time limit, pc={self.board.pc:#x}"

    def execute(self, address):
        """The FEL request "execute": run until the code returns to the boot ROM."""
        self.forget_code()
        self.uc32.reg_write(arm.UC_ARM_REG_LR, RETURN_ADDRESS)
        why = self.run(self.uc32, address)
        if why == "reset to AArch64":
            if not self.symbols["_start"] <= self.cpu64.word(RVBAR) < SRAM_SIZE:
                self.started_uboot = True  # by the tool, which does not wait for it
                return
            why = self.run_spl()
        if why != "returned":
            raise Failure(f"the code did not return: {why}")

    def run_spl(self):
        """From the reset into AArch64 to the return to the boot ROM"""
        entry = self.enter_aarch64()
        print(f"    [reset into AArch64 at {entry:#x}]", flush=True)
        self.in_spl = True
        why = self.run(self.uc64, entry)
        self.in_spl = False
        if why != "reset to AArch32":
            return why

        magic = self.cpu64.word(HOTPLUG)
        if magic != HOTPLUG_MAGIC:
            raise Failure(f"the SPL reset into AArch32, but {HOTPLUG:#010x} holds {magic:08x}, not the "
                          f"hotplug magic ({OLD_HOTPLUG:#010x} holds {self.cpu64.word(OLD_HOTPLUG):08x}): "
                          "the boot ROM would start over")
        entry = self.cpu64.word(HOTPLUG + 4)
        print(f"    [reset into AArch32, boot ROM continues at {entry:#x}]", flush=True)
        self.reset_aarch32()
        return self.run(self.uc32, entry)

    def enter_aarch64(self):
        """Warm reset into AArch64 at EL3."""
        self.rmr = 0
        entry = self.cpu64.word(RVBAR) | self.cpu64.word(RVBAR + 4) << 32
        self.forget_code()
        self.select(self.uc64)
        self.cpu64.enter_el3(entry)
        return entry

    def reset_aarch32(self):
        self.forget_code()
        self.uc32.reg_write(arm.UC_ARM_REG_CPSR, RESET_CPSR)
        for reg in (arm.UC_ARM_REG_SP, arm.UC_ARM_REG_LR):
            self.uc32.reg_write(reg, 0)
        self.uc32.reg_write(arm.UC_ARM_REG_CP_REG, (*VBAR, 0))
        self.write_irq_sp(0)
        self.gic = dict.fromkeys(self.gic, 0)

    # State of the boot ROM

    def in_irq_mode(self, access):
        """The stack pointer of the IRQ mode is only there in that mode."""
        cpsr = self.uc32.reg_read(arm.UC_ARM_REG_CPSR)
        self.uc32.reg_write(arm.UC_ARM_REG_CPSR, cpsr & ~31 | IRQ_MODE)
        result = access()
        self.uc32.reg_write(arm.UC_ARM_REG_CPSR, cpsr)
        return result

    def write_irq_sp(self, value):
        self.in_irq_mode(lambda: self.uc32.reg_write(arm.UC_ARM_REG_SP, value))

    def rom_state(self):
        return {"SP": self.uc32.reg_read(arm.UC_ARM_REG_SP),
                "SP_irq": self.in_irq_mode(lambda: self.uc32.reg_read(arm.UC_ARM_REG_SP)),
                "VBAR": self.uc32.reg_read(arm.UC_ARM_REG_CP_REG, VBAR), **self.gic}

    def check_boot_rom(self):
        """The SPL has to leave the boot ROM as it was."""
        for name, value in self.rom_state().items():
            if value != ROM_STATE[name]:
                raise Failure(f"{name} is {value:#x} after the SPL, the boot ROM had {ROM_STATE[name]:#x}")
        if self.bad_writes:
            addr, pc = self.bad_writes[0]
            raise Failure(f"{len(self.bad_writes)} writes into the boot ROM's memory, "
                          f"first to {addr:#x} from pc={pc:#x}")
        if self.uc64.mem_read(ROM_DATA, ROM_DATA_SIZE) != ROM_DATA_PATTERN:
            raise Failure("the boot ROM's swapped data did not come back")
        for start, size in ROM_NOT_SAVED:
            if self.uc64.mem_read(start, size) != ROM_FILL * size:
                raise Failure(f"the boot ROM's memory at {start:#x} was changed")


class Usb:
    """The boot ROM's side of the FEL protocol."""
    USB_READ = 0x11
    VERSION, WRITE, EXECUTE, READ = 0x001, 0x101, 0x102, 0x103

    STATUS = bytes.fromhex("ffff000000000000")
    DONE = b"AWUS" + bytes(9)
    A733 = b"AWUSBFEX" + struct.pack("<IIHBBI8x", 0x1903 << 8, 1, 1, 0x44, 8, 0x45000)

    def __init__(self, machine):
        self.machine = machine
        self.answers = []  # to the FEL requests, for the tool to read
        self.to_send = bytearray()
        self.expected = None  # length of the data that the tool is sending
        self.received = bytearray()
        self.write_to = None  # address of a FEL write that waits for its data
        self.run_at = None

    def receive(self, data):
        if self.expected is None:
            self.start_transfer(data)
            return
        self.received += data
        if len(self.received) < self.expected:
            return

        self.expected = None
        self.to_send = bytearray(self.DONE)
        if self.write_to is not None:
            self.machine.uc64.mem_write(self.write_to, bytes(self.received))
            self.write_to = None
            self.answers.append(self.STATUS)
        else:
            self.fel_request(*struct.unpack_from("<III", self.received))

    def start_transfer(self, header):
        if header[:4] != b"AWUC":
            raise Failure(f"unknown USB request {header[:16].hex()}")
        length, request = struct.unpack_from("<I4xH", header, 8)
        if request == self.USB_READ:
            answer = self.answers.pop(0)
            if len(answer) != length:
                raise Failure(f"the tool reads {length} bytes, the boot ROM has {len(answer)}")
            self.to_send = bytearray(answer + self.DONE)
        else:
            self.expected, self.received = length, bytearray()

    def fel_request(self, request, address, length):
        if request == self.VERSION:
            self.answers += [self.A733, self.STATUS]
        elif request == self.WRITE:
            self.write_to = address
        elif request == self.EXECUTE:
            self.answers.append(self.STATUS)
            self.run_at = address
        elif request == self.READ:
            self.answers += [bytes(self.machine.uc64.mem_read(address, length)), self.STATUS]
        else:
            raise Failure(f"unknown FEL request {request:#x}")

    def serve(self, rx, tx):
        """Handle the transfers of the shim: "O" or "I", length, data."""
        while len(head := rx.read(5)) == 5:
            direction, length = struct.unpack("<cI", head)
            if direction == b"O":
                self.receive(rx.read(length))
                continue

            data, self.to_send = self.to_send[:length], self.to_send[length:]
            if len(data) != length:
                raise Failure(f"the tool reads {length} bytes, the boot ROM sent {len(data)}")
            tx.write(data)
            tx.flush()
            # as on the chip: acknowledge the request, then run the code
            if self.run_at is not None and not self.to_send and not self.answers:
                address, self.run_at = self.run_at, None
                self.machine.execute(address)


def run_tool(tool, image, machine):
    """Let sunxi-fel boot the image on the machine."""
    with tempfile.TemporaryDirectory() as directory:
        shim = directory + "/shim.so"
        subprocess.check_call([os.environ.get("CC", "cc"), "-shared", "-fPIC", "-O2",
                               "-o", shim, SHIM])
        from_tool, tool_out = os.pipe()
        tool_in, to_tool = os.pipe()
        env = {**os.environ, "LD_PRELOAD": shim,
               "FEL_SHIM_OUT": str(tool_out), "FEL_SHIM_IN": str(tool_in)}
        child = subprocess.Popen([tool, "-v", "uboot", image], env=env, pass_fds=(tool_out, tool_in))
        os.close(tool_out)
        os.close(tool_in)
        try:
            with os.fdopen(from_tool, "rb") as rx, os.fdopen(to_tool, "wb") as tx:
                Usb(machine).serve(rx, tx)
        except BaseException:
            child.kill()
            raise
        finally:
            status = child.wait(timeout=30)
            print(f"--- sunxi-fel ended with status {status}")
    if status:
        raise Failure(f"sunxi-fel failed with status {status}")


def rehearse(tool, build, machine):
    run_tool(tool, build + "/u-boot-sunxi-with-spl.bin", machine)
    machine.check_boot_rom()
    if not machine.started_uboot:
        raise Failure(f"the tool did not start U-Boot (last stop: {machine.board.why})")

    entry = machine.enter_aarch64()
    print(f"--- TF-A entered at {entry:#x}, running")
    why = machine.run(machine.uc64, entry)
    if why != "until":
        raise Failure(f"no U-Boot prompt: {why}")

    text = machine.board.uart.decode(errors="replace")
    spl, uboot = re.search(r"DRAM: (\d+) MiB", text), re.search(r"DRAM:  (\d+) GiB", text)
    if not spl or not uboot or int(spl[1]) != 1024 * int(uboot[1]):
        raise Failure("U-Boot does not have the RAM size that the SPL found")


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    tool, build = sys.argv[1:]
    machine = Machine(read_symbols(build), os.environ.get("OUT", "fel-trace.txt"))

    failure = None
    try:
        rehearse(tool, build, machine)
    except Failure as e:
        failure = e
    print(machine.board.uart.decode(errors="replace").replace("\r", ""))
    machine.board.close()
    if failure:
        print(f"--- FAILED: {failure}")
        return 1
    print("--- OK: SPL over USB, back to the boot ROM with its state intact, U-Boot prompt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
