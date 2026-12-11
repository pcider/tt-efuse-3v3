# SPDX-FileCopyrightText: © 2026 cider
# SPDX-License-Identifier: Apache-2.0

import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge

KEY = 0b101
ARM = 0xA5
NBITS = 9
MACROS = [('u_x1', 1), ('u_x1p5', 2), ('u_x2', 2), ('u_x3', 2), ('u_x5', 2)]
GL = os.environ.get('GATES') == 'yes'


def ui(addr=0, sel=0, preset=0, sense=0, prog=0):
    return addr | sel << 4 | preset << 5 | sense << 6 | prog << 7


def uio(tgt=15, cfg=0, key=0):
    return tgt | cfg << 4 | key << 5


class Watch:
    # samples the macro inputs mid-cycle: at most one fuse programmed at a time,
    # only with a one-hot word select that was already there a cycle before;
    # records every pulse length and every gap inside a sequence, in clock cycles
    def __init__(self, dut):
        self.dut = dut
        self.pulses = []
        self.gaps = []
        cocotb.start_soon(self.run())

    def cpn(self):
        v = 0
        shift = 0
        for name, w in MACROS:
            sig = getattr(self.dut.user_project, name).COL_PROG_N
            if not sig.value.is_resolvable:
                return None
            v |= int(sig.value) << shift
            shift += w
        return v

    def flags(self):
        v = int(self.dut.uo_out.value)
        return (v >> 2) & 1, (v >> 3) & 1

    async def run(self):
        sel_sig = self.dut.user_project.u_x1.BIT_SEL
        prev_sel = 0
        run = gap = 0
        while True:
            await FallingEdge(self.dut.clk)
            cpn = self.cpn()
            if cpn is None or not sel_sig.value.is_resolvable or not self.dut.uo_out.value.is_resolvable:
                continue
            sel = int(sel_sig.value)
            zeros = NBITS - bin(cpn).count('1')
            assert zeros <= 1, f'COL_PROG_N {cpn:09b}: more than one fuse programmed at once'
            busy, done = self.flags()
            if zeros:
                assert sel and sel & (sel - 1) == 0, f'BIT_SEL {sel:016b} not one-hot during a pulse'
                assert sel == prev_sel, 'BIT_SEL changed during a pulse or was not set up a cycle before'
                if gap:
                    self.gaps.append(gap)
                    gap = 0
                run += 1
            elif run:
                self.pulses.append(run)
                run = 0
                gap = 1 if busy and not done else 0
            elif gap:
                gap = gap + 1 if busy and not done else 0
            prev_sel = sel


async def setup(dut):
    clock = Clock(dut.clk, 100, unit='ns')
    cocotb.start_soon(clock.start())
    dut.ena.value = 1
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 2)
    return Watch(dut)


def uo(dut):
    return int(dut.uo_out.value)


async def write_reg(dut, addr, val):
    dut.ui_in.value = val
    dut.uio_in.value = uio(addr, cfg=1)
    await ClockCycles(dut.clk, 4)
    got = uo(dut)
    # data left on ui after cfg drops is harmless (no key, prog edge already seen)
    # but can start a sense without a precharge, which the model flags
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    await ClockCycles(dut.clk, 3)
    return got


async def read_reg(dut, addr):
    assert addr >= 8, 'registers 0-3 are written while cfg is high'
    dut.ui_in.value = 0
    dut.uio_in.value = uio(addr, cfg=1)
    await ClockCycles(dut.clk, 4)
    got = uo(dut)
    dut.uio_in.value = 0
    await ClockCycles(dut.clk, 3)
    return got


async def setup_pulse(dut, m, e, reps=0, gap=0):
    assert await write_reg(dut, 0, m) == m
    v = reps << 4 | e
    assert await write_reg(dut, 1, v) == v
    assert await write_reg(dut, 2, gap) == gap


async def arm(dut, val=ARM):
    assert await write_reg(dut, 3, val) == val


