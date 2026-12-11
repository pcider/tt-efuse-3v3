# SPDX-FileCopyrightText: © 2026 cider
# SPDX-License-Identifier: Apache-2.0
#
# eFuse experiment test for the Tiny Tapeout demo board (RP2040 or RP2350 with
# tt-micropython-firmware). Copy it to the board and use it from the REPL:
#
#   mpremote rtc --set + cp test/demoboard/efuse_test.py : + repl
#   >>> import efuse_test as ef
#   >>> ef.start('chip01')    # select the project, 1 MHz clock, reset
#   >>> ef.read_all()         # read all 48 bits
#   >>> ef.program(4)         # blow bit 4 (word 1, bit 1) with a 64 us pulse, asks first
#   >>> ef.program(4)         # still 0? try again, each attempt is logged
#   >>> ef.program(4, 9)      # or with pulse code 9 (256 us)
#
# Bit n is word n // 3, bit n % 3. Every read_all and every program attempt
# appends one row to efuse_log.csv on the board and prints it.

import time
from ttboard.demoboard import DemoBoard
from ttboard.mode import RPMode

PROJECT = 'tt_um_efuse_experiment'
LOG = 'efuse_log.csv'
HEADER = 'timestamp,chip_id,action,bit,attempt,width_code,read_before,read_after'
ARM_KEY = 0b10101
NO_BIT = 3

tt = None
chip_id = ''
clock_hz = 1000000


def ui(addr=0, sel=0, preset=0, sense=0, prog=0):
    return addr | sel << 4 | preset << 5 | sense << 6 | prog << 7


def uio(col=NO_BIT, cfg=0, key=0):
    return col | cfg << 2 | key << 3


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


def stamp():
    return '%04d-%02d-%02dT%02d:%02d:%02d' % time.localtime()[:6]


def log(action, bit='', attempt='', code='', before='', after=''):
    try:
        open(LOG).close()
    except OSError:
        with open(LOG, 'w') as f:
            f.write(HEADER + '\n')
    row = ','.join(str(x) for x in (stamp(), chip_id, action, bit, attempt, code, before, after))
    with open(LOG, 'a') as f:
        f.write(row + '\n')
    print(row)


def attempts(bit):
    n = 0
    try:
        with open(LOG) as f:
            for line in f:
                c = line.strip().split(',')
                if len(c) > 3 and c[1] == chip_id and c[2] == 'program' and c[3] == str(bit):
                    n += 1
    except OSError:
        pass
    return n


def read_word(word):
    # precharge, raise sense while still precharging, end the precharge, then select the word
    idle()
    put(ui(preset=1))
    put(ui(preset=1, sense=1))
    put(ui(sense=1))
    put(ui(addr=word, sel=1, sense=1))
    v = (uo() >> 3) & 7
    put(ui(addr=word, sel=1))
    put(0)
    return v


def read_bit(bit):
    return read_word(bit // 3) >> (bit % 3) & 1


def read_all():
    need_start()
    words = [read_word(w) for w in range(16)]
    bits = ''.join(str(words[n // 3] >> (n % 3) & 1) for n in range(48))
    for w in range(16):
        print('word %2d  bits 2..0: %d%d%d   (bit numbers %d..%d)' % (
            w, words[w] >> 2 & 1, words[w] >> 1 & 1, words[w] & 1, 3 * w + 2, 3 * w))
    print('%d of 48 bits read 1' % bits.count('1'))
    log('read_all', 'all', after=bits)
    return bits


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


def program(bit, code=7):
    need_start()
    if not 0 <= bit < 48:
        raise ValueError('bit must be 0 to 47')
    word, col = bit // 3, bit % 3
    set_width(code)
    before = read_bit(bit)
    if before:
        print('bit %d already reads 1, not programming it' % bit)
        return 1
    attempt = attempts(bit) + 1
    us = (1 << (code - 1)) * 1000000 // clock_hz
    q = 'Blow bit %d (word %d, bit %d) on chip %s, attempt %d, pulse %d us? Type the bit number to confirm: ' % (
        bit, word, col, chip_id, attempt, us)
    if input(q).strip() != str(bit):
        print('cancelled, nothing programmed')
        return 0
    running = 0
    try:
        put(ui(addr=word), uio(col, key=ARM_KEY))
        if not uo() >> 6 & 1:
            raise RuntimeError('not armed (uo[6] low), check the uio wiring')
        put(ui(addr=word, sel=1))
        put(ui(addr=word, sel=1, prog=1))
        time.sleep_us(us + 1000)
        running = uo() >> 7 & 1
    finally:
        # prog is not synchronised to clk: drop the key (ends any pulse) and reset
        # (all programming transistors off) before the word select changes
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
    after = read_bit(bit)
    log('program', bit, attempt, code, before, after)
    if after:
        print('bit %d reads 1: blown' % bit)
    else:
        print('bit %d still reads 0. A partly blown fuse reads 0; run program(%d) again to retry' % (bit, bit))
    return after
