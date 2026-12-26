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

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import unicorn  # noqa: E402
from unicorn.arm64_const import *  # noqa: E402,F403
from unicorn.arm_const import *  # noqa: E402,F403
from a733_emulation import MMIO, Board  # noqa: E402

tool, build = sys.argv[1], sys.argv[2]
LIMIT = int(float(os.environ.get("SECONDS_MAX", "60")) * 1e6)
symbols = {}
for line in subprocess.check_output(["aarch64-linux-gnu-nm", build + "/spl/u-boot-spl"], text=True).splitlines():
    addr, _, name = line.split()
    symbols[name] = int(addr, 16)

SRAM, DRAM, DRAM_SIZE = 0x200000, 0x40000000, 8 << 30
BROM_AREA, BROM_SIZE, BROM_SAVED = 0x47000, 0x1C00, 0x72400  # as in sunxi-fel
# the saved copy and the boot ROM's memory that is not saved: the SPL must not write these
PROTECTED = ((BROM_SAVED, BROM_SIZE), (0x46E00, 0x200), (0xF2000, 0x1400))
SENTINEL = 0x20  # "return address" of code that the boot ROM starts
HOTPLUG, MAGIC, RVBAR = 0x070501C0, 0xFA50392F, 0x08001004
WFI32, WFI64 = 0xE320F003, 0xD503207F
# what the boot ROM has set when it starts code; all have to come back
STATE = {"SP": 0xF3400, "SP_irq": 0x48C00, "VBAR": 0x20000, "ICC_PMR": 0xF0, "ICC_IGRPEN1": 1}


def backing(size):
    m = mmap.mmap(-1, size, flags=mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS | 0x4000)  # MAP_NORESERVE
    return m, ctypes.addressof(ctypes.c_char.from_buffer(m))


regions = [(0, SRAM), MMIO, (DRAM, DRAM_SIZE)]
memory = [backing(size) for _, size in regions]
uc32 = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_ARM)
uc32.ctl_set_cpu_model(UC_CPU_ARM_MAX)
uc64 = unicorn.Uc(unicorn.UC_ARCH_ARM64, unicorn.UC_MODE_ARM)
uc64.ctl_set_cpu_model(UC_CPU_ARM64_MAX)
for (base, size), (_, ptr) in zip(regions, memory):
    uc64.mem_map_ptr(base, size, unicorn.UC_PROT_ALL, ptr)
    size32 = min(size, (1 << 32) - base)  # AArch32 sees up to 4 GiB
    uc32.mem_map_ptr(base, size32, unicorn.UC_PROT_ALL, ptr)

board = Board(uc32, UC_ARM_REG_PC, UC_ARM_REG_LR, os.environ.get("OUT", "fel-trace.txt"))
board.until = os.environ.get("UNTIL", "=> ").encode()
board.attach(unicorn)
board.uc, board.pc_reg, board.lr_reg = uc64, UC_ARM64_REG_PC, UC_ARM64_REG_LR
board.attach(unicorn)
uc64.mem_write(0x020020A0, (0xF8126310).to_bytes(4, "little"))  # PLL_PERIPH0

event = None  # why the processor stopped
started_uboot = False
gic = dict(ICC_PMR=STATE["ICC_PMR"], ICC_IGRPEN1=STATE["ICC_IGRPEN1"])
rmr = 0


def select(uc):
    """Point the board model at the processor that runs now."""
    board.uc = uc
    board.pc_reg, board.lr_reg = ((UC_ARM_REG_PC, UC_ARM_REG_LR) if uc is uc32
                                  else (UC_ARM64_REG_PC, UC_ARM64_REG_LR))


def stop(uc, why):
    global event
    event = why
    uc.emu_stop()


def board_stop(why):
    stop(board.uc, why)


board.stop = board_stop


def forget_code(start=0, end=SRAM):
    for uc in (uc32, uc64):
        uc.ctl_remove_cache(start, end)


# AArch32: the system registers that unicorn lacks, by instruction word
ICC_READ = {0xEE1CEFBC: None, 0xEE14EF16: "ICC_PMR", 0xEE1CEFFC: "ICC_IGRPEN1"}
ICC_WRITE = {0xEE041F16: "ICC_PMR", 0xEE0C1FFC: "ICC_IGRPEN1"}