async def read_word(dut, addr, tgt=0):
    # the documented order: preset, raise sense while still precharging (this
    # also precharges the bitlines), end the precharge, then select the word
    dut.uio_in.value = uio(tgt)
    dut.ui_in.value = ui(preset=1)
    await ClockCycles(dut.clk, 1)
    dut.ui_in.value = ui(preset=1, sense=1)
    await ClockCycles(dut.clk, 1)
    dut.ui_in.value = ui(sense=1)
    await ClockCycles(dut.clk, 1)
    dut.ui_in.value = ui(addr=addr, sel=1, sense=1)
    await ClockCycles(dut.clk, 5)
    raw, cap = uo(dut) & 1, (uo(dut) >> 1) & 1
    assert raw == cap, f'raw {raw} and captured {cap} differ'
    # drop sense before the word select, the model checks this order
    dut.ui_in.value = ui(addr=addr, sel=1)
    await ClockCycles(dut.clk, 1)
    dut.ui_in.value = ui()
    await ClockCycles(dut.clk, 3)
    word = await read_reg(dut, 8) | (await read_reg(dut, 9)) << 8
    assert (word >> tgt) & 1 == cap, f'bit {tgt}: uo[1] {cap}, register {word:09b}'
    return word


async def program(dut, addr, tgt, key=KEY):
    # returns 1 if a pulse ran
    dut.uio_in.value = uio(tgt, key=key)
    dut.ui_in.value = ui(addr=addr, sel=1)
    await ClockCycles(dut.clk, 4)
    dut.ui_in.value = ui(addr=addr, sel=1, prog=1)
    active = 0
    for _ in range(6):
        await FallingEdge(dut.clk)
        active |= uo(dut) >> 7
    for _ in range(400000):
        await FallingEdge(dut.clk)
        if not (uo(dut) >> 2) & 1 or (uo(dut) >> 3) & 1:
            break
    dut.ui_in.value = ui(addr=addr, sel=1)
    await ClockCycles(dut.clk, 4)
    assert not (uo(dut) >> 2) & 1, 'still busy after prog dropped'
    dut.ui_in.value = ui(addr=addr)
    dut.uio_in.value = 0
    await ClockCycles(dut.clk, 4)
    return active


async def program_word(dut, addr, data, **kw):
    for t in range(NBITS):
        if data >> t & 1:
            assert await program(dut, addr, t, **kw) == 1


@cocotb.test()
async def test_blank_reads_zero(dut):
    await setup(dut)
    assert await read_reg(dut, 12) == 0xE2
    for a in range(16):
        assert await read_word(dut, a, tgt=a % NBITS) == 0, f'word {a} not blank'


@cocotb.test()
async def test_program_and_read(dut):
    w = await setup(dut)
    await setup_pulse(dut, 10, 0)
    await arm(dut)
    random.seed(180)
    image = {a: random.randrange(1 << NBITS) for a in range(12)}
    for a, d in image.items():
        await program_word(dut, a, d)
    n = sum(bin(d).count('1') for d in image.values())
    assert w.pulses == [10] * n, f'pulses {w.pulses}'
    assert await read_reg(dut, 11) == n % 256
    for a, d in image.items():
        got = await read_word(dut, a, tgt=a % NBITS)
        assert got == d, f'word {a}: read {got:09b}, wrote {d:09b}'
    # OTP: programming more bits only adds blown bits, never clears them
    await program_word(dut, 5, (1 << NBITS) - 1 & ~image[5])
    assert await read_word(dut, 5) == (1 << NBITS) - 1


@cocotb.test()
async def test_pulse_widths(dut):
    w = await setup(dut)
    await arm(dut)
    # reset default (1 x 10^2), then 100 ns to 200 us at 10 MHz, word 15
    for t, me in enumerate([None, (1, 0), (3, 0), (1, 1), (1, 2), (25, 1), (2, 3)]):
        if me:
            await setup_pulse(dut, *me)
        assert await program(dut, 15, t) == 1
        m, e = me or (1, 2)
        assert w.pulses[-1] == m * 10 ** e, f'{me}: pulse {w.pulses[-1]} cycles, want {m * 10 ** e}'
    # M = 0 gives no pulse at all
    n = len(w.pulses)
    await setup_pulse(dut, 0, 0)
    assert await program(dut, 15, 7) == 0
    assert len(w.pulses) == n
    assert await read_word(dut, 15) == 0x7f


