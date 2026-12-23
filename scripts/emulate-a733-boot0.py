#!/usr/bin/env python3
"""Run the vendor boot0 of the A733 in an emulator and record its register accesses.

usage: emulate-a733-boot0.py BOOT0-IMAGE [seconds]

Needs the Python package unicorn. BOOT0-IMAGE is the 32-bit boot0 taken from
sector 16 of the board's card; it is not part of this repository. The hardware
answers are models: UART, timer, S_TWI0 with an AXP8191, board ID voltage, and
a training processor that always reports success.

Environment: OUT = trace file (default trace.txt, PMIC accesses in OUT.pmic),
FORCE = addr=value,... in hex for fixed read values (default: the board ID
voltage of the 8 GB Orange Pi 4 Pro), UNTIL = stop at this UART text,
CARD = image of the start of the SD card; the card driver of this boot0 is then
replaced by reads from the image, and boot0 runs up to the jump to BL31.
"""
import os,sys,struct,time,collections
BIT=lambda n:1<<n
word=lambda a:int.from_bytes(uc.mem_read(a,4),'little')
from unicorn import *
from unicorn.arm_const import *
img=open(sys.argv[1],'rb').read(); limit=float(sys.argv[2]) if len(sys.argv)>2 else 50
BASE=0x47000
uc=Uc(UC_ARCH_ARM,UC_MODE_ARM); uc.ctl_set_cpu_model(UC_CPU_ARM_MAX) if hasattr(uc,'ctl_set_cpu_model') else None
uc.mem_map(0,0x200000); uc.mem_write(BASE,img)
uc.mem_map(0x40000000,0xc0000000)            # DRAM
MM=(0x01000000,0x3f000000); uc.mem_map(*MM)
tr=open(os.environ.get('OUT','trace.txt'),'w'); uart=bytearray(); t0=time.time(); st=collections.OrderedDict()
state={'n':0,'us':0,'last':None,'rep':0,'why':''}
import os
ADC={int(k,16):int(v,16) for k,v in (x.split('=') for x in os.environ.get('FORCE','2521038=ffffffff,2521080=580,2521084=580,2521088=580,252108c=580').split(',') if x)}
T={'st':0xf8,'int':0,'ph':'idle','data':0,'ptr':0,'dev':0,'cntr':0}
PMIC=collections.defaultdict(int,{0x0e:0x03}); plog=open(os.environ.get('OUT','trace.txt')+'.pmic','w')
def twi_w(o,v):
    if o==8: T['data']=v&255; return
    if o!=0xc: return
    T['cntr']=v
    if v&0x10: T.update(st=0xf8,ph='idle',int=0); return
    if v&0x20: T.update(st=0x08 if T['ph']=='idle' else 0x10,ph='addr',int=1); return
    if not v&8: return
    ph=T['ph']
    if ph=='addr':
        d=T['data']; T['dev']=d>>1; ok=(d>>1)==0x36
        T.update(int=1,ph=('rd' if d&1 else 'ptr'),st=((0x40 if d&1 else 0x18) if ok else (0x48 if d&1 else 0x20)))
    elif ph=='ptr': T.update(ptr=T['data'],ph='wr',st=0x28,int=1)
    elif ph=='wr': PMIC[T['ptr']]=T['data']; plog.write(f"W {T['ptr']:02x} {T['data']:02x}\n"); T.update(ptr=T['ptr']+1,st=0x28,int=1)
    elif ph=='rd': T['data']=PMIC[T['ptr']]; plog.write(f"R {T['ptr']:02x} {T['data']:02x}\n"); T.update(ptr=T['ptr']+1,st=0x50 if v&4 else 0x58,int=1)
PLL=set(range(0x02002020,0x02002300,0x20))|{0x08871000,0x08872000,0x08873000}
def model(a,cur):
    """Status bits of the hardware, given the value last written."""
    if a in PLL: return (cur&~BIT(26))|BIT(28)               # update done, locked
    if a in (0x02002580,0x02002584,0x02002588,0x02002c00): return cur&~BIT(27)   # update done
    if a>>16 in (0x0a11,0x0a51):                             # DDRCTL, channel 0 and 1
        o=a&0xffff
        if o==0x80: return cur&~BIT(31)                      # MRCTRL0.mr_wr
        if o==0x90: return 0                                 # MRSTAT
        if o==0x14: return 1                                 # STAT: normal, no self refresh
        if o==0x514: return 1                                # DFISTAT: init complete
        if o==0xc84: return word(a-4)&1                      # SWSTAT follows SWCTL
        if o==0xb88: return 0x36000000                       # queues and pipelines empty
    return None