def code32(uc, addr, size, data):
    if addr == SENTINEL:
        stop(uc, "returned")
        return
    word = int.from_bytes(uc.mem_read(addr, 4), "little")
    skip = True
    if word in ICC_READ:  # mrc into lr; ICC_SRE reads as "enabled"
        uc.reg_write(UC_ARM_REG_LR, gic[ICC_READ[word]] if ICC_READ[word] else 1)
    elif word in ICC_WRITE:  # mcr from r1
        gic[ICC_WRITE[word]] = uc.reg_read(UC_ARM_REG_R1)
    elif word == 0xEE1C0F50:  # mrc RMR into r0
        uc.reg_write(UC_ARM_REG_R0, rmr)
    elif word == 0xEE0C0F50:  # mcr RMR from r0
        globals()["rmr"] = uc.reg_read(UC_ARM_REG_R0)
    elif word == WFI32 and rmr & 2:
        stop(uc, "reset to AArch64" if rmr & 1 else "reset to AArch32")
        return
    else:
        skip = False
    if skip:
        uc.reg_write(UC_ARM_REG_PC, addr + 4)


uc32.hook_add(unicorn.UC_HOOK_CODE, code32, begin=0, end=0x100000 - 1)

# AArch64: the same patching of missing registers as emulate-a733-spl.py
patched = {}


def instruction_register(pc):
    return int.from_bytes(uc64.mem_read(pc, 4), "little") & 31


def replace_missing(cp, replacement):
    is_gic = cp.crn == 12 and cp.crm >= 8 or (cp.crn, cp.crm) == (4, 6)
    disr = (cp.crn, cp.crm, cp.op2) == (12, 1, 1)
    if cp.op0 != 3 or not (is_gic or disr or cp.crn == 15):
        return False
    pc = board.pc
    patched[pc] = patched.get(pc, 0) + 1
    if patched[pc] > 10:
        board_stop(f"cannot replace the instruction at {pc:#x}")
    uc64.mem_write(pc, replacement.to_bytes(4, "little"))
    uc64.ctl_remove_cache(pc, pc + 4)
    uc64.reg_write(UC_ARM64_REG_PC, pc)
    return True


def write_sysreg(_uc, reg, cp, data):
    if (cp.op0, cp.op1, cp.crn, cp.crm, cp.op2) == (3, 6, 12, 0, 2):  # RMR_EL3
        uc64.mem_write(board.pc, (0xD503201F).to_bytes(4, "little"))
        uc64.ctl_remove_cache(board.pc, board.pc + 4)
        uc64.reg_write(UC_ARM64_REG_PC, board.pc)
        return True
    return replace_missing(cp, 0xD503201F)  # nop


def read_sysreg(_uc, reg, cp, data):
    if replace_missing(cp, 0xD2800000 | instruction_register(board.pc)):
        return True
    ids = {(0, 0): 0x412FD050, (0, 5): 0x81000000}  # MIDR_EL1, MPIDR_EL1
    if (cp.op0, cp.op1, cp.crn) == (3, 0, 0) and (cp.crm, cp.op2) in ids:
        uc64.reg_write(reg, ids[cp.crm, cp.op2])
        return True
    return False


def code64(uc, addr, size, data):
    if addr == symbols["__udelay"]:
        us = uc.reg_read(UC_ARM64_REG_X0)
        board.us += us
        board.note(f"udelay {us}")
        uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR))
    elif addr == symbols["hang"]:
        stop(uc, "hang")
    elif int.from_bytes(uc.mem_read(addr, 4), "little") == WFI64:
        stop(uc, "reset to AArch32")


uc64.hook_add(unicorn.UC_HOOK_INSN, read_sysreg, aux1=UC_ARM64_INS_MRS)
uc64.hook_add(unicorn.UC_HOOK_INSN, write_sysreg, aux1=UC_ARM64_INS_MSR)
# the wfi of return_to_fel lies between that symbol and back_in_32
for a in (symbols["__udelay"], symbols["hang"]):
    uc64.hook_add(unicorn.UC_HOOK_CODE, code64, begin=a, end=a)
uc64.hook_add(unicorn.UC_HOOK_CODE, code64,
              begin=symbols["return_to_fel"], end=symbols["back_in_32"] - 1)

# The SPL must not write the boot ROM's memory, nor where it was swapped to
clobbered = []
watching = False


def brom_data_written(uc, access, addr, size, value, data):
    if watching:
        clobbered.append((addr, board.pc))


for start, size in PROTECTED:
    uc64.hook_add(unicorn.UC_HOOK_MEM_WRITE, brom_data_written, begin=start, end=start + size - 1)

uc32.reg_write(UC_ARM_REG_CPSR, 0xD3)  # SVC, interrupts off
uc32.reg_write(UC_ARM_REG_SP, STATE["SP"])
uc32.reg_write(UC_ARM_REG_CP_REG, (15, 0, 0, 12, 0, 0, 0, STATE["VBAR"]))
canary = bytes((i * 7 + 3) & 0xFF for i in range(BROM_SIZE))
uc32.mem_write(BROM_AREA, canary)
for start, size in PROTECTED[1:]:
    uc32.mem_write(start, bytes([0x5A]) * size)


