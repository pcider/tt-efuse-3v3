# SPDX-FileCopyrightText: © 2026 cider
# SPDX-License-Identifier: Apache-2.0

import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, Timer

ARM_KEY = 0b1010
DEFAULT_WIDTH = 7  # 2^6 = 64 cycles, 64 us at 1 MHz; the compiler docs ask for at least 50 us
COLS = (2, 2)  # bits per word in block A (5x) and block B (1.5x)
GL = os.environ.get('GATES') == 'yes'


def ui(addr=0, sel=0, preset=0, sense=0, prog=0):
    return addr | sel << 4 | preset << 5 | sense << 6 | prog << 7


def uio(col=3, cfg=0, blk=0, key=0):
    return col | cfg << 2 | blk << 3 | key << 4


def pulsing(dut):
    # uo[7] only; the raw array outputs on uo[2:0] are X until the first read
    return int(str(dut.uo_out.value)[0] == '1')


class Watch:
    # samples both macros mid-cycle: a COL_PROG_N bit is low exactly while uo[7] shows
    # a pulse, at most one fuse of both blocks at a time, only with a one-hot word
    # select set a cycle before and no word selected in the other block; records
    # every pulse as (block, word, bit, cycles)
    def __init__(self, dut):
        self.dut = dut
        self.pulses = []
        cocotb.start_soon(self.run())

    async def run(self):
        u = self.dut.user_project
        macros = (u.u_efuse_a, u.u_efuse_b)
        prev = [0, 0]
        run = None
        while True:
            await FallingEdge(self.dut.clk)
            vals = []
            for m, n in zip(macros, COLS):
                if not m.COL_PROG_N.value.is_resolvable or not m.BIT_SEL.value.is_resolvable:
                    break
                vals.append((int(m.COL_PROG_N.value), int(m.BIT_SEL.value), n))
            if len(vals) < 2:
                continue
            low = [(b, c) for b, (cpn, _, n) in enumerate(vals) for c in range(n) if not cpn >> c & 1]
            assert len(low) <= 1, f'more than one fuse programmed at once: {low}'
            assert bool(low) == bool(pulsing(self.dut)), f'COL_PROG_N low {low} but uo[7] = {pulsing(self.dut)}'
            if low:
                b, c = low[0]
                sel = vals[b][1]
                assert sel and sel & (sel - 1) == 0, f'block {b} BIT_SEL {sel:016b} not one-hot during a pulse'
                assert sel == prev[b], 'BIT_SEL changed during a pulse or was not set up a cycle before'
                assert vals[1 - b][1] == 0, 'a word is selected in the other block during a pulse'
                word = sel.bit_length() - 1
                if run is None:
                    run = [b, word, c, 0]
                assert run[:3] == [b, word, c], f'pulse moved from {run[:3]} to {[b, word, c]}'
                run[3] += 1
            elif run is not None:
                self.pulses.append(tuple(run))
                run = None
            prev = [vals[0][1], vals[1][1]]


async def setup(dut):
    clock = Clock(dut.clk, 1, unit='us')
    cocotb.start_soon(clock.start())
    dut.ena.value = 1
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 2)
    return Watch(dut)


async def read_word(dut, addr, blk=0):
    # as in the efuse_array docs: precharge, raise sense while still precharging
    # (this also precharges the bitline), end the precharge, then select the word.
    # Every input passes the same 2-flop synchroniser, so the steps keep their order.
    dut.uio_in.value = uio(blk=blk)
    dut.ui_in.value = ui(preset=1)
    await ClockCycles(dut.clk, 1)
    dut.ui_in.value = ui(preset=1, sense=1)
    await ClockCycles(dut.clk, 1)
    dut.ui_in.value = ui(sense=1)
    await ClockCycles(dut.clk, 1)
    dut.ui_in.value = ui(addr=addr, sel=1, sense=1)
    await ClockCycles(dut.clk, 5)
    raw = int(dut.uo_out.value) & 7
    rd = (int(dut.uo_out.value) >> 3) & 7
    assert raw == rd, f'raw {raw} and captured {rd} differ'
    # drop sense before the word select, the model checks this order
    dut.ui_in.value = ui(addr=addr, sel=1)
    await ClockCycles(dut.clk, 1)
    dut.ui_in.value = ui()
    dut.uio_in.value = 0
    await ClockCycles(dut.clk, 4)
    return rd


