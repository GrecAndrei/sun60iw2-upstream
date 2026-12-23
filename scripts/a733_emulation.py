"""Model of the A733 hardware that boot code talks to, for Unicorn.

Used by emulate-a733-boot0.py and emulate-a733-spl.py. The peripherals are
models: UART, timer, S_TWI0 with an AXP8191, the board ID voltage and a
training processor that always reports success. Every access is written to a
trace: "R4/W4/W2 address value pc=...", and "# " lines for UART output.
"""
import collections
import os
import time

MMIO = (0x01000000, 0x3F000000)


def registers(name):
    """Values from the environment, in hex: register=value,register=value"""
    return {int(k, 16): int(v, 16) for k, v in
            (x.split("=") for x in os.environ.get(name, "").split(",") if x)}


# The board ID voltage of the 8 GB Orange Pi 4 Pro
BOARD_ID = "2521038=ffffffff,2521080=580,2521084=580,2521088=580,252108c=580"
PLLS = set(range(0x02002020, 0x02002300, 0x20)) | {0x08871000, 0x08872000, 0x08873000}
# Results of the training that the emulated PHY reports: offset in its data
# memory = 16-bit value, in hex, for example RESULTS=26=0102,28=0304
TRAINING_RESULTS = registers("RESULTS")


def bit(n):
    return 1 << n


DELAY_LINE = 100  # length of a clock period in steps, made up
OSCILLATOR = 1000  # count of the RAM's internal oscillator, made up
DQ_WIRING = ((4, 3, 5, 7, 0, 1, 6, 2), (3, 2, 1, 0, 5, 7, 6, 4),  # PHY input of each data line
             (1, 4, 5, 2, 7, 6, 0, 3), (6, 7, 3, 0, 4, 5, 1, 2))