def irq_sp(value=None):
    """Read or set the stack pointer of the IRQ mode by going there."""
    cpsr = uc32.reg_read(UC_ARM_REG_CPSR)
    uc32.reg_write(UC_ARM_REG_CPSR, cpsr & ~31 | 0x12)
    if value is not None:
        uc32.reg_write(UC_ARM_REG_SP, value)
    result = uc32.reg_read(UC_ARM_REG_SP)
    uc32.reg_write(UC_ARM_REG_CPSR, cpsr)
    return result


def word_at(addr):
    return int.from_bytes(uc64.mem_read(addr, 4), "little")


irq_sp(STATE["SP_irq"])


def run(uc, start):
    global event
    event = None
    select(uc)
    try:
        uc.emu_start(start, 0xFFFFFFFF, timeout=LIMIT)
    except unicorn.UcError as e:
        event = f"{e} at pc={board.pc:#x} lr={uc.reg_read(board.lr_reg):#x}"
    return event or f"no end within the time limit, pc={board.pc:#x}"


def enter_aarch64():
    """Warm reset into AArch64 at the address in RVBAR, at EL3."""
    global rmr
    rmr = 0
    entry = word_at(RVBAR) | word_at(RVBAR + 4) << 32
    eret, el3h = 0x100, 0x3CD
    saved = bytes(uc64.mem_read(eret, 4))
    uc64.mem_write(eret, bytes.fromhex("e0039fd6"))
    forget_code()
    uc64.reg_write(UC_ARM64_REG_PSTATE, el3h)
    uc64.reg_write(UC_ARM64_REG_CP_REG, (4, 0, 3, 6, 0, el3h))  # SPSR_EL3
    uc64.reg_write(UC_ARM64_REG_CP_REG, (4, 0, 3, 6, 1, entry))  # ELR_EL3
    uc64.reg_write(UC_ARM64_REG_ELR_EL1, entry)
    select(uc64)
    uc64.emu_start(eret, entry, count=1)
    uc64.mem_write(eret, saved)
    return entry


class Lost(Exception):
    """The boot ROM would not come back."""


def execute(address):
    """The FEL request 'execute': run until the code returns to the boot ROM."""
    global watching
    forget_code()
    uc32.reg_write(UC_ARM_REG_LR, SENTINEL)
    cpu, pc = uc32, address
    while True:
        why = run(cpu, pc)
        if why == "returned":
            watching = False
            return
        if why == "reset to AArch64":
            if not symbols["_start"] <= word_at(RVBAR) < SRAM:  # the tool starts U-Boot
                global started_uboot
                started_uboot = True
                return
            entry = enter_aarch64()
            print(f"    [reset into AArch64 at {entry:#x}]", flush=True)
            cpu, pc = uc64, entry
            watching = True
        elif why == "reset to AArch32" and cpu is uc64:
            watching = False
            if word_at(HOTPLUG) != MAGIC:
                old = word_at(0x080001AC)
                raise Lost(f"the SPL reset into AArch32, but 0x{HOTPLUG:08x} holds {word_at(HOTPLUG):08x}, "
                           f"not the hotplug magic (0x080001ac holds {old:08x}): the boot ROM would start over")
            cpu, pc = uc32, word_at(HOTPLUG + 4)
            print(f"    [reset into AArch32, boot ROM continues at {pc:#x}]", flush=True)
            forget_code()
            uc32.reg_write(UC_ARM_REG_CPSR, 0x1D3)
            for reg in (UC_ARM_REG_SP, UC_ARM_REG_LR):
                uc32.reg_write(reg, 0)
            uc32.reg_write(UC_ARM_REG_CP_REG, (15, 0, 0, 12, 0, 0, 0, 0))  # a reset clears VBAR
            gic.update(ICC_PMR=0, ICC_IGRPEN1=0)
            select(uc32)
            irq_sp(0)
        else:
            raise Lost(f"the code did not return: {why}")