async def set_width(dut, code):
    dut.uio_in.value = uio(cfg=1)
    dut.ui_in.value = ui(addr=code)
    await ClockCycles(dut.clk, 4)
    got = int(dut.uo_out.value) & 0x3f
    dut.uio_in.value = 0
    dut.ui_in.value = 0
    await ClockCycles(dut.clk, 4)
    assert got == code, f'width code reads back {got}, wrote {code}'


async def program_bit(dut, blk, addr, col, key=ARM_KEY, phase_ns=0):
    dut.uio_in.value = uio(col, blk=blk, key=key)
    dut.ui_in.value = ui(addr=addr, sel=1)
    await ClockCycles(dut.clk, 4)
    if phase_ns:
        await Timer(phase_ns, unit='ns')
    dut.ui_in.value = ui(addr=addr, sel=1, prog=1)
    active = 0
    for _ in range(6):
        await FallingEdge(dut.clk)
        active |= pulsing(dut)
    for _ in range(20000):
        if not pulsing(dut):
            break
        await FallingEdge(dut.clk)
    dut.ui_in.value = ui(addr=addr, sel=1)
    await ClockCycles(dut.clk, 3)
    dut.ui_in.value = ui(addr=addr)
    dut.uio_in.value = 0
    await ClockCycles(dut.clk, 4)
    return active


async def program_word(dut, blk, addr, data, **kw):
    for col in range(COLS[blk]):
        if data >> col & 1:
            assert await program_bit(dut, blk, addr, col, **kw) == 1


async def read_block(dut, blk):
    return [await read_word(dut, a, blk) for a in range(16)]


@cocotb.test()
async def test_blank_reads_zero(dut):
    await setup(dut)
    for blk in (0, 1):
        assert await read_block(dut, blk) == [0] * 16, f'block {blk} not blank'


@cocotb.test()
async def test_program_and_read(dut):
    w = await setup(dut)
    await set_width(dut, DEFAULT_WIDTH)
    random.seed(180)
    for blk in (0, 1):
        other = await read_block(dut, 1 - blk)
        image = {a: random.randrange(1 << COLS[blk]) for a in range(14)}
        n0 = len(w.pulses)
        for a, d in image.items():
            await program_word(dut, blk, a, d)
        new = w.pulses[n0:]
        want = [(blk, a, c, 64) for a, d in image.items() for c in range(COLS[blk]) if d >> c & 1]
        assert new == want, f'block {blk} pulses {new}'
        for a, d in image.items():
            got = await read_word(dut, a, blk)
            assert got == d, f'block {blk} word {a}: read {got}, wrote {d}'
        assert await read_block(dut, 1 - blk) == other, f'block {1 - blk} changed'
    # OTP: programming more bits only adds blown bits, never clears them
    await program_word(dut, 0, 5, 0b11)
    assert await read_word(dut, 5, 0) == 0b11


@cocotb.test()
async def test_pulse_widths(dut):
    w = await setup(dut)
    # reset default, then 1 cycle up to 2^14 cycles, and code 0 is one cycle
    for blk in (0, 1):
        for code in (None, 1, 2, 4, 11, 15, 0):
            if code is not None:
                await set_width(dut, code)
            assert await program_bit(dut, blk, 15, 0) == 1
            want = 1 if code == 0 else 2 ** ((code or DEFAULT_WIDTH) - 1)
            assert w.pulses[-1] == (blk, 15, 0, want), f'code {code}: pulse {w.pulses[-1]}, want {want} cycles'
        await set_width(dut, DEFAULT_WIDTH)
        assert await read_word(dut, 15, blk) == 1