@cocotb.test()
async def test_repeats(dut):
    w = await setup(dut)
    await arm(dut)
    await setup_pulse(dut, 2, 0, reps=3, gap=5)
    await program(dut, 13, 8)
    assert w.pulses == [2] * 4, f'pulses {w.pulses}'
    assert w.gaps == [5] * 3, f'gaps {w.gaps}'
    # gap 0 means a gap as long as the pulse
    await setup_pulse(dut, 3, 0, reps=1)
    await program(dut, 13, 6)
    assert w.pulses[-2:] == [3, 3] and w.gaps[-1] == 3, f'pulses {w.pulses} gaps {w.gaps}'
    assert await read_reg(dut, 11) == 6
    assert await read_word(dut, 13) == 1 << 8 | 1 << 6


@cocotb.test()
async def test_no_program_without_key_or_arm(dut):
    w = await setup(dut)
    await setup_pulse(dut, 5, 0)
    # the fuse model keeps its state across tests, so compare with the word before
    before = await read_word(dut, 3)
    n = len(w.pulses)
    # key right but the arm register not written
    assert await program(dut, 3, 2) == 0
    await arm(dut)
    for key in (0, 0b100, 0b111, 0b001):
        assert await program(dut, 3, 2, key=key) == 0
        assert (uo(dut) >> 6) & 1 == 0
    # bits 9-15 are no bit
    for t in (9, 12, 15):
        assert await program(dut, 3, t) == 0
    # prog in the same clock as sel: the word select must lead the pulse
    dut.uio_in.value = uio(2, key=KEY)
    dut.ui_in.value = ui(addr=3, sel=1, prog=1)
    await ClockCycles(dut.clk, 4)
    assert not uo(dut) >> 7
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    await ClockCycles(dut.clk, 2)
    # prog while sensing does nothing either
    dut.uio_in.value = uio(2, key=KEY)
    dut.ui_in.value = ui(preset=1)
    await ClockCycles(dut.clk, 1)
    dut.ui_in.value = ui(preset=1, sense=1)
    await ClockCycles(dut.clk, 1)
    dut.ui_in.value = ui(addr=3, sense=1)
    await ClockCycles(dut.clk, 1)
    dut.ui_in.value = ui(addr=3, sel=1, sense=1)
    await ClockCycles(dut.clk, 2)
    dut.ui_in.value = ui(addr=3, sel=1, sense=1, prog=1)
    await ClockCycles(dut.clk, 4)
    assert not uo(dut) >> 7
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    await ClockCycles(dut.clk, 2)
    # writing anything else to the arm register disarms
    await arm(dut, 0x5A)
    assert await program(dut, 3, 2) == 0
    assert len(w.pulses) == n
    assert await read_word(dut, 3) == before


@cocotb.test()
async def test_key_drop_ends_pulse(dut):
    w = await setup(dut)
    await setup_pulse(dut, 50, 1)
    await arm(dut)
    dut.uio_in.value = uio(4, key=KEY)
    dut.ui_in.value = ui(addr=9, sel=1)
    await ClockCycles(dut.clk, 2)
    dut.ui_in.value = ui(addr=9, sel=1, prog=1)
    await ClockCycles(dut.clk, 50)
    assert uo(dut) >> 7
    dut.uio_in.value = uio(4, key=0)
    await ClockCycles(dut.clk, 5)
    assert not uo(dut) >> 7
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    await ClockCycles(dut.clk, 3)
    assert 48 <= w.pulses[-1] <= 54, f'pulse {w.pulses[-1]} cycles'


@cocotb.test()
async def test_reset_state_is_safe(dut):
    await setup(dut)
    await setup_pulse(dut, 100, 0)
    await arm(dut)
    dut.uio_in.value = uio(1, key=KEY)
    dut.ui_in.value = ui(addr=7, sel=1)
    await ClockCycles(dut.clk, 4)
    # not mid-pulse: the simulator may update BIT_SEL before COL_PROG_N, which
    # the model flags (in silicon that moment is harmless, no select is on)
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 1)
    assert not uo(dut) >> 7
    if not GL:
        u = dut.user_project
        assert int(u.bit_sel.value) == 0
        assert int(u.col_prog_n.value) == 0x1ff
        assert int(u.preset_n.value) == 1
        assert int(u.sense_r.value) == 0
        assert int(u.arm.value) == 0
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 2)
    # reset also disarms
    assert (await read_reg(dut, 10)) >> 3 & 1 == 0