class Usb:
    """The boot ROM's side of the FEL protocol."""

    def __init__(self):
        self.pending = []  # what the tool will read: bytes, or a call to make first
        self.usb = None  # (request, length) of the current USB transfer
        self.got = bytearray()
        self.write_to = None  # address of a FEL write that waits for its data
        self.run_at = None

    def status(self):
        return bytes.fromhex("ffff000000000000")

    def received(self, data):
        if self.usb is None:
            assert data[:4] == b"AWUC", data[:16]
            request, length = struct.unpack_from("<H", data, 16)[0], struct.unpack_from("<I", data, 8)[0]
            self.usb, self.got = (request, length), bytearray()
            if request == 0x11:  # the tool reads
                payload = self.pending.pop(0)
                assert len(payload) == length, (len(payload), length)
                self.to_send = bytearray(payload + b"AWUS" + bytes(9))
                self.usb = None
            return
        self.got += data
        if len(self.got) < self.usb[1]:
            return
        payload, self.usb = bytes(self.got), None
        self.to_send = bytearray(b"AWUS" + bytes(9))
        if self.write_to is not None:
            uc64.mem_write(self.write_to, payload)
            self.write_to = None
            self.pending.append(self.status())
            return
        request, address, length = struct.unpack_from("<III", payload)
        if request == 0x001:  # version: the A733
            self.pending += [b"AWUSBFEX" + struct.pack("<IIHBBI8x", 0x1903 << 8, 1, 1, 0x44, 8, 0x45000),
                             self.status()]
        elif request == 0x101:
            self.write_to = address
        elif request == 0x102:
            self.pending.append(self.status())
            self.run_at = address
        elif request == 0x103:
            self.pending += [bytes(uc64.mem_read(address, length)), self.status()]
        else:
            raise Lost(f"unknown FEL request {request:#x}")

    def serve(self, rx, tx):
        self.to_send = bytearray()
        while True:
            head = rx.read(5)
            if len(head) < 5:
                return
            kind, length = head[:1], int.from_bytes(head[1:], "little")
            if kind == b"O":
                self.received(rx.read(length))
                continue
            data, self.to_send = self.to_send[:length], self.to_send[length:]
            assert len(data) == length, (len(data), length)
            tx.write(data)
            tx.flush()
            # as on the chip: acknowledge the request, then run the code
            if self.run_at is not None and not self.to_send and not self.pending:
                address, self.run_at = self.run_at, None
                execute(address)


def main():
    failed = None
    with tempfile.TemporaryDirectory() as tmp:
        shim = tmp + "/shim.so"
        subprocess.check_call([os.environ.get("CC", "cc"), "-shared", "-fPIC", "-O2", "-o", shim,
                               HERE + "/a733-fel-usb-shim.c"])
        to_emu, from_emu = os.pipe(), os.pipe()
        env = dict(os.environ, LD_PRELOAD=shim, FEL_SHIM_OUT=str(to_emu[1]), FEL_SHIM_IN=str(from_emu[0]))
        image = build + "/u-boot-sunxi-with-spl.bin"
        child = subprocess.Popen([tool, "-v", "uboot", image], env=env, pass_fds=(to_emu[1], from_emu[0]))
        os.close(to_emu[1])
        os.close(from_emu[0])
        usb = Usb()
        with os.fdopen(to_emu[0], "rb") as rx, os.fdopen(from_emu[1], "wb") as tx:
            try:
                usb.serve(rx, tx)
            except Lost as e:
                failed = str(e)
                child.kill()
        code = child.wait(timeout=30)
    print(f"--- sunxi-fel ended with status {code}")
    if not failed and code:
        failed = f"sunxi-fel failed with status {code}"
    for name, value in (("SP", uc32.reg_read(UC_ARM_REG_SP)), ("SP_irq", irq_sp()),
                        ("VBAR", uc32.reg_read(UC_ARM_REG_CP_REG, (15, 0, 0, 12, 0, 0, 0))),
                        *gic.items()):
        if not failed and value != STATE[name]:
            failed = f"{name} is {value:#x} after the SPL, the boot ROM had {STATE[name]:#x}"
    if not failed and clobbered:
        failed = (f"{len(clobbered)} writes into the boot ROM's memory, first to "
                  f"{clobbered[0][0]:#x} from pc={clobbered[0][1]:#x}")
    if not failed and bytes(uc64.mem_read(BROM_AREA, BROM_SIZE)) != canary:
        failed = "the boot ROM's swapped data did not come back"
    for start, size in PROTECTED[1:]:
        if not failed and bytes(uc64.mem_read(start, size)) != bytes([0x5A]) * size:
            failed = f"the boot ROM's memory at {start:#x} was changed"
    if not failed and not started_uboot:
        failed = f"the tool did not start U-Boot (last stop: {event})"
    if not failed:
        entry = enter_aarch64()
        print(f"--- TF-A entered at {entry:#x}, running")
        why = run(uc64, entry)
        if why != "until":
            failed = f"no U-Boot prompt: {why}"
    text = board.uart.decode(errors="replace")
    found = re.search(r"DRAM: (\d+) MiB", text), re.search(r"DRAM:  (\d+) GiB", text)
    if not failed and not (all(found) and int(found[0][1]) == 1024 * int(found[1][1])):
        failed = "U-Boot does not have the RAM size that the SPL found"
    print(text.replace("\r", ""))
    board.trace.close()
    board.pmic_log.close()
    print("--- FAILED: " + failed if failed else
          "--- OK: SPL over USB, back to the boot ROM with its state intact, U-Boot prompt")
    sys.exit(1 if failed else 0)


main()
