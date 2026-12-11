# eFuse experiment runner for the Tiny Tapeout demo board (RP2350, MicroPython, tt-micropython-firmware).
# Copy to the board and run it from the REPL:  import efuse_experiment; efuse_experiment.run('chip-label')
# It programs this chip's fuses: they are one-time programmable, so run it once per chip.
#
# Every action writes one CSV row to efuse_<chip>.csv on the board and prints it. Columns, fixed:
#   chip       label you give (write it on the board/carrier), so results from many chips can be pooled
#   board      RP2350 unique id of the demo board
#   design     design id register (e2 for this design)
#   action     blank, program or final
#   block      x1, x1p5, x2, x3 or x5 (select NMOS size in multiples of the stock 30.5 um)
#   nmos_um    select NMOS width in um
#   pmos_um    programming PMOS width in um
#   bit        bit number 0-8 (uio[3:0])
#   word       word address 0-15
#   clk_hz     project clock
#   pulse_ns   programming pulse width in ns (0 for reads)
#   pulses     pulses applied in this action (repeat count + 1, checked with the pulse counter)
#   attempt    1, 2, ... for repeated tries on the same bit at the same width
#   before     bit read just before the action (0 intact, 1 blown)
#   after      bit read just after the action
#   margin     margin read value; this design has none, always NA
#   ms         milliseconds since the run started
# Reads use the order that works at every corner in SPICE: preset, sense on while preset is still on,
# preset off, then the word select.

import os
import time
import machine
from ttboard.demoboard import DemoBoard
from ttboard.mode import RPMode

CLK_HZ = 10_000_000
KEY = 0b101
ARM = 0xA5
CFG = 0x10
BLOCKS = [('x1', 30.5, 153.0), ('x1p5', 45.75, 306.0), ('x1p5', 45.75, 306.0), ('x2', 61.0, 306.0),
          ('x2', 61.0, 306.0), ('x3', 91.5, 306.0), ('x3', 91.5, 306.0), ('x5', 152.5, 459.0), ('x5', 152.5, 459.0)]
# words 0-6 and 7-13 of every bit column get these widths, shortest first; words 14-15 are spare
WIDTHS_NS = [100, 300, 1_000, 10_000, 100_000, 1_000_000, 10_000_000]
ATTEMPTS = 3
HEADER = 'chip,board,design,action,block,nmos_um,pmos_um,bit,word,clk_hz,pulse_ns,pulses,attempt,before,after,margin,ms'


class Tile:
    def __init__(self):
        # the tile is power-gated: selecting it powers it up with random registers and ena = 1,
        # and fuse drive is gated only by ena & rst_n, so it must be selected with rst_n held low.
        # Deselect first (a mode change releases rst_n), hold reset, and keep enable() from
        # applying config.ini (its first-load reset toggle ends with reset released)
        tt = self.tt = DemoBoard.get()
        tt.shuttle.disable()
        tt.mode = RPMode.ASIC_RP_CONTROL
        tt.ui_in.value = 0
        tt.reset_project(True)
        keep = tt.apply_configs
        tt.apply_configs = False
        try:
            tt.shuttle.tt_um_pcider_efuse_variants.enable()
        finally:
            tt.apply_configs = keep
        tt.uio_oe_pico.value = 0xff
        tt.uio_in.value = 0
        tt.clock_project_PWM(CLK_HZ)
        time.sleep_ms(1)
        tt.reset_project(False)
        time.sleep_ms(1)

    def ui(self, v):
        self.tt.ui_in.value = v

    def uio(self, v):
        self.tt.uio_in.value = v

    def uo(self):
        return int(self.tt.uo_out.value)


def wait():
    time.sleep_us(20)


def write_reg(t, addr, val):
    t.ui(val)
    t.uio(addr | CFG)
    wait()
    got = t.uo()
    t.uio(0)
    t.ui(0)
    wait()
    if got != val:
        raise RuntimeError('register %d reads back %02x, wrote %02x' % (addr, got, val))


def read_reg(t, addr):
    t.ui(0)
    t.uio(addr | CFG)
    wait()
    v = t.uo()
    t.uio(0)
    wait()
    return v


def read_bit(t, word, bit):
    t.uio(bit)
    t.ui(0x20)
    wait()
    t.ui(0x60)
    wait()
    t.ui(0x40)
    wait()
    t.ui(0x50 | word)
    wait()
    v = (t.uo() >> 1) & 1
    t.ui(0x10 | word)
    wait()
    t.ui(0)
    t.uio(0)
    wait()
    return v


def cycles_for(ns):
    c = ns * CLK_HZ // 1_000_000_000
    for e in range(6):
        if c % 10 ** e == 0 and c // 10 ** e <= 255:
            return c // 10 ** e, e
    raise ValueError('no exact M x 10^E for %d ns at %d Hz' % (ns, CLK_HZ))


def program_bit(t, word, bit, ns, reps=0):
    m, e = cycles_for(ns)
    write_reg(t, 0, m)
    write_reg(t, 1, reps << 4 | e)
    write_reg(t, 2, 0)
    write_reg(t, 3, ARM)
    n0 = read_reg(t, 11)
    t.uio(bit | KEY << 5)
    t.ui(0x10 | word)
    wait()
    if not (t.uo() >> 6) & 1:
        raise RuntimeError('not armed')
    t.ui(0x90 | word)
    t0 = time.ticks_ms()
    while not (t.uo() >> 3) & 1:
        if time.ticks_diff(time.ticks_ms(), t0) > 5000:
            break
    t.ui(0x10 | word)
    wait()
    t.ui(0)
    t.uio(0)
    write_reg(t, 3, 0)
    return (read_reg(t, 11) - n0) & 0xff


def run(chip, words=range(14), attempts=ATTEMPTS, widths=WIDTHS_NS):
    t = Tile()
    board = ''.join('%02x' % b for b in machine.unique_id())
    design = read_reg(t, 12)
    if design != 0xE2:
        raise RuntimeError('design id %02x, want e2: is the right project enabled?' % design)
    start = time.ticks_ms()
    name = 'efuse_%s.csv' % chip
    try:
        new = os.stat(name)[6] == 0
    except OSError:
        new = True
    f = open(name, 'a')

    def log(action, bit, word, ns, pulses, attempt, before, after):
        name, nmos, pmos = BLOCKS[bit]
        row = '%s,%s,%02x,%s,%s,%g,%g,%d,%d,%d,%d,%d,%d,%d,%d,NA,%d' % (
            chip, board, design, action, name, nmos, pmos, bit, word, CLK_HZ, ns, pulses, attempt,
            before, after, time.ticks_diff(time.ticks_ms(), start))
        print(row)
        f.write(row + '\n')
        f.flush()

    if new:
        f.write(HEADER + '\n')
    print(HEADER)
    for word in range(16):
        for bit in range(9):
            v = read_bit(t, word, bit)
            log('blank', bit, word, 0, 0, 0, v, v)
    for word in words:
        ns = widths[word % len(widths)]
        for bit in range(9):
            for attempt in range(1, attempts + 1):
                before = read_bit(t, word, bit)
                if before:
                    break
                n = program_bit(t, word, bit, ns)
                log('program', bit, word, ns, n, attempt, before, read_bit(t, word, bit))
    for word in range(16):
        for bit in range(9):
            v = read_bit(t, word, bit)
            log('final', bit, word, 0, 0, 0, v, v)
    f.close()
