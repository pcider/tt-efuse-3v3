## How it works

This 1x2 tile is an experiment on GF180MCU poly eFuses (PLFUSE layer): which select
transistor size is needed to blow a fuse from the 3.3 V tile supply. It holds five
one-time-programmable arrays made with a patched
[gf180_efuse_compiler](https://github.com/egorxe/gf180_efuse_compiler) (basic
`efuse_array` block). The patch makes the select NMOS and programming PMOS sizes
parameters. The stock compiler sizes the array for a 5 V supply.

| Bits (`uio[3:0]`) | Block | Select NMOS | Programming PMOS | Words x bits |
|---|---|---|---|---|
| 0 | x1 (stock, the control) | 30.5 um | 153 um | 16 x 1 |
| 1, 2 | x1p5 | 45.75 um | 306 um | 16 x 2 |
| 3, 4 | x2 | 61 um | 306 um | 16 x 2 |
| 5, 6 | x3 | 91.5 um | 306 um | 16 x 2 |
| 7, 8 | x5 | 152.5 um | 459 um | 16 x 2 |

That is 144 bits: 16 for the stock-size control and 32 for each larger size.

Each array has two VDD and two VSS ports (sense amps on one, programming PMOS and
select NMOS on the other), which are not joined inside the array. The tile draws a
full-height VPWR or VGND strap over every one of them, so all of them reach the tile
supply through metal.

Every pin goes through a two-flop synchroniser and every array control comes from a
register clocked by `clk`, so the arrays never see a glitch. Reset puts them in a
safe idle state (no word selected, no programming PMOS on, precharge off) and disarms
programming. A pulse blows exactly one fuse and lasts a counted number of clock
cycles.

### Pins

- `ui[3:0]` word address, `ui[4]` `sel` drives the word select (shared by all arrays).
- `ui[5]` `preset` precharges the sense amps, `ui[6]` `sense` enables them.
- `ui[7]` `prog`: a rising edge starts one pulse sequence, if armed.
- `uio[3:0]` the bit to read or blow, 0 to 8 (table above), 9 to 15 none.
- `uio[4]` `cfg`: register access. While it is high, `ui[7:0]` is written to register
  `uio[3:0]` (0 to 3 only) and `uo[7:0]` shows that register.
- `uio[7:5]` key, must be `101`, and register 3 must hold `A5`, or `prog` does nothing.
- `uo[0]` raw array output of the bit on `uio[3:0]`, `uo[1]` the same bit captured
  while `sense` is high, `uo[2]` busy, `uo[3]` done (pulse sequence over, waiting for
  `prog` to drop), `uo[6]` armed, `uo[7]` a programming pulse is on.

### Registers

| Address | Name | Meaning |
|---|---|---|
| 0 | M | pulse length mantissa, 1 to 255 (0 = no pulse); 1 after reset |
| 1 | R, E | `R` in bits 7:4: extra pulses after the first; `E` in bits 2:0: exponent 0 to 5; 2 after reset |
| 2 | G | gap mantissa between repeated pulses (0 = same as M) |
| 3 | ARM | write `A5` to arm, anything else disarms; 0 after reset |
| 8 | OUT | captured read, bits 7:0 |
| 9 | OUT | captured read, bit 8 |
| 10 | status | pulse on, busy, armed, key right, ARM right, state (2:0) |
| 11 | count | pulses applied since reset |
| 12 | id | `E2` |

A pulse lasts M x 10^E clock cycles. With a 10 MHz project clock that is 100 ns
steps: 100 ns is M=1 E=0, 300 ns M=3 E=0, 1 us M=1 E=1, 10 us M=1 E=2, 100 us M=1 E=3,
1 ms M=1 E=4 and 10 ms M=1 E=5. The short pulses come from the same clocked
counter, so the clock sets their resolution. A sequence is 1 + R pulses with gaps of
G x 10^E cycles.

## Expected behaviour

SPICE of the extracted layouts (macro wire resistance included, all power ports tied
to the tile straps, plus 12 ohm for the chip supply path), typical corner, 27 C,
3.3 V, fuse current: x1 7.0 mA, x1p5 9.2 mA, x2 10.3 mA, x3 11.0 mA, x5 11.9 mA.
The slow corner at 125 C and 3.0 V is about 3 mA lower. For comparison, the stock
array at 4.5 V gives 11.2 mA in the same simulation (typical, no supply path), and 4.5 V
blew fuses on the compiler author's test chip; 3.3 V did not. Whether the larger
arrays blow at 3.3 V is what the experiment finds out.

An intact fuse (about 200 ohm) reads 0. A blown fuse reads 1 when it is above roughly
13 kohm (the read trips between 4.8 kohm, ff -40 C, and 12.4 kohm, ss 125 C 3.0 V, in SPICE, plus mismatch).

## How to test

Use the demo board RP2040 with a 10 MHz project clock. `docs/efuse_experiment.py`
is a MicroPython script for the TT demo board firmware that runs the whole
experiment on one chip and logs one CSV row per action (format at the top of the
script). Give every chip a label so results from many chips can be pooled.

Fuses are one-time programmable: program each chip once.

Write a register: put the value on `ui`, then set `uio` to the address with `cfg`
(`0x10`) in one write, wait a few clocks, check the value on `uo`, then clear `uio`
and `ui`.

Read a bit:

1. Set `uio` to the bit number.
2. Set `preset`, then also `sense`, then clear `preset` (keep `sense`). Raise `sense`
   while `preset` is still on: that also precharges the bitline. Raising `sense`
   only after `preset` is off reads every fuse as intact at 125 C in SPICE.
3. Put the word address on `ui[3:0]` with `sel`, wait a few clocks, read `uo[1]`.
4. Clear `sense`, then `sel`.

Program a bit:

1. Write M, E (and R, G) for the pulse, then write `A5` to register 3.
2. Set `uio` to the bit number with the key: `uio = bit | 0xA0`. `uo[6]` goes high.
3. Put the word address on `ui[3:0]` with `sel`, wait a few clocks, then raise `prog`.
4. Wait for `uo[3]` (done), then clear `prog`, `sel` and `uio`. Register 11 counts
   the pulses that were applied.

The script reads every bit first (all should be 0), then programs words 0 to 13 of
every bit with 100 ns, 300 ns, 1 us, 10 us, 100 us, 1 ms and 10 ms pulses (two words
per width), up to three attempts each, reading before and after every attempt. Words
14 and 15 are left blank. It ends with a full read.

## External hardware

None. A current meter on the 3.3 V supply of the demo board is useful but not needed.

## Analog pin ua[0]: on-die VDD monitor

ua[0] carries VDD / 3 from a 60 kohm unsalicided-poly divider (three 20 kohm sections) placed next to the pad. The fuses on this tile program straight from VDD, so this shows how far the on-die supply at the arrays sags during a 10 mA programming pulse.

- The divider is fed through a tie-high cell, which adds a small, nearly constant offset (about 0.1 V at 55 uA). Read the change in ua[0] between idle and mid-pulse: delta VDD = 3 x delta ua[0].
- Use a high-impedance meter or scope probe. The divider output resistance is about 13 kohm, plus about 500 ohm of pad path.
- ua[0] never exceeds VDD / 3, so it is safe at any VIO.
- Credit: the divider-monitor idea follows barakhoffer's chargepump27 (Tiny Tapeout ttsky26e).

## Power-up safety

Every BIT_SEL and COL_PROG_N line is gated combinationally with `ena & rst_n`. These are inputs, so a random power-up state of the programming registers cannot pass current through a fuse while the project is not selected or is in reset.
