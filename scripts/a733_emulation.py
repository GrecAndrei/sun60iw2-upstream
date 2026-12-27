"""Model of the A733 hardware that boot code talks to, for Unicorn.

Used by the emulate-a733-*.py scripts. The peripherals are models: UART, timer,
S_TWI0 with an AXP8191, the board ID voltage, SD card and a training processor
that always reports success. Every access is written to a trace:
"R4/W4/W2 address value pc=...", and "# " lines for UART output.
"""
import collections
import os
import subprocess
import time

import unicorn
from unicorn import arm64_const as arm64

SRAM_SIZE = 0x200000
MMIO = (0x01000000, 0x3F000000)
DRAM, DRAM_SIZE = 0x40000000, 8 << 30

# PLL_PERIPH0 as the boot ROM leaves it: 1200, 800 and 480 MHz (from the clock
# rates that Linux shows on the board, not read back from the register)
PLL_PERIPH0 = (0x020020A0, 0xF8126310)
PLLS = set(range(0x02002020, 0x02002300, 0x20)) | {0x08871000, 0x08872000, 0x08873000}
UPDATED_CLOCKS = (0x02002580, 0x02002584, 0x02002588, 0x02002C00)

UART = 0x02500000
TWI = 0x07083000
DDRCTL = (0x0A11, 0x0A51)  # upper half of the address, channel 0 and 1
DDR_PHY = range(0x0A900000, 0x0A980000)

# The board ID voltage of the 8 GB Orange Pi 4 Pro
BOARD_ID = "2521038=ffffffff,2521080=580,2521084=580,2521088=580,252108c=580"
FIXED = {
    0x0250007C: 0x06,        # UART status: transmitter empty
    0x03000024: 0x19030001,  # chip ID and revision, as on the board
    0x03006200: 0x19030000,
    0x07090160: 0x983FB0F7,  # 26 MHz crystal, read on the board
    0x0AAA0064: 7,           # training passed
    0x0AAA0068: 0,
}

DELAY_LINE = 100  # length of a clock period in steps, made up
OSCILLATOR = 1000  # count of the RAM's internal oscillator, made up
DQ_WIRING = ((4, 3, 5, 7, 0, 1, 6, 2), (3, 2, 1, 0, 5, 7, 6, 4),  # PHY input of each data line
             (1, 4, 5, 2, 7, 6, 0, 3), (6, 7, 3, 0, 4, 5, 1, 2))


def bit(n):
    return 1 << n


def registers(name, default=""):
    """Values from the environment, in hex: register=value,register=value"""
    pairs = (x.split("=") for x in os.environ.get(name, default).split(",") if x)
    return {int(k, 16): int(v, 16) for k, v in pairs}


def numbers(name, base=10):
    """Numbers from the environment, separated by colons"""
    return [int(x, base) for x in os.environ.get(name, "").split(":") if x]


def time_limit(default):
    """SECONDS_MAX from the environment, in microseconds"""
    return int(float(os.environ.get("SECONDS_MAX", default)) * 1e6)


def read_symbols(build):
    """Addresses of the symbols of the SPL in a U-Boot build directory"""
    listing = subprocess.check_output(["aarch64-linux-gnu-nm", build + "/spl/u-boot-spl"], text=True)
    return {name: int(addr, 16) for addr, _, name in map(str.split, listing.splitlines())}


