# SPDX-FileCopyrightText: © 2026 cider
# SPDX-License-Identifier: Apache-2.0
#
# eFuse experiment test for the Tiny Tapeout demo board (RP2040 or RP2350 with
# tt-micropython-firmware). Copy it to the board and use it from the REPL:
#
#   mpremote rtc --set + cp test/demoboard/efuse_test.py : + repl
#   >>> import efuse_test as ef
#   >>> ef.start('chip01')      # select the project, 1 MHz clock, reset
#   >>> ef.read_all()           # read both blocks, 80 bits
#   >>> ef.program('A', 4)      # blow bit 4 of block A (3x) with a 64 us pulse, asks first
#   >>> ef.program('A', 4)      # still 0? try again, each attempt is logged
#   >>> ef.program('B', 4, 9)   # bit 4 of block B (2x) with pulse code 9 (256 us)
#
# Block A (3x select NMOS) has 48 bits, bit n is word n // 3, bit n % 3.
# Block B (2x select NMOS) has 32 bits, bit n is word n // 2, bit n % 2.
# Every read_all block and every program attempt appends one row to
# efuse_log.csv on the board and prints it.

import time
from ttboard.demoboard import DemoBoard
from ttboard.mode import RPMode

PROJECT = 'tt_um_pcider_efuse_experiment'
LOG = 'efuse_log.csv'
HEADER = 'timestamp,chip_id,action,block,select,bit,attempt,width_code,read_before,read_after'
ARM_KEY = 0b1010
NO_BIT = 3
BLOCKS = {'A': (0, 3, '3x'), 'B': (1, 2, '2x')}

tt = None
chip_id = ''
clock_hz = 1000000


def ui(addr=0, sel=0, preset=0, sense=0, prog=0):
    return addr | sel << 4 | preset << 5 | sense << 6 | prog << 7


def uio(col=NO_BIT, cfg=0, blk=0, key=0):
    return col | cfg << 2 | blk << 3 | key << 4


def put(ui_val, uio_val=None):
    if uio_val is not None:
        tt.uio_in.value = uio_val
    tt.ui_in.value = ui_val
    time.sleep_us(20)


def uo():
    return int(tt.uo_out.value)


def idle():
    tt.uio_in.value = uio()
    tt.ui_in.value = 0
    time.sleep_us(20)


def start(chip, hz=1000000):
    global tt, chip_id, clock_hz
    tt = DemoBoard.get()
    tt.mode = RPMode.ASIC_RP_CONTROL
    getattr(tt.shuttle, PROJECT).enable()
    tt.uio_oe_pico.value = 0xff
    tt.ui_in.value = 0
    tt.uio_in.value = uio()
    tt.clock_project_PWM(hz)
    tt.reset_project(True)
    time.sleep_ms(1)
    tt.reset_project(False)
    time.sleep_ms(1)
    chip_id = chip
    clock_hz = hz
    print('chip %s, %s selected, %d Hz clock, reset done' % (chip, PROJECT, hz))


def need_start():
    if tt is None:
        raise RuntimeError('call start(chip_id) first')


def block(name):
    if name not in BLOCKS:
        raise ValueError("block must be 'A' (3x, 48 bits) or 'B' (2x, 32 bits)")
    return BLOCKS[name]


def stamp():
    return '%04d-%02d-%02dT%02d:%02d:%02d' % time.localtime()[:6]


def log(action, name, bit='', attempt='', code='', before='', after=''):
    try:
        open(LOG).close()
    except OSError:
        with open(LOG, 'w') as f:
            f.write(HEADER + '\n')
    row = ','.join(str(x) for x in (stamp(), chip_id, action, name, block(name)[2], bit, attempt, code, before, after))
    with open(LOG, 'a') as f:
        f.write(row + '\n')
    print(row)


def attempts(name, bit):
    n = 0
    try:
        with open(LOG) as f:
            for line in f:
                c = line.strip().split(',')
                if len(c) > 5 and c[1] == chip_id and c[2] == 'program' and c[3] == name and c[5] == str(bit):
                    n += 1
    except OSError:
        pass
    return n