class SdCard:
    """SD host controller 0 with an 8 GB SDHC card whose first sectors come from a file."""
    BASE = 0x04020000
    SECTORS = 8 << 21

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

    def write(self, reg, v):
        if reg == 0x38:
            self.rint &= ~v
            return
        self.reg[reg] = v
        if reg == 0x18 and v & bit(31):
            self.reg[reg] = v & ~bit(31)
            if not v & bit(21):  # not only a clock update
                self.command(v & 63, self.reg[0x1C], v)

    def command(self, n, arg, flags):
        app, self.app = self.app, False
        name = f"ACMD{n}" if app else f"CMD{n}"
        size, r = self.reg[0x14], 0x900  # state "transfer", ready
        self.rint |= bit(2)
        self.data = b""
        if app and n == 41:
            r = 0xC0FF8000 if arg & bit(30) else 0x80FF8000
        elif app and n == 51:
            self.data = bytes.fromhex("0235800000000000")
        elif app and n == 13:
            self.data = bytes(64)  # SD status
        elif n == 55:
            self.app, r = True, 0x920
        elif n == 8 and not size_of(flags):
            r = arg & 0xFFF
        elif n == 2:
            self.resp = [0x12345678, 0x55555555, 0x41424344, 0x03534453]
        elif n == 3:
            r = 0xAAAA0500
        elif n == 9:  # CSD version 2
            c = self.SECTORS // 1024 - 1
            csd = (1 << 126 | 0x0E << 112 | 0x32 << 96 | 0x5B5 << 84 | 9 << 80 | c << 48 | 0x7F << 39 | 9 << 22)
            self.resp = [csd >> 32 * i & 0xFFFFFFFF for i in range(4)]
        elif n == 6 and not app:  # switch function: high speed is there
            s = bytearray(64)
            s[13], s[16] = 0x03, (arg & 15) if arg & 15 != 15 else 0
            self.data = bytes(s)
        elif n in (17, 18):
            self.data = self.read_sectors(arg, size // 512)
        elif n not in (0, 7, 12, 13, 16) and not (app and n in (6, 13)):
            self.rint |= bit(8)  # no response
            name += " (not supported)"
        if n not in (2, 9):
            self.resp[0] = r
        if size_of(flags):
            self.rint |= bit(3) | bit(14)
        self.note(f"card {name} arg {arg:08x}" + (f" {size} bytes" if size_of(flags) else ""))


def size_of(flags):
    return flags & bit(9)  # the command has a data phase


class Board:
    def __init__(self, uc, pc, lr, trace):
        self.uc, self.pc_reg, self.lr_reg = uc, pc, lr
        self.trace = open(trace, "w")
        self.pmic_log = open(trace + ".pmic", "w")
        self.uart = bytearray()
        self.until = os.environ.get("UNTIL", "~~").encode()
        self.fixed = {int(k, 16): int(v, 16) for k, v in
                      (x.split("=") for x in os.environ.get("FORCE", BOARD_ID).split(",") if x)}
        self.why, self.us, self.shadow = "", 0, 0
        self.last = self.last2 = None
        self.repeats = collections.OrderedDict()
        self.twi = {"st": 0xF8, "int": 0, "ph": "idle", "data": 0, "ptr": 0, "cntr": 0}
        self.pmic = collections.defaultdict(int, {0x0E: 0x03})
        self.pmic.update(registers("PMIC"))
        self.pmic_stuck = registers("PMIC_STUCK")
        self.pmic.update(self.pmic_stuck)
        self.pmic_misread = int(os.environ.get("PMIC_MISREAD", "0"))  # number of the read that is wrong
        dead = os.environ.get("PMIC_DEAD", "").split(":")
        self.pmic_dead = int(dead[0] or 1 << 30)  # no answer after so many writes,
        self.pmic_revive = int(dead[1]) if dead[1:] else 1 << 30  # until so many controller resets
        self.pmic_writes = self.pmic_resets = 0
        # a write that breaks off after some bits, without START or STOP until a controller reset
        self.pmic_cut = [int(x) for x in os.environ.get("PMIC_CUT", "").split(":") if x]
        self.pmic_hold = [int(x) for x in os.environ.get("PMIC_HOLD", "").split(":") if x]
        self.bits, self.lost, self.lcr, self.lines = None, False, 0x3A, (1, 1)
        self.pmic_side = [int(x, 16) for x in os.environ.get("PMIC_SIDE", "").split(":") if x]
        self.start = time.time()
        self.card = None
        # commands for the U-Boot prompt, separated by semicolons
        self.keys = [k for k in os.environ.get("TYPE", "").split(";") if k]
        self.typing = b""

    @property
    def pc(self):
        return self.uc.reg_read(self.pc_reg)

    def stop(self, why):
        self.why = why
        self.uc.emu_stop()

    def note(self, text):
        self.trace.write(f"# {text}\n")

    def attach(self, hooks):
        first, last = MMIO[0], MMIO[0] + MMIO[1] - 1
        self.uc.hook_add(hooks.UC_HOOK_MEM_READ, self.read, begin=first, end=last)
        self.uc.hook_add(hooks.UC_HOOK_MEM_WRITE, self.write, begin=first, end=last)
        self.uc.hook_add(hooks.UC_HOOK_MEM_UNMAPPED, self.unmapped)

    def unmapped(self, uc, access, addr, size, value, data):
        self.why = f"unmapped {addr:#x} pc={self.pc:#x} lr={uc.reg_read(self.lr_reg):#x}"
        return False

    def finish(self):
        self.trace.close()
        self.pmic_log.close()
        print(self.uart.decode(errors="replace").replace("\r", ""))
        print(f"--- stopped: {self.why} pc={self.pc:#x} lr={self.uc.reg_read(self.lr_reg):#x} "
              f"{time.time() - self.start:.1f}s")

    def holding(self):
        """The PMIC keeps SDA low until it has seen enough clock pulses."""
        return len(self.pmic_hold) == 2 and self.pmic_writes >= self.pmic_hold[0] and self.pmic_hold[1] > 0

    def bus_lines(self, v):
        """The bus driven by hand with the line control register."""
        scl = v >> 3 & 1 if v & 4 else 1
        if self.lines[0] and not scl and self.holding():
            self.pmic_hold[1] -= 1
        sda = (v >> 1 & 1 if v & 1 else 1) & (not self.holding())
        if scl and not self.lines[0] and self.bits is not None:
            self.bits.append(sda)
            if len(self.bits) == 8:
                x = int("".join(map(str, self.bits)), 2)
                self.pmic[self.cut_reg] = x
                self.pmic_log.write(f"W {self.cut_reg:02x} {x:02x} COMPLETED BY PULSES\n")
                self.bits = None
        elif scl and self.lines[0] and sda != self.lines[1]:
            self.bits = None  # START or STOP
        self.lines, self.lcr = (scl, sda), v & 15 | sda << 4 | scl << 5

    def twi_write(self, reg, v):
        t = self.twi
        if reg == 0x20:
            self.bus_lines(v)
            return
        if reg == 0x18:
            self.lost = False
        if self.lost or self.holding():
            if reg == 0xC:
                t.update(cntr=v, int=0, st=0x38, ph="idle")
            return
        if reg == 0xC and v & 0x30:
            self.bits = None
        if reg == 0xC and v & 0x38 == 8 and t["ph"] == "wr" and self.pmic_cut[:1] == [self.pmic_writes + 1]:
            self.bits = [t["data"] >> 7 - i & 1 for i in range(self.pmic_cut[1])]
            self.cut_reg, self.lost, self.pmic_cut = t["ptr"], True, []
            self.pmic_log.write(f"# write of {t['data']:02x} to {t['ptr']:02x} cut after {len(self.bits)} bits\n")
            t.update(cntr=v, int=1, st=0x38, ph="idle")
            return
        if reg == 8:
            t["data"] = v & 255
        if reg == 0x18:
            self.pmic_resets += 1
        if reg != 0xC:
            return
        t["cntr"] = v
        if v & 0x10:
            t.update(st=0xF8, ph="idle", int=0)
        elif v & 0x20:
            t.update(st=0x08 if t["ph"] == "idle" else 0x10, ph="addr", int=1)
        elif v & 8:
            if t["ph"] == "addr":
                reading, ok = t["data"] & 1, t["data"] >> 1 == 0x36
                if self.pmic_writes >= self.pmic_dead and self.pmic_resets <= self.pmic_revive:
                    ok = False
                t.update(int=1, ph="rd" if reading else "ptr",
                         st=(0x40 if reading else 0x18) if ok else (0x48 if reading else 0x20))
            elif t["ph"] == "ptr":
                t.update(ptr=t["data"], ph="wr", st=0x28, int=1)
            elif t["ph"] == "wr":
                self.pmic[t["ptr"]] = self.pmic_stuck.get(t["ptr"], t["data"])
                if self.pmic_side and t["ptr"] == self.pmic_side[0]:
                    self.pmic[self.pmic_side[1]] = self.pmic_side[2]
                self.pmic_log.write(f"W {t['ptr']:02x} {t['data']:02x}\n")
                self.pmic_writes += 1
                if t["ptr"] == 0x55 and t["data"] & 0x80:
                    self.stop("switched off by the PMIC")
                t.update(ptr=t["ptr"] + 1, st=0x28, int=1)
            elif t["ph"] == "rd":
                t["data"] = self.pmic[t["ptr"]]
                self.pmic_misread -= 1
                if self.pmic_misread == 0:
                    t["data"] ^= 0x55
                self.pmic_log.write(f"R {t['ptr']:02x} {t['data']:02x}\n")
                t.update(ptr=t["ptr"] + 1, st=0x50 if v & 4 else 0x58, int=1)

    def status(self, a, cur):
        """Status bits of the hardware, given the value last written."""
        if a in PLLS:
            return (cur & ~bit(26)) | bit(28)  # update done, locked
        if a in (0x02002580, 0x02002584, 0x02002588, 0x02002C00):
            return cur & ~bit(27)  # update done
        if a >> 16 in (0x0A11, 0x0A51):  # DDRCTL, channel 0 and 1
            reg = a & 0xFFFF
            if reg == 0x80:
                return cur & ~bit(31)  # MRCTRL0.mr_wr
            if reg == 0x90:
                return 0  # MRSTAT
            if reg in (0x14, 0x514):
                return 1  # STAT: normal; DFISTAT: init complete
            if reg == 0xC84:  # SWSTAT follows SWCTL
                return int.from_bytes(self.uc.mem_read(a - 4, 4), "little") & 1
            if reg == 0xB88:
                return 0x36000000  # queues and pipelines empty
        if a >> 16 == 0x0A9B and a & 0xFFFF in TRAINING_RESULTS:
            return TRAINING_RESULTS[a & 0xFFFF]
        if 0x0A900000 <= a < 0x0A980000:
            return self.ddr_phy((a - 0x0A900000) // 2)
        return None

    def ddr_phy(self, reg):
        """What our SPL reads from the PHY when it starts the RAM on its own"""
        def last_written(r):
            return int.from_bytes(self.uc.mem_read(0x0A900000 + r * 2, 2), "little")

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

    def quiet(self, a):
        """Registers whose accesses are not worth a trace line."""
        if a in self.fixed:
            return self.fixed[a]
        if self.card and a >> 12 == SdCard.BASE >> 12:
            return self.card.read(a & 0xFFF)
        if 0x07083000 <= a < 0x07083100:
            t = self.twi
            return {0x10: t["st"], 0xC: (t["cntr"] & ~0x38) | (8 if t["int"] else 0),
                    8: t["data"], 0x18: 0, 0x20: self.lcr}.get(a & 0xFF)
        if a == 0x02500014:  # UART LSR: transmitter empty, data ready
            return 0x60 | (1 if self.typing else 0)
        if a == 0x02500000 and self.typing:
            c, self.typing = self.typing[0], self.typing[1:]
            return c
        if a == 0x0250007C:
            return 0x06
        if a == 0x08010008:
            self.us += 1
            return (self.us * 24) & 0xFFFFFFFF
        if a == 0x0801000C:
            return (self.us * 24) >> 32
        if a == 0x0AAA0064:
            return 7  # training passed
        if a == 0x0AAA0068:
            return 0
        if a == 0x0AAA0008:
            self.shadow ^= 1
            return self.shadow
        if a == 0x03000024:
            return 0x19030001  # chip ID and revision, as on the board
        if a == 0x07090160:
            return 0x983FB0F7  # 26 MHz crystal, read on the board
        if a == 0x03006200:
            return 0x19030000
        return None

    def read(self, uc, access, a, s, value, data):
        pc = self.pc
        x = self.quiet(a)
        if x is None:
            cur = int.from_bytes(uc.mem_read(a, s), "little")
            x = self.status(a, cur)
            if x is not None:
                self.trace.write(f"R{s} {a:08x} {x:0{2 * s}x} pc={pc:x}\n")
            else:
                x = self.guess(pc, a, s, cur)
        uc.mem_write(a, int(x & ((1 << 8 * s) - 1)).to_bytes(s, "little"))

    def guess(self, pc, a, s, cur):
        """A plain register; offer other values when the code keeps polling."""
        k = (pc, a)
        r = self.repeats[k] = self.repeats.get(k, 0) + 1 if k in (self.last, self.last2) else 1
        m = (1 << 8 * s) - 1
        if r > 3:
            cur = (cur, m, 0, m >> 1 & 0x55555555, cur | 0x10000000, cur & 0x7FFFFFFF, 7, cur)[r // 3 % 8]
        if self.last != k:
            self.last2 = self.last
        self.last = k
        if r == 2000:
            self.stop(f"stuck poll pc={pc:#x} addr={a:#x}")
        self.trace.write(f'R{s} {a:08x} {cur:0{2 * s}x} pc={pc:x}{" poll" if r > 1 else ""}'
                         f'{" GUESS" if r > 3 else ""}\n')
        return cur

    def write(self, uc, access, a, s, v, data):
        v &= (1 << 8 * s) - 1
        if a == 0x02500000:
            self.uart.append(v & 255)
            if self.keys and self.uart.endswith(b"=> "):
                self.typing = self.keys.pop(0).encode() + b"\r"
            elif self.uart.endswith(self.until):
                self.stop("until")
            if v & 255 == 10:
                self.note(self.uart.split(b"\n")[-2].decode(errors="replace").strip())
                if self.uart.count(b"HELLO! BOOT0") > 1:
                    self.stop("rebooted")
            return
        if 0x02500000 < a < 0x02501000:
            return
        self.last = None
        if 0x07083000 <= a < 0x07083100:
            self.twi_write(a & 0xFF, v)
            return
        if self.card and a >> 12 == SdCard.BASE >> 12:
            self.card.write(a & 0xFFF, v)
            return
        self.trace.write(f"W{s} {a:08x} {v:0{2 * s}x} pc={self.pc:x}\n")
