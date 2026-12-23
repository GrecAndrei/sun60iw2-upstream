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
# The board ID voltage of the 8 GB Orange Pi 4 Pro
BOARD_ID = "2521038=ffffffff,2521080=580,2521084=580,2521088=580,252108c=580"
PLLS = set(range(0x02002020, 0x02002300, 0x20)) | {0x08871000, 0x08872000, 0x08873000}
# Results of the training that the emulated PHY reports: offset in its data
# memory = 16-bit value, in hex, for example RESULTS=26=0102,28=0304
TRAINING_RESULTS = {int(k, 16): int(v, 16) for k, v in
                    (x.split("=") for x in os.environ.get("RESULTS", "").split(",") if x)}


def bit(n):
    return 1 << n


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
        self.start = time.time()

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

    def twi_write(self, reg, v):
        t = self.twi
        if reg == 8:
            t["data"] = v & 255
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
                t.update(int=1, ph="rd" if reading else "ptr",
                         st=(0x40 if reading else 0x18) if ok else (0x48 if reading else 0x20))
            elif t["ph"] == "ptr":
                t.update(ptr=t["data"], ph="wr", st=0x28, int=1)
            elif t["ph"] == "wr":
                self.pmic[t["ptr"]] = t["data"]
                self.pmic_log.write(f"W {t['ptr']:02x} {t['data']:02x}\n")
                t.update(ptr=t["ptr"] + 1, st=0x28, int=1)
            elif t["ph"] == "rd":
                t["data"] = self.pmic[t["ptr"]]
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
        return None

    def quiet(self, a):
        """Registers whose accesses are not worth a trace line."""
        if a in self.fixed:
            return self.fixed[a]
        if 0x07083000 <= a < 0x07083100:
            t = self.twi
            return {0x10: t["st"], 0xC: (t["cntr"] & ~0x38) | (8 if t["int"] else 0),
                    8: t["data"], 0x18: 0, 0x20: 0x3A}.get(a & 0xFF)
        if a == 0x02500014:
            return 0x60  # UART LSR: empty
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
            if v & 255 == 10:
                self.note(self.uart.split(b"\n")[-2].decode(errors="replace").strip())
                if self.until in self.uart:
                    self.stop("until")
                if self.uart.count(b"HELLO! BOOT0") > 1:
                    self.stop("rebooted")
            return
        if 0x02500000 < a < 0x02501000:
            return
        self.last = None
        if 0x07083000 <= a < 0x07083100:
            self.twi_write(a & 0xFF, v)
            return
        self.trace.write(f"W{s} {a:08x} {v:0{2 * s}x} pc={self.pc:x}\n")