class SdCard:
    """SD host controller 0 with an 8 GB SDHC card whose first sectors come from a file."""
    BASE = 0x04020000
    SECTORS = 8 << 21

    HAS_DATA = bit(9)  # flag of a command
    CLOCK_ONLY = bit(21)
    START = bit(31)

    def __init__(self, image, first, note):
        self.image, self.first, self.note = image, first, note
        self.reg = collections.defaultdict(int)
        self.resp, self.data, self.rint = [0] * 4, b"", 0
        self.app = False

    def read_sectors(self, start, count):
        out = bytearray(count * 512)
        if start + count > self.first:
            skip = max(self.first - start, 0)
            self.image.seek((start + skip - self.first) * 512)
            part = self.image.read((count - skip) * 512)
            out[skip * 512:skip * 512 + len(part)] = part
        return bytes(out)

    def read(self, reg):
        if 0x20 <= reg < 0x30:
            return self.resp[(reg - 0x20) // 4]
        if reg == 0x38:
            return self.rint
        if reg == 0x3C:  # FIFO level, empty bit
            words = min(len(self.data) // 4, 32)
            return words << 17 | (0 if words else bit(2))
        if reg == 0x200:
            word, self.data = self.data[:4], self.data[4:]
            return int.from_bytes(word, "little")
        if reg == 0:
            return self.reg[0] & ~7  # resets finish at once
        return self.reg[reg]

    def write(self, reg, value):
        if reg == 0x38:
            self.rint &= ~value
            return
        self.reg[reg] = value
        if reg == 0x18 and value & self.START:
            self.reg[reg] = value & ~self.START
            if not value & self.CLOCK_ONLY:
                self.command(value & 63, self.reg[0x1C], value & self.HAS_DATA)

    def csd(self):
        """Card-specific data, version 2"""
        size = self.SECTORS // 1024 - 1
        csd = (1 << 126 | 0x0E << 112 | 0x32 << 96 | 0x5B5 << 84 | 9 << 80 | size << 48 |
               0x7F << 39 | 9 << 22)
        return [csd >> 32 * i & 0xFFFFFFFF for i in range(4)]

    def command(self, n, arg, has_data):
        app, self.app = self.app, False
        name = f"ACMD{n}" if app else f"CMD{n}"
        size = self.reg[0x14]
        response = 0x900  # state "transfer", ready
        self.rint |= bit(2)
        self.data = b""
        if app and n == 41:
            response = 0xC0FF8000 if arg & bit(30) else 0x80FF8000
        elif app and n == 51:
            self.data = bytes.fromhex("0235800000000000")
        elif app and n == 13:
            self.data = bytes(64)  # SD status
        elif n == 55:
            self.app, response = True, 0x920
        elif n == 8 and not has_data:
            response = arg & 0xFFF
        elif n == 2:
            self.resp = [0x12345678, 0x55555555, 0x41424344, 0x03534453]
        elif n == 3:
            response = 0xAAAA0500
        elif n == 9:
            self.resp = self.csd()
        elif n == 6 and not app:  # switch function: high speed is there
            status = bytearray(64)
            status[13], status[16] = 0x03, (arg & 15) if arg & 15 != 15 else 0
            self.data = bytes(status)
        elif n in (17, 18):
            self.data = self.read_sectors(arg, size // 512)
        elif n not in (0, 7, 12, 13, 16) and not (app and n == 6):
            self.rint |= bit(8)  # no response
            name += " (not supported)"

        if n not in (2, 9):
            self.resp[0] = response
        if has_data:
            self.rint |= bit(3) | bit(14)
        self.note(f"card {name} arg {arg:08x}" + (f" {size} bytes" if has_data else ""))


class PmicFaults:
    """What goes wrong on the way to the PMIC, from the environment."""

    def __init__(self):
        self.stuck = registers("PMIC_STUCK")  # registers that keep their value
        self.side = numbers("PMIC_SIDE", 16)  # a write to the first changes the second
        self.misread = next(iter(numbers("PMIC_MISREAD")), 0)  # number of the read that is wrong

        # no answer after so many writes, until so many controller resets
        dead = numbers("PMIC_DEAD")
        self.dead_after = dead[0] if dead else bit(30)
        self.revived_by = dead[1] if dead[1:] else bit(30)

        # a write that breaks off after some bits, without START or STOP until
        # a controller reset
        self.cut = numbers("PMIC_CUT")
        # SDA stays low after so many writes, until so many clock pulses
        self.hold = numbers("PMIC_HOLD")


class PmicBus:
    """S_TWI0 with the AXP8191. Accesses go to a log: "R/W register value"."""
    ADDRESS = 0x36
    POWER_OFF = 0x55

    # Registers of the controller
    DATA, CONTROL, STATUS, RESET, LINES = 0x08, 0x0C, 0x10, 0x18, 0x20
    # Bits of the control register
    ACK, INTERRUPT, STOP, START = bit(2), bit(3), bit(4), bit(5)

    # Status codes
    IDLE, STARTED, RESTARTED = 0xF8, 0x08, 0x10
    WRITE_ACK, WRITE_NACK, DATA_SENT = 0x18, 0x20, 0x28
    READ_ACK, READ_NACK, DATA_ACK, DATA_NACK = 0x40, 0x48, 0x50, 0x58
    ARBITRATION_LOST = 0x38

    def __init__(self, log, switch_off):
        self.log = open(log, "w")
        self.switch_off = switch_off
        self.faults = PmicFaults()
        self.registers = collections.defaultdict(int, {0x0E: 0x03})
        self.registers.update(registers("PMIC"))
        self.registers.update(self.faults.stuck)
        self.writes = self.resets = 0

        self.control = self.data = self.pointer = 0
        self.status, self.interrupt = self.IDLE, False
        self.phase = "idle"  # idle, address, pointer, write or read

        self.lines, self.line_control = (1, 1), 0x3A  # SCL and SDA
        self.cut_bits = None  # bits of the write that broke off
        self.cut_register = 0
        self.lost = False  # the controller is off the bus until its reset

    def read(self, reg):
        if reg == self.CONTROL:
            busy = self.INTERRUPT | self.STOP | self.START
            return (self.control & ~busy) | (self.INTERRUPT if self.interrupt else 0)
        return {self.DATA: self.data, self.STATUS: self.status, self.RESET: 0,
                self.LINES: self.line_control}.get(reg)

    def write(self, reg, value):
        if reg == self.LINES:
            self.drive_lines(value)
            return
        if reg == self.RESET:
            self.lost = False
        if self.lost or self.held():
            if reg == self.CONTROL:
                self.control = value
                self.set_state("idle", self.ARBITRATION_LOST, interrupt=False)
            return

        if reg == self.DATA:
            self.data = value & 0xFF
        elif reg == self.RESET:
            self.resets += 1
        elif reg == self.CONTROL:
            self.control = value
            self.start_action(value)

    def set_state(self, phase, status, interrupt=True):
        self.phase, self.status, self.interrupt = phase, status, interrupt

    def start_action(self, value):
        if value & (self.START | self.STOP):
            self.cut_bits = None
        if value & self.STOP:
            self.set_state("idle", self.IDLE, interrupt=False)
        elif value & self.START:
            self.set_state("address", self.STARTED if self.phase == "idle" else self.RESTARTED)
        elif value & self.INTERRUPT:
            if self.phase == "address":
                self.send_address()
            elif self.phase == "pointer":
                self.pointer = self.data
                self.set_state("write", self.DATA_SENT)
            elif self.phase == "write":
                self.send_data()
            elif self.phase == "read":
                self.receive_data(value & self.ACK)

    def send_address(self):
        reading = self.data & 1
        dead = self.writes >= self.faults.dead_after and self.resets <= self.faults.revived_by
        answers = self.data >> 1 == self.ADDRESS and not dead
        if reading:
            self.set_state("read", self.READ_ACK if answers else self.READ_NACK)
        else:
            self.set_state("pointer", self.WRITE_ACK if answers else self.WRITE_NACK)

    def send_data(self):
        faults = self.faults
        if faults.cut and faults.cut[0] == self.writes + 1:
            self.cut_bits = [self.data >> 7 - i & 1 for i in range(faults.cut[1])]
            self.cut_register, self.lost, faults.cut = self.pointer, True, []
            self.log.write(f"# write of {self.data:02x} to {self.pointer:02x} "
                           f"cut after {len(self.cut_bits)} bits\n")
            self.set_state("idle", self.ARBITRATION_LOST)
            return

        self.registers[self.pointer] = faults.stuck.get(self.pointer, self.data)
        if faults.side and self.pointer == faults.side[0]:
            self.registers[faults.side[1]] = faults.side[2]
        self.log.write(f"W {self.pointer:02x} {self.data:02x}\n")
        self.writes += 1
        # bit 7 of this register switches the modelled PMIC off
        if self.pointer == self.POWER_OFF and self.data & bit(7):
            self.switch_off()
        self.pointer += 1
        self.set_state("write", self.DATA_SENT)

    def receive_data(self, ack):
        self.data = self.registers[self.pointer]
        self.faults.misread -= 1
        if self.faults.misread == 0:
            self.data ^= 0x55
        self.log.write(f"R {self.pointer:02x} {self.data:02x}\n")
        self.pointer += 1
        self.set_state("read", self.DATA_ACK if ack else self.DATA_NACK)

    def held(self):
        """The PMIC keeps SDA low until it has seen enough clock pulses."""
        hold = self.faults.hold
        return bool(hold) and self.writes >= hold[0] and hold[1] > 0

    def drive_lines(self, value):
        """The bus driven by hand with the line control register."""
        old_scl, old_sda = self.lines
        # bits 2 and 0 say that a line is driven by hand; bits 3 and 1 are its level
        scl = value >> 3 & 1 if value & bit(2) else 1
        if old_scl and not scl and self.held():
            self.faults.hold[1] -= 1
        sda = value >> 1 & 1 if value & bit(0) else 1
        if self.held():
            sda = 0

        if scl and not old_scl and self.cut_bits is not None:
            self.cut_bits.append(sda)
            if len(self.cut_bits) == 8:
                data = int("".join(map(str, self.cut_bits)), 2)
                self.registers[self.cut_register] = data
                self.log.write(f"W {self.cut_register:02x} {data:02x} COMPLETED BY PULSES\n")
                self.cut_bits = None
        elif scl and old_scl and sda != old_sda:
            self.cut_bits = None  # START or STOP
        self.lines = scl, sda
        self.line_control = value & 15 | sda << 4 | scl << 5


class Board:
    def __init__(self, uc, pc, lr, trace):
        self.uc, self.pc_reg, self.lr_reg = uc, pc, lr
        self.trace = open(trace, "w")
        self.pmic = PmicBus(trace + ".pmic", lambda: self.stop("switched off by the PMIC"))
        self.card = None
        self.fixed = {**FIXED, **registers("FORCE", BOARD_ID)}
        # results of the training that the PHY reports, by offset in its data
        # memory, for example RESULTS=26=0102,28=0304
        self.training_results = registers("RESULTS")

        self.uart = bytearray()
        self.until = os.environ.get("UNTIL", "~~").encode()
        # commands for the U-Boot prompt, separated by semicolons
        self.commands = [c for c in os.environ.get("TYPE", "").split(";") if c]
        self.typing = b""

        self.why = ""  # reason of the stop
        self.us = 0  # emulated time
        self.toggle = 0
        self.last = self.last2 = None  # for guess()
        self.repeats = collections.defaultdict(int)
        self.start = time.time()

    @property
    def pc(self):
        return self.uc.reg_read(self.pc_reg)

    @property
    def lr(self):
        return self.uc.reg_read(self.lr_reg)

    def stop(self, why):
        self.why = why
        self.uc.emu_stop()

    def note(self, text):
        self.trace.write(f"# {text}\n")

    def delay(self, us):
        self.us += us
        self.note(f"udelay {us}")

    def attach(self):
        first, last = MMIO[0], MMIO[0] + MMIO[1] - 1
        self.uc.hook_add(unicorn.UC_HOOK_MEM_READ, self.read, begin=first, end=last)
        self.uc.hook_add(unicorn.UC_HOOK_MEM_WRITE, self.write, begin=first, end=last)
        self.uc.hook_add(unicorn.UC_HOOK_MEM_UNMAPPED, self.unmapped)

    def unmapped(self, uc, access, addr, size, value, data):
        self.why = f"unmapped {addr:#x} pc={self.pc:#x} lr={self.lr:#x}"
        return False

    def close(self):
        self.trace.close()
        self.pmic.log.close()

    def finish(self):
        self.close()
        print(self.uart.decode(errors="replace").replace("\r", ""))
        print(f"--- stopped: {self.why} pc={self.pc:#x} lr={self.lr:#x} "
              f"{time.time() - self.start:.1f}s")

    def memory(self, addr, size):
        return int.from_bytes(self.uc.mem_read(addr, size), "little")

    def read(self, uc, access, addr, size, value, data):
        pc = self.pc
        x = self.quiet(addr)
        if x is None:
            current = self.memory(addr, size)
            x = self.status(addr, current)
            if x is not None:
                self.trace.write(f"R{size} {addr:08x} {x:0{2 * size}x} pc={pc:x}\n")
            else:
                x = self.guess(pc, addr, size, current)
        uc.mem_write(addr, int(x & ((1 << 8 * size) - 1)).to_bytes(size, "little"))

    def write(self, uc, access, addr, size, value, data):
        value &= (1 << 8 * size) - 1
        if addr == UART:
            self.print(value & 0xFF)
            return
        if UART < addr < UART + 0x1000:
            return
        self.last = None
        if TWI <= addr < TWI + 0x100:
            self.pmic.write(addr - TWI, value)
        elif self.card and addr >> 12 == SdCard.BASE >> 12:
            self.card.write(addr & 0xFFF, value)
        else:
            self.trace.write(f"W{size} {addr:08x} {value:0{2 * size}x} pc={self.pc:x}\n")

    def print(self, char):
        self.uart.append(char)
        if self.commands and self.uart.endswith(b"=> "):
            self.typing = self.commands.pop(0).encode() + b"\r"
        elif self.uart.endswith(self.until):
            self.stop("until")
        if char == ord("\n"):
            self.note(self.uart.split(b"\n")[-2].decode(errors="replace").strip())
            if self.uart.count(b"HELLO! BOOT0") > 1:
                self.stop("rebooted")

    def quiet(self, addr):
        """Registers whose accesses are not worth a trace line."""
        if addr in self.fixed:
            return self.fixed[addr]
        if self.card and addr >> 12 == SdCard.BASE >> 12:
            return self.card.read(addr & 0xFFF)
        if TWI <= addr < TWI + 0x100:
            return self.pmic.read(addr - TWI)
        if addr == UART + 0x14:  # transmitter empty, data ready
            return 0x60 | (1 if self.typing else 0)
        if addr == UART and self.typing:
            char, self.typing = self.typing[0], self.typing[1:]
            return char
        if addr == 0x08010008:  # 24 MHz counter
            self.us += 1
            return (self.us * 24) & 0xFFFFFFFF
        if addr == 0x0801000C:
            return (self.us * 24) >> 32
        if addr == 0x0AAA0008:
            self.toggle ^= 1
            return self.toggle
        return None

    def status(self, addr, current):
        """Status bits of the hardware, given the value last written."""
        if addr in PLLS:
            return (current & ~bit(26)) | bit(28)  # update done, locked
        if addr in UPDATED_CLOCKS:
            return current & ~bit(27)  # update done
        if addr >> 16 in DDRCTL:
            reg = addr & 0xFFFF
            if reg == 0x80:
                return current & ~bit(31)  # MRCTRL0.mr_wr
            if reg == 0x90:
                return 0  # MRSTAT
            if reg in (0x14, 0x514):
                return 1  # STAT: normal; DFISTAT: init complete
            if reg == 0xC84:  # SWSTAT follows SWCTL
                return self.memory(addr - 4, 4) & 1
            if reg == 0xB88:
                return 0x36000000  # queues and pipelines empty
        if addr >> 16 == 0x0A9B and addr & 0xFFFF in self.training_results:
            return self.training_results[addr & 0xFFFF]
        if addr in DDR_PHY:
            return self.ddr_phy((addr - DDR_PHY.start) // 2)
        return None

    def ddr_phy(self, reg):
        """What our SPL reads from the PHY when it starts the RAM on its own"""
        def last_written(r):
            return self.memory(DDR_PHY.start + r * 2, 2)

        if reg == 0x20021:  # command sequencer: done
            return last_written(0x20020) & 1
        if reg >> 16 != 1:
            return None
        byte, lane, offset = reg >> 12 & 15, reg >> 8 & 15, reg & 0xFF
        if offset in (0xD5, 0xD6):
            return DELAY_LINE
        if offset == 0x73:  # answer to a mode register read
            command = last_written(0x41004)  # chip select, register
            read, high = divmod((command >> 7 & 0x7F) - 35, 3)
            count = OSCILLATOR + 100 * byte + 50 * read + 25 * (command >> 15)
            value = count >> 8 if high else count & 0xFF
            return 0xFFFF * (value >> DQ_WIRING[byte].index(lane) & 1)
        return None

    def guess(self, pc, addr, size, current):
        """A plain register; offer other values when the code keeps polling."""
        key = pc, addr
        if key not in (self.last, self.last2):
            self.repeats[key] = 0
        self.repeats[key] += 1
        count = self.repeats[key]
        if self.last != key:
            self.last, self.last2 = key, self.last

        ones = (1 << 8 * size) - 1
        if count > 3:
            current = (current, ones, 0, ones >> 1 & 0x55555555, current | bit(28),
                       current & ~bit(31), 7, current)[count // 3 % 8]
        if count == 2000:
            self.stop(f"stuck poll pc={pc:#x} addr={addr:#x}")
        self.trace.write(f"R{size} {addr:08x} {current:0{2 * size}x} pc={pc:x}"
                         f"{' poll' if count > 1 else ''}{' GUESS' if count > 3 else ''}\n")
        return current


class Aarch64:
    """An AArch64 processor at EL3, with stand-ins for the registers Unicorn lacks."""
    NOP, MOV_ZERO, ERET = 0xD503201F, 0xD2800000, 0xD69F03E0
    EL3H = 0x3CD
    RMR_EL3 = (3, 6, 12, 0, 2)
    # MIDR_EL1 and MPIDR_EL1 name the boot core, a Cortex-A55; TF-A looks for it
    IDS = {(3, 0, 0, 0, 0): 0x412FD050, (3, 0, 0, 0, 5): 0x81000000}

    def __init__(self):
        self.uc = unicorn.Uc(unicorn.UC_ARCH_ARM64, unicorn.UC_MODE_ARM)
        self.uc.ctl_set_cpu_model(arm64.UC_CPU_ARM64_MAX)
        self.uc.hook_add(unicorn.UC_HOOK_INSN, self.read_register, aux1=arm64.UC_ARM64_INS_MRS)
        self.uc.hook_add(unicorn.UC_HOOK_INSN, self.write_register, aux1=arm64.UC_ARM64_INS_MSR)
        self.replaced = collections.Counter()

    def word(self, addr):
        return int.from_bytes(self.uc.mem_read(addr, 4), "little")

    def replace(self, instruction):
        """Overwrite the current instruction and run it again."""
        pc = self.uc.reg_read(arm64.UC_ARM64_REG_PC)
        self.replaced[pc] += 1
        if self.replaced[pc] > 10:
            raise RuntimeError(f"cannot replace the instruction at {pc:#x}")
        self.uc.mem_write(pc, instruction.to_bytes(4, "little"))
        self.uc.ctl_remove_cache(pc, pc + 4)
        self.uc.reg_write(arm64.UC_ARM64_REG_PC, pc)
        return True

    @staticmethod
    def is_missing(cp):
        gic = cp.crn == 12 and cp.crm >= 8 or (cp.crn, cp.crm) == (4, 6)
        disr = (cp.crn, cp.crm, cp.op2) == (12, 1, 1)
        return cp.op0 == 3 and (gic or disr or cp.crn == 15)  # 15: specific to a core

    def write_register(self, _uc, reg, cp, data):
        # boot0 enters BL31 through an RMR_EL3 reset; the emulator skips that write
        if self.is_missing(cp) or (cp.op0, cp.op1, cp.crn, cp.crm, cp.op2) == self.RMR_EL3:
            return self.replace(self.NOP)
        return False

    def read_register(self, _uc, reg, cp, data):
        if self.is_missing(cp):
            # a missing register reads as zero: MOVZ into the register the MRS named
            target = self.word(self.uc.reg_read(arm64.UC_ARM64_REG_PC)) & 31
            return self.replace(self.MOV_ZERO | target)
        value = self.IDS.get((cp.op0, cp.op1, cp.crn, cp.crm, cp.op2))
        if value is None:
            return False
        self.uc.reg_write(reg, value)
        return True

    def skip_function(self):
        self.uc.reg_write(arm64.UC_ARM64_REG_PC, self.uc.reg_read(arm64.UC_ARM64_REG_LR))

    def enter_el3(self, entry):
        """Go to an address at EL3.

        Unicorn starts at EL1 whatever PSTATE says. An exception return with
        PSTATE already at EL3h takes it to EL3 for real.
        """
        eret = 0x100
        saved = bytes(self.uc.mem_read(eret, 4))
        self.uc.mem_write(eret, self.ERET.to_bytes(4, "little"))
        self.uc.ctl_remove_cache(eret, eret + 4)
        self.uc.reg_write(arm64.UC_ARM64_REG_PSTATE, self.EL3H)
        self.uc.reg_write(arm64.UC_ARM64_REG_CP_REG, (4, 0, 3, 6, 0, self.EL3H))  # SPSR_EL3
        self.uc.reg_write(arm64.UC_ARM64_REG_CP_REG, (4, 0, 3, 6, 1, entry))  # ELR_EL3
        self.uc.reg_write(arm64.UC_ARM64_REG_ELR_EL1, entry)
        self.uc.emu_start(eret, entry, count=1)
        self.uc.mem_write(eret, saved)
        self.uc.ctl_remove_cache(eret, eret + 4)
