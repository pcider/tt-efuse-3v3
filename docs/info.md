## How it works

This tile (tile 2 of 2) holds two one-time-programmable GF180MCU eFuse arrays, 64 bits in total, made
with the open [gf180_efuse_compiler](https://github.com/egorxe/gf180_efuse_compiler)
(Apache-2.0, basic `efuse_array` block, no digital wrapper). Each bit is a poly eFuse with a
select NMOS. Each column has a programming PMOS and a sense amplifier. Blowing a fuse raises
its resistance from about 200 ohm, and the sense amplifier reads a blown fuse as 1.

**The experiment.** The stock compiler sizes the array for a 5 V supply, and its fuses have
been blown on silicon at 4.5 V. A Tiny Tapeout GF180 tile only has its 3.3 V supply. Here the
compiler was patched so the transistor sizes are parameters. Tile 1
(`tt_um_pcider_efuse_experiment`) holds a 3x and a 2x select NMOS; this tile holds the
largest and the smallest size, so the two tiles together compare four sizes:

| Block | Array | Select NMOS | Programming PMOS | Compiler options |
|-------|-------|-------------|------------------|------------------|
| A | 16 words x 2 bits (32) | 5x, 5 x 30.5 = 152.5 um | 12 x 38.25 = 459 um | `16 2 --nmos-w 30.5 --nmos-nf 5 --pmos-w 38.25 --pmos-nf 12` |
| B | 16 words x 2 bits (32) | 1.5x, 3 x 15.25 = 45.75 um | 8 x 38.25 = 306 um | `16 2 --nmos-w 15.25 --nmos-nf 3 --pmos-w 38.25 --pmos-nf 8` |

**Programming from 3.3 V is not verified on silicon. This tile is the test, and it may not
blow any fuse.**

Block A is 174.64 x 79.52 um, block B 63.81 x 79.52 um. Each has two VDD and two VSS ports
(one pair for the sense amplifiers, one for the programming PMOS and select NMOS), not
joined inside the macro. The tile draws a full-height VPWR or VGND strap over every port of
both macros, so every port reaches the tile supply through metal.

The pins drive the arrays almost directly. Every input first passes a 2-flop synchroniser
(2 clocks of latency), and every array control comes from a register clocked by `clk`, so
the arrays never see a glitch and no decision is taken on a half-sampled pin. A programming
pulse is always counted in clock cycles, and a programming PMOS can only be on while the
pulse state is active (`uo[7]` high). Reset puts both arrays in a safe idle state: no word
selected, every programming PMOS off, precharge off. A pulse needs an arm key on
`uio[7:4]` and blows exactly one fuse of one block; the other block has no word selected.

### Pinout

| Pin | Name | Function |
|-----|------|----------|
| `ui[3:0]` | `addr` | word address 0 to 15 (also the pulse code written with `cfg`) |
| `ui[4]` | `sel` | drive the one-hot word select for `addr` in the chosen block |
| `ui[5]` | `preset` | precharge the chosen block's sense amplifiers (`PRESET_N` low) |
| `ui[6]` | `sense` | enable the chosen block's sense amplifiers |
| `ui[7]` | `prog` | a rising edge starts one programming pulse, only when armed |
| `uio[1:0]` | `bit` | bit (column) to blow: 0 or 1; 2 and 3 blow nothing |
| `uio[2]` | `cfg` | write `ui[3:0]` to the pulse code and show the code on `uo[3:0]` |
| `uio[3]` | `block` | 0 = block A (5x), 1 = block B (1.5x) |
| `uio[7:4]` | `key` | arm key, must be `1010` or `prog` does nothing |
| `uo[2:0]` | `out` | live output of the chosen block, `uo[2]` is always 0 (the pulse code while `cfg` is high) |
| `uo[5:3]` | `rd` | output of the chosen block captured on each clock while `sense` is high |
| `uo[6]` | `armed` | the key is right |
| `uo[7]` | `prog_active` | a programming pulse is being applied |

All `uio` pins are inputs. Bit number n used below: word n / 2, bit n mod 2, in both blocks.

Pulse code n: 1 to 15 gives 2^(n-1) clock cycles (1 us to 16 ms at 1 MHz), 0 gives one cycle.
After reset the code is 7: 64 cycles, 64 us at 1 MHz, above the 50 us the compiler docs ask for.

### Simulation results (SPICE and models, not silicon)

| Case | Fuse current |
|------|--------------|
| Block A (5x) macro alone, extracted layout with wire resistance, typical, 27 C, 3.3 V | 11.9 mA |
| Block B (1.5x) macro alone, same conditions | 9.2 mA |
| Tile 1 sizes in the same simulation: 3x / 2x (and a 1x control) | 11.0 / 10.3 (7.0) mA |
| Stock 5 V macro at 4.5 V (has blown fuses on silicon), typical | 11.2 mA |

At the slow corner (125 C, 3.0 V) each size passes about 3 mA less. The TT power switch and
chip supply path lower the current a little more; that was simulated for the tile 1 sizes
only (3x 11.7 mA, 2x 10.7 mA with the path, the macro-alone numbers above used a separate
extraction). The arrays draw this current from the shared tile supply, so the logic only
ever programs one bit at a time.

A thermal model, calibrated on the single silicon pass/fail result available, gives a chance
to blow a fuse in one pulse of about 0.93 for 3x and 0.75 for 2x on typical parts. The 5x
array passes about as much current as 3x, and the 1.5x array clearly less, so 1.5x is
expected to blow less often than 2x. This is a model, not a prediction. In the model the
threshold is flat for pulses from 1 us to 10 ms, so retrying is worth more than a longer pulse.

Reading: the sense amplifier trips at 5.1 to 11.2 kohm across corners, plus about 1.5 kohm of
mismatch, so a bit reads 1 only if the fuse is above about 13 kohm. An intact fuse (about
200 ohm) reads 0. A partly blown fuse below 13 kohm also reads 0, which is why the test allows
repeated attempts and logs each one. The PDK's own 900 ohm "blown" value would read as intact.

The PDK models the fuse as a fixed resistor, so no open tool simulates the blow itself. Only
silicon can say whether either size blows a fuse.

## How to test

Use the demo board (RP2040 or RP2350) with a 1 MHz project clock. Change at most one group of
inputs per step and leave at least two clocks between steps (the synchroniser delays every
input by the same 2 clocks, so the order of the steps is kept).

### Read one word

The order matters. In SPICE, raising `sense` only after the precharge has ended reads 0 even
for a 1 Mohm fuse, and selecting a word while the precharge is still on reads every bit as 1.

1. `block` as wanted, `preset` = 1.
2. `preset` = 1 and `sense` = 1 (sense goes high while the precharge is still on).
3. `preset` = 0, keep `sense` = 1.
4. Put the word on `ui[3:0]` and set `sel` = 1. After at least 5 clocks read `uo[5:3]`
   (bit 1 on `uo[4]`, bit 0 on `uo[3]`; `uo[5]` is 0).
5. `sense` = 0, keep `sel`. Then `sel` = 0.

Keep the key off (`uio[7:4]` not `1010`) and `uio[1:0]` = 3 while reading.

### Program one bit

1. Optional: set the pulse code. `cfg` = 1 with the code on `ui[3:0]`, check it on
   `uo[3:0]`, then `cfg` = 0.
2. `uio[1:0]` = the bit, `uio[3]` = the block, `uio[7:4]` = `1010`, `ui[3:0]` = the word,
   all other `ui` pins 0. Check `uo[6]` = 1.
3. `sel` = 1, wait at least 3 clocks (the word select must be set before the pulse).
4. `prog` = 1. The pulse starts 3 clocks later; `uo[7]` is high while it runs.
5. After the pulse time, check `uo[7]` = 0. Then drop the key, hold `rst_n` low, clear
   `prog`, `sel` and the other inputs, and release `rst_n`. With the synchroniser this
   reset is a safety habit, not a requirement.
6. Read the word back.

The logic refuses to start a pulse without the key, with a bit the block does not have,
without the block's word select already set, or while `preset`, `sense` or `cfg` is high.
Dropping the key ends a pulse within 3 clocks. Changing the block, word or bit during a
pulse changes nothing until the pulse ends.

### Test procedure

The script `test/demoboard/efuse_test.py` does all of this and logs one CSV row per action to
`efuse_log.csv` on the board (timestamp, chip id, action, block, select size, bit, attempt,
pulse code, read before, read after).

```
mpremote rtc --set + cp test/demoboard/efuse_test.py : + repl
>>> import efuse_test as ef
>>> ef.start('chip01')       # select the project, 1 MHz clock, reset
>>> ef.read_all()            # a fresh chip reads 64 zeros
>>> ef.program('A', 4)       # asks you to type 4, then blows block A bit 4 with a 64 us pulse
>>> ef.program('B', 4)       # the same on block B (1.5x select)
>>> ef.program('B', 4)       # if it still reads 0, try again; every attempt is logged
>>> ef.read_all()            # only the programmed bits should read 1
```

1. Read all 64 bits. All should read 0.
2. Program one bit in block A and one in block B with the default 64 us pulse, and read back.
3. If a bit still reads 0, retry it a few times. Longer pulses (`ef.program('B', 4, 9)`,
   256 us) are allowed but the model says they help little.
4. Repeat on a few more bits in each block, alternating blocks, to compare the two sizes.
5. Read all bits again. Only the programmed bits may read 1.
6. If you can, capture the 3.3 V supply current during a pulse (a shunt and a scope; code
   15 gives a 16 ms pulse).
7. Copy `efuse_log.csv` off the board (`mpremote cp :efuse_log.csv .`).

## External hardware

None. A current meter on the 3.3 V supply is useful but optional.

## Credits

The eFuse arrays are generated by [gf180_efuse_compiler](https://github.com/egorxe/gf180_efuse_compiler)
by egorxe, Apache-2.0, at commit `e77f729`, with the patch in
`macros/gf180_efuse_compiler-3v3.patch` (adds the `--nmos-w`, `--nmos-nf`, `--pmos-w` and
`--pmos-nf` options). Block A's cells are renamed with the prefix `x5_` and block B's with
`x1p5_` so both arrays fit in one GDS.