@cocotb.test()
async def test_prog_edge_any_phase(dut):
    # prog is asynchronous to clk: an edge at any phase gives exactly one pulse of the
    # exact length on the requested fuse, and a sub-cycle glitch between clock edges none
    w = await setup(dut)
    await set_width(dut, 3)
    random.seed(26)
    for i in range(24):
        blk = i & 1
        n0 = len(w.pulses)
        assert await program_bit(dut, blk, 14, i % COLS[blk], phase_ns=random.randrange(1, 1000)) == 1
        assert w.pulses[n0:] == [(blk, 14, i % COLS[blk], 4)], f'trial {i}: {w.pulses[n0:]}'
    n0 = len(w.pulses)
    dut.uio_in.value = uio(1, key=ARM_KEY)
    dut.ui_in.value = ui(addr=13, sel=1)
    await ClockCycles(dut.clk, 4)
    for _ in range(5):
        await FallingEdge(dut.clk)
        await Timer(100, unit='ns')
        dut.ui_in.value = ui(addr=13, sel=1, prog=1)
        await Timer(200, unit='ns')
        dut.ui_in.value = ui(addr=13, sel=1)
    await ClockCycles(dut.clk, 6)
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    await ClockCycles(dut.clk, 4)
    assert len(w.pulses) == n0, 'a glitch between clock edges started a pulse'
    await set_width(dut, DEFAULT_WIDTH)


@cocotb.test()
async def test_no_program_without_key_or_bit(dut):
    w = await setup(dut)
    # the fuse model keeps its state across tests, so compare with the words before
    before = (await read_word(dut, 3, 0), await read_word(dut, 3, 1))
    n = len(w.pulses)
    for key in (0, 0b1011, 0b1111, 0b0010, 0b10101 & 15):
        for blk in (0, 1):
            assert await program_bit(dut, blk, 3, 1, key=key) == 0
            assert (int(dut.uo_out.value) >> 6) & 1 == 0
    # bits 2 and 3 are no bits in either block
    assert await program_bit(dut, 0, 3, 2) == 0
    assert await program_bit(dut, 0, 3, 3) == 0
    assert await program_bit(dut, 1, 3, 2) == 0
    assert await program_bit(dut, 1, 3, 3) == 0
    # prog in the same clock as sel: the word select must lead the pulse
    for blk in (0, 1):
        dut.uio_in.value = uio(1, blk=blk, key=ARM_KEY)
        dut.ui_in.value = ui(addr=3, sel=1, prog=1)
        await ClockCycles(dut.clk, 6)
        assert not pulsing(dut)
        dut.ui_in.value = 0
        dut.uio_in.value = 0
        await ClockCycles(dut.clk, 4)
    # block changed in the same clock as prog: that block's word select is not set yet
    dut.uio_in.value = uio(1, blk=0, key=ARM_KEY)
    dut.ui_in.value = ui(addr=3, sel=1)
    await ClockCycles(dut.clk, 4)
    dut.uio_in.value = uio(1, blk=1, key=ARM_KEY)
    dut.ui_in.value = ui(addr=3, sel=1, prog=1)
    await ClockCycles(dut.clk, 6)
    assert not pulsing(dut)
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    await ClockCycles(dut.clk, 4)
    # prog while sensing or with cfg high does nothing either
    dut.uio_in.value = uio(1, key=ARM_KEY)
    dut.ui_in.value = ui(preset=1)
    await ClockCycles(dut.clk, 1)
    dut.ui_in.value = ui(preset=1, sense=1)
    await ClockCycles(dut.clk, 1)
    dut.ui_in.value = ui(addr=3, sense=1)
    await ClockCycles(dut.clk, 1)
    dut.ui_in.value = ui(addr=3, sel=1, sense=1)
    await ClockCycles(dut.clk, 3)
    dut.ui_in.value = ui(addr=3, sel=1, sense=1, prog=1)
    await ClockCycles(dut.clk, 6)
    assert not pulsing(dut)
    dut.ui_in.value = ui(addr=3, sel=1)
    await ClockCycles(dut.clk, 1)
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    await ClockCycles(dut.clk, 4)
    dut.uio_in.value = uio(1, key=ARM_KEY, cfg=1)
    dut.ui_in.value = ui(addr=3, sel=1)
    await ClockCycles(dut.clk, 4)
    dut.ui_in.value = ui(addr=3, sel=1, prog=1)
    await ClockCycles(dut.clk, 6)
    assert not pulsing(dut)
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    await ClockCycles(dut.clk, 4)
    await set_width(dut, DEFAULT_WIDTH)
    assert len(w.pulses) == n
    assert (await read_word(dut, 3, 0), await read_word(dut, 3, 1)) == before