def read_word(blk, word):
    # precharge, raise sense while still precharging, end the precharge, then select the word
    idle()
    put(ui(preset=1), uio(blk=blk))
    put(ui(preset=1, sense=1))
    put(ui(sense=1))
    put(ui(addr=word, sel=1, sense=1))
    v = (uo() >> 3) & 7
    put(ui(addr=word, sel=1))
    put(0)
    idle()
    return v


def read_bit(name, bit):
    blk, cols, _ = block(name)
    return read_word(blk, bit // cols) >> (bit % cols) & 1


def read_all():
    need_start()
    out = {}
    for name in ('A', 'B'):
        blk, cols, size = block(name)
        words = [read_word(blk, w) for w in range(16)]
        bits = ''.join(str(words[n // cols] >> (n % cols) & 1) for n in range(16 * cols))
        print('block %s (%s select, %d bits)' % (name, size, 16 * cols))
        for w in range(16):
            print('  word %2d  bits %d..0: %s   (bit numbers %d..%d)' % (
                w, cols - 1, ''.join(str(words[w] >> c & 1) for c in reversed(range(cols))), cols * w + cols - 1, cols * w))
        print('  %d of %d bits read 1' % (bits.count('1'), 16 * cols))
        log('read_all', name, 'all', after=bits)
        out[name] = bits
    return out


def set_width(code):
    # pulse length 2^(code-1) clock cycles: 7 is 64 us at 1 MHz, 15 is 16 ms
    if not 1 <= code <= 15:
        raise ValueError('pulse code must be 1 to 15')
    idle()
    put(ui(addr=code), uio(cfg=1))
    got = uo() & 15
    idle()
    if got != code:
        raise RuntimeError('pulse code reads back %d, wrote %d' % (got, code))


def program(name, bit, code=7):
    need_start()
    blk, cols, size = block(name)
    if not 0 <= bit < 16 * cols:
        raise ValueError('bit must be 0 to %d in block %s' % (16 * cols - 1, name))
    word, col = bit // cols, bit % cols
    set_width(code)
    before = read_bit(name, bit)
    if before:
        print('block %s bit %d already reads 1, not programming it' % (name, bit))
        return 1
    attempt = attempts(name, bit) + 1
    us = (1 << (code - 1)) * 1000000 // clock_hz
    q = 'Blow block %s (%s) bit %d (word %d, bit %d) on chip %s, attempt %d, pulse %d us? Type the bit number to confirm: ' % (
        name, size, bit, word, col, chip_id, attempt, us)
    if input(q).strip() != str(bit):
        print('cancelled, nothing programmed')
        return 0
    running = 0
    try:
        put(ui(addr=word), uio(col, blk=blk, key=ARM_KEY))
        if not uo() >> 6 & 1:
            raise RuntimeError('not armed (uo[6] low), check the uio wiring')
        put(ui(addr=word, sel=1))
        put(ui(addr=word, sel=1, prog=1))
        time.sleep_us(us + 1000)
        running = uo() >> 7 & 1
    finally:
        # safety habit: drop the key (ends any pulse), reset (all programming
        # transistors off), then release everything
        tt.uio_in.value = uio()
        time.sleep_us(20)
        tt.reset_project(True)
        time.sleep_us(20)
        tt.ui_in.value = 0
        time.sleep_us(20)
        tt.reset_project(False)
        time.sleep_us(20)
    if running:
        raise RuntimeError('pulse still running (uo[7] high) after %d us; key dropped and tile reset' % (us + 1000))
    after = read_bit(name, bit)
    log('program', name, bit, attempt, code, before, after)
    if after:
        print('block %s bit %d reads 1: blown' % (name, bit))
    else:
        print('block %s bit %d still reads 0. A partly blown fuse reads 0; run program(%r, %d) again to retry' % (
            name, bit, name, bit))
    return after