def special(a,pc):
    if 0x07083000<=a<0x07083100:
        o=a&0xff
        if o==0x10: return T['st']
        if o==0xc: return (T['cntr']&~0x38)|(8 if T['int'] else 0)
        if o==8: return T['data']
        if o==0x18: return 0
        if o==0x20: return 0x3a
    if a in (0x02500014,): return 0x60                       # UART LSR: empty
    if a==0x0250007c: return 0x06
    if a in (0x08010008,0x08010000+8): state['us']+=1; return (state['us']*24)&0xffffffff
    if a==0x0801000c: return (state['us']*24)>>32
    if a==0x0aaa0064: return 7
    if a==0x0aaa0068: return 0
    if a==0x0aaa0008: state['p8']=state.get('p8',0)^1; return state['p8']
    if a==0x03006200: return 0x19030000
    if a in ADC: return ADC[a]
    return None
def rd(u,ac,a,s,v,d):
    pc=u.reg_read(UC_ARM_REG_PC); x=special(a,pc); k=(pc,a)
    if x is None:
        x=model(a,int.from_bytes(u.mem_read(a,s),'little'))
        if x is not None: tr.write(f'R{s} {a:08x} {x:0{2*s}x} pc={pc:x}\n')
    if x is None:
        r=st[k]=st.get(k,0)+1 if state['last']==k or state['last2']==k else 1
        cur=int.from_bytes(u.mem_read(a,s),'little'); m=(1<<8*s)-1
        # the same poll again and again: offer other values
        if r>3: cur={0:cur,1:m,2:0,3:m>>1&0x55555555,4:cur|0x10000000,5:cur&0x7fffffff,6:7,7:cur}[r//3%8]
        state['last2']=state['last'] if state['last']!=k else state['last2']; state['last']=k
        if r==2000: state['why']=f'stuck poll pc={pc:#x} addr={a:#x}'; u.emu_stop()
        x=cur
        tr.write(f'R{s} {a:08x} {x:0{2*s}x} pc={pc:x}{" poll" if r>1 else ""}{" GUESS" if r>3 else ""}\n')
        if r>3: saved.append((a,s,bytes(u.mem_read(a,s))))
    u.mem_write(a,int(x&((1<<8*s)-1)).to_bytes(s,'little'))
saved=[]; state['last2']=None
def wr(u,ac,a,s,v,d):
    pc=u.reg_read(UC_ARM_REG_PC); v&=(1<<8*s)-1
    if a==0x02500000:
        uart.append(v&255)
        if v&255==10:
            tr.write('# '+uart.split(b'\n')[-2].decode(errors='replace').strip()+'\n')
            if os.environ.get('UNTIL','~~').encode() in uart: state['why']='until'; u.emu_stop()
            if uart.count(b'HELLO! BOOT0')>1: state['why']='rebooted'; u.emu_stop()
        return
    if 0x02500000<a<0x02501000: return
    if 0x07083000<=a<0x07083100: twi_w(a&0xff,v); state['last']=None; return
    tr.write(f'W{s} {a:08x} {v:0{2*s}x} pc={pc:x}\n'); state['last']=None
uc.hook_add(UC_HOOK_MEM_READ,rd,begin=MM[0],end=MM[0]+MM[1]-1)
uc.hook_add(UC_HOOK_MEM_WRITE,wr,begin=MM[0],end=MM[0]+MM[1]-1)
card=open(os.environ['CARD'],'rb') if 'CARD' in os.environ else None
def ret(u,v): u.reg_write(UC_ARM_REG_R0,v); u.reg_write(UC_ARM_REG_PC,u.reg_read(UC_ARM_REG_LR))
def code(u,a,s,d):
    if a==0x5d398: ret(u,0)                                  # card init: done
    elif a==0x5b918:                                         # read(card, start, count, buffer)
        n,c,b=(u.reg_read(r) for r in (UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3))
        card.seek(n*512); u.mem_write(b,card.read(c*512)); tr.write(f'# card read sector {n} count {c} to {b:08x}\n'); ret(u,c)
    elif a==0x48ef0:
        state['why']='jump to BL31 at '+hex(u.mem_read(0x08001004,4)[3]<<24|u.mem_read(0x08001004,4)[2]<<16); u.emu_stop()
if card:
    for a in (0x5d398,0x5b918,0x48ef0): uc.hook_add(UC_HOOK_CODE,code,begin=a,end=a)
def bad(u,ac,a,s,v,d): state['why']=f'unmapped {a:#x} pc={u.reg_read(UC_ARM_REG_PC):#x} lr={u.reg_read(UC_ARM_REG_LR):#x}'; return False
uc.hook_add(UC_HOOK_MEM_UNMAPPED,bad)
try: uc.emu_start(0x47b00,0xffffffff,timeout=int(limit*1e6))
except UcError as e: state['why']+=f' {e}'
tr.close(); print(uart.decode(errors='replace').replace('\r','')); print('--- stopped:',state['why'],'pc=%#x lr=%#x'%(uc.reg_read(UC_ARM_REG_PC),uc.reg_read(UC_ARM_REG_LR)),'%.1fs'%(time.time()-t0))
