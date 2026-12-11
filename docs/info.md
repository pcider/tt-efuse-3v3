## How it works

This tile holds a 16 word x 3 bit (48 bit) one-time-programmable eFuse array for GF180MCU,
made with the open [gf180_efuse_compiler](https://github.com/egorxe/gf180_efuse_compiler)
(Apache-2.0, basic `efuse_array` block, no digital wrapper). Each bit is a poly eFuse with a
select NMOS. Each column has a programming PMOS and a sense amplifier. Blowing a fuse
raises its resistance from about 200 ohm, and the sense amplifier reads a blown fuse as 1.

**The experiment.** The stock compiler sizes the array for a 5 V supply, and its fuses have
been blown on silicon at 4.5 V. A Tiny Tapeout GF180 tile only has its 3.3 V supply. Here the
compiler was patched so the transistor sizes are parameters, and the array was made with a
3x select NMOS (3 x 30.5 = 91.5 um) and a 2x programming PMOS (8 x 38.25 = 306 um):
`./efuse.py 16 3 --nmos-nf 3 --pmos-nf 8`. In simulation this passes the same fuse current
at 3.3 V as the stock array at 4.5 V. **Programming from 3.3 V is not verified on silicon.
This tile is the test, and it may not blow any fuse.**

The macro is 109.56 x 118.90 um. It has two VDD and two VSS ports (one pair for the sense
amplifiers, one for the programming PMOS and select NMOS), not joined inside the macro.
The tile draws a full-height VPWR or VGND strap over each of them, so every port reaches
the tile supply through metal.

The pins drive the array almost directly. Every array control comes from a register clocked
by `clk`, so the array never sees a glitch. Reset puts it in a safe idle state: no word
selected, every programming PMOS off, precharge off. A programming pulse needs an arm key on
`uio[7:3]`, blows exactly one fuse, and has a length set in clock cycles.

### Pinout

| Pin | Name | Function |
|-----|------|----------|
| `ui[3:0]` | `addr` | word address 0 to 15 (also the pulse code written with `cfg`) |
| `ui[4]` | `sel` | drive the one-hot word select for `addr` |
| `ui[5]` | `preset` | precharge the sense amplifiers (macro `PRESET_N` low) |
| `ui[6]` | `sense` | enable the sense amplifiers |
| `ui[7]` | `prog` | a rising edge starts one programming pulse, only when armed |
| `uio[1:0]` | `bit` | bit (column) to blow, 0 to 2; 3 blows nothing |
| `uio[2]` | `cfg` | write `ui[3:0]` to the pulse code and show the code on `uo[3:0]` |
| `uio[7:3]` | `key` | arm key, must be `10101` or `prog` does nothing |
| `uo[2:0]` | `out` | live array output (the pulse code while `cfg` is high) |
| `uo[5:3]` | `rd` | array output captured on each clock while `sense` is high |
| `uo[6]` | `armed` | the key is right |
| `uo[7]` | `prog_active` | a programming pulse is being applied |

All `uio` pins are inputs. Bit number n used below is word n / 3, bit n mod 3.

Pulse code n: 1 to 15 gives 2^(n-1) clock cycles (1 us to 16 ms at 1 MHz). 0 makes the
pulse last as long as `prog` is held; avoid it. After reset the code is 7: 64 cycles, 64 us
at 1 MHz, above the 50 us the compiler docs ask for.

### Simulation results (SPICE and models, not silicon)

Programming current through one fuse:

| Case | Current |
|------|---------|
| This macro, extracted layout with wire resistance, typical, 27 C, 3.3 V | 11.5 mA |
| This macro, same, slow corner, 3.0 V | 9.5 mA |
| Stock 5 V macro at 4.5 V (has blown fuses on silicon), typical / slow | 11.2 / 9.5 mA |
| This macro with the TT power switch (about 2.8 ohm) and chip supply path (about 12 ohm typical, 23 ohm pessimistic), typical | about 11.2 mA |
| Same, ss, 125 C, 3.0 V | 8.3 mA |
| Same, ff, -40 C, 3.6 V | 13.2 mA |

The array draws this current from the shared tile supply, so program one bit at a time
(the logic only allows that).

A thermal model, calibrated on the single silicon pass/fail result available, gives a
chance to blow a fuse in one pulse of about 0.85 on typical parts, 0.1 to 0.3 on slow or hot
parts and about 1.0 on fast or cold parts. This is a model, not a prediction. In the model
the threshold is flat for pulses from 1 us to 10 ms, so retrying is worth more than a longer
pulse.

Reading: the sense amplifier trips at 5.1 to 11.2 kohm across corners, plus about 1.5 kohm
of mismatch, so a bit reads 1 only if the fuse is above about 13 kohm. An intact fuse (about
200 ohm) reads 0. A partly blown fuse below 13 kohm also reads 0, which is why the test
allows repeated attempts and logs each one. The PDK's own 900 ohm "blown" value would read
as intact.

The PDK models the fuse as a fixed resistor, so no open tool simulates the blow itself. The
numbers above say the current matches the stock array at 4.5 V; only silicon can say whether
that blows a fuse.

## How to test

Use the demo board (RP2040 or RP2350) with a 1 MHz project clock. Change at most one group of
inputs per step and leave at least one clock between steps.

### Read one word

The order matters. In SPICE, raising `sense` only after the precharge has ended reads 0 even
for a 1 Mohm fuse, and selecting a word while the precharge is still on reads every bit as 1.

1. `preset` = 1.
2. `preset` = 1 and `sense` = 1 (sense goes high while the precharge is still on).
3. `preset` = 0, keep `sense` = 1.
4. Put the word on `ui[3:0]` and set `sel` = 1. After at least 2 clocks read `uo[5:3]`
   (bit 2 on `uo[5]`, bit 0 on `uo[3]`).
5. `sense` = 0, keep `sel`. Then `sel` = 0.

Keep the key off (`uio[7:3]` not `10101`) and `uio[1:0]` = 3 while reading.

### Program one bit

1. Optional: set the pulse code. `cfg` = 1 with the code on `ui[3:0]`, check it on
   `uo[3:0]`, then `cfg` = 0.
2. `uio[1:0]` = the bit (0 to 2), `uio[7:3]` = `10101`, `ui[3:0]` = the word, all other
   `ui` pins 0. Check `uo[6]` = 1.
3. `sel` = 1, wait at least one clock (the word select must be set before the pulse).
4. `prog` = 1. `uo[7]` is high during the pulse.
5. After the pulse time, check `uo[7]` = 0. Then drop the key (this also ends a pulse at
   once), hold `rst_n` low, clear `prog`, `sel` and the other inputs, and release `rst_n`.
6. Read the word back.

`prog` is not synchronised to `clk`. A `prog` edge that lands right on a clock edge could,
very rarely, leave a programming PMOS on after the pulse. The reset in step 5, done before
the word select changes, turns every programming PMOS off.

The logic refuses to start a pulse without the key, with bit 3, without the word select
already set, or while `preset`, `sense` or `cfg` is high.

### Test procedure

The script `test/demoboard/efuse_test.py` does all of this and logs one CSV row per action to
`efuse_log.csv` on the board (timestamp, chip id, action, bit, attempt, pulse code, read
before, read after).

```
mpremote rtc --set + cp test/demoboard/efuse_test.py : + repl
>>> import efuse_test as ef
>>> ef.start('chip01')   # select the project, 1 MHz clock, reset
>>> ef.read_all()        # a fresh chip reads 48 zeros
>>> ef.program(4)        # asks you to type 4, then blows bit 4 with a 64 us pulse
>>> ef.program(4)        # if it still reads 0, try again; every attempt is logged
>>> ef.read_all()        # only bit 4 should read 1
```

1. Read all 48 bits. All should read 0.
2. Program one bit with the default 64 us pulse and read it back.
3. If it still reads 0, retry the same bit a few times. Longer pulses (`ef.program(4, 9)`,
   256 us) are allowed but the model says they help little.
4. Read all bits again. Only the programmed bit may read 1.
5. If you can, capture the 3.3 V supply current during a pulse (a shunt and a scope; code
   15 gives a 16 ms pulse).
6. Copy `efuse_log.csv` off the board (`mpremote cp :efuse_log.csv .`).

## External hardware

None. A current meter on the 3.3 V supply is useful but optional.

## Credits

The eFuse array is generated by [gf180_efuse_compiler](https://github.com/egorxe/gf180_efuse_compiler)
by egorxe, Apache-2.0, at commit `e77f729`, with the patch in
`macros/gf180_efuse_compiler-3v3.patch` (adds the `--nmos-w`, `--nmos-nf`, `--pmos-w` and
`--pmos-nf` options).