@cocotb.test()
async def test_micropython_script(dut):
    # runs docs/efuse_experiment.py, the demo board script, against the design through a stand-in
    # ttboard module; waits are cut to a tenth so the run stays short
    import sys
    import tempfile
    import time
    from cocotb.task import bridge, resume
    from cocotb.triggers import Timer
    from cocotb.utils import get_sim_time
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path[:0] = [os.path.join(here, 'mpy'), os.path.join(here, '..', 'docs')]
    from ttboard import demoboard
    import efuse_experiment as ex
    widths = ex.WIDTHS_NS[:5] if os.environ.get('GATES') == 'yes' else ex.WIDTHS_NS[:6]
    for ns in ex.WIDTHS_NS:
        m, e = ex.cycles_for(ns)
        assert 0 < m < 256 and e <= 5 and m * 10 ** e == ns // 100
    dut.ena.value = 1
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    dut.rst_n.value = 1
    # a fresh chip: the earlier tests blew fuses in the models
    for name, _ in MACROS:
        for i in range(16):
            getattr(dut.user_project, name).fuses[i].value = 0
    w = Watch(dut)

    async def put(sig, v):
        sig.value = v
        await Timer(500, unit='ns')

    async def clock(hz):
        cocotb.start_soon(Clock(dut.clk, 10 ** 9 // hz, unit='ns').start())
        await Timer(1, unit='us')

    async def reset(v):
        dut.rst_n.value = 0 if v else 1
        await Timer(1, unit='us')

    async def out():
        await Timer(300, unit='ns')
        return int(dut.uo_out.value)

    async def sleep(ns):
        await Timer(ns, unit='ns')

    async def now_ms():
        return int(get_sim_time('ms'))

    async def deselect():
        dut.ena.value = 0
        await Timer(1, unit='us')

    async def select(name):
        # selecting powers the tile up with random registers: the script must hold rst_n low
        assert int(dut.rst_n.value) == 0, 'project selected out of reset'
        dut.ena.value = 1
        await Timer(1, unit='us')

    demoboard.HOOKS.update(
        ui=resume(lambda v: put(dut.ui_in, v)), uio=resume(lambda v: put(dut.uio_in, v)),
        uo=resume(out), clock=resume(clock), reset=resume(reset), oe=lambda v: None,
        disable=resume(deselect), enable=resume(select))
    time.sleep_us = resume(lambda n: sleep(n * 100))
    time.sleep_ms = resume(lambda n: sleep(n * 100_000))
    time.ticks_ms = resume(now_ms)
    time.ticks_diff = lambda a, b: a - b
    tmp = tempfile.mkdtemp()
    cwd = os.getcwd()
    os.chdir(tmp)
    try:
        await bridge(ex.run)('sim', words=range(len(widths)), widths=widths)
    finally:
        os.chdir(cwd)
    lines = open(os.path.join(tmp, 'efuse_sim.csv')).read().split('\n')
    assert lines[0] == ex.HEADER
    rows = [dict(zip(ex.HEADER.split(','), r.split(','))) for r in lines[1:] if r]
    blank = [r for r in rows if r['action'] == 'blank']
    prog = [r for r in rows if r['action'] == 'program']
    final = [r for r in rows if r['action'] == 'final']
    assert len(blank) == 144 and all(r['before'] == r['after'] == '0' for r in blank)
    assert len(prog) == 9 * len(widths)
    for i, r in enumerate(prog):
        assert (int(r['word']), int(r['bit']), int(r['pulse_ns'])) == (i // 9, i % 9, widths[i // 9]), r
        assert (r['attempt'], r['pulses'], r['before'], r['after']) == ('1', '1', '0', '1'), r
        assert r['block'] == ex.BLOCKS[i % 9][0] and r['margin'] == 'NA' and r['design'] == 'e2'
    assert len(final) == 144
    for r in final:
        assert r['after'] == ('1' if int(r['word']) < len(widths) else '0'), r
    want = [ns // 100 for ns in widths for _ in range(9)]
    assert w.pulses == want, w.pulses
    dut._log.info(f'{len(rows)} CSV rows, pulses in cycles {sorted(set(w.pulses))}')