@cocotb.test()
async def test_key_drop_and_block_switch(dut):
    w = await setup(dut)
    await set_width(dut, 11)
    # dropping the key ends a pulse within the synchroniser delay
    dut.uio_in.value = uio(1, blk=1, key=ARM_KEY)
    dut.ui_in.value = ui(addr=9, sel=1)
    await ClockCycles(dut.clk, 4)
    dut.ui_in.value = ui(addr=9, sel=1, prog=1)
    await ClockCycles(dut.clk, 50)
    assert pulsing(dut)
    dut.uio_in.value = uio(1, blk=1, key=0)
    await ClockCycles(dut.clk, 4)
    assert not pulsing(dut)
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    await ClockCycles(dut.clk, 4)
    assert w.pulses[-1][:3] == (1, 9, 1) and 46 <= w.pulses[-1][3] <= 50, f'pulse {w.pulses[-1]}'
    # switching the block or the word during a pulse changes nothing until it ends
    await set_width(dut, 7)
    dut.uio_in.value = uio(0, blk=0, key=ARM_KEY)
    dut.ui_in.value = ui(addr=9, sel=1)
    await ClockCycles(dut.clk, 4)
    dut.ui_in.value = ui(addr=9, sel=1, prog=1)
    await ClockCycles(dut.clk, 20)
    dut.uio_in.value = uio(0, blk=1, key=ARM_KEY)
    dut.ui_in.value = ui(addr=2, sel=1, prog=1)
    for _ in range(100):
        await FallingEdge(dut.clk)
        if not pulsing(dut):
            break
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    await ClockCycles(dut.clk, 4)
    assert w.pulses[-1] == (0, 9, 0, 64), f'pulse {w.pulses[-1]}'
    await set_width(dut, DEFAULT_WIDTH)


@cocotb.test()
async def test_reset_state_is_safe(dut):
    await setup(dut)
    await set_width(dut, 3)
    dut.uio_in.value = uio(1, blk=1, key=ARM_KEY)
    dut.ui_in.value = ui(addr=7, sel=1)
    await ClockCycles(dut.clk, 4)
    if not GL:
        # gate level: unit-delay flops let COL_PROG_N rise a moment after BIT_SEL
        # clears, which the model flags, so reset there with the word selected only
        dut.ui_in.value = ui(addr=7, sel=1, prog=1)
        await ClockCycles(dut.clk, 4)
        assert pulsing(dut)
    dut.rst_n.value = 0
    await Timer(100, unit='ns')
    assert not pulsing(dut)
    u = dut.user_project
    for m, n in ((u.u_efuse_a, 2), (u.u_efuse_b, 2)):
        assert int(m.BIT_SEL.value) == 0
        assert int(m.COL_PROG_N.value) == (1 << n) - 1
        assert int(m.PRESET_N.value) == 1
        assert int(m.SENSE.value) == 0
    if not GL:
        assert int(u.width.value) == DEFAULT_WIDTH
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    await ClockCycles(dut.clk, 1)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 4)
