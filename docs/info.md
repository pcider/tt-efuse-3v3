## How it works

This tile holds a 16 word x 3 bit (48 bit) one-time-programmable eFuse array,
made with the open [gf180_efuse_compiler](https://github.com/egorxe/gf180_efuse_compiler)
(basic `efuse_array` block, no digital wrapper). Each bit is a GF180MCU poly eFuse
(PLFUSE layer) with a select NMOS, and each column has a programming PMOS and a
sense amplifier.

The stock compiler sizes the array for a 5 V supply. Here the compiler was patched so
the transistor sizes are parameters, and the array was made with a 3x select NMOS
(3 x 30.5 = 91.5 um) and a 2x programming PMOS (8 x 38.25 = 306 um):
`./efuse.py 16 3 --nmos-nf 3 --pmos-nf 8`. The aim is to blow a fuse from the 3.3 V
tile supply. The macro is 109.56 x 118.90 um.

The macro has two VDD and two VSS ports (sense amps on one, programming PMOS and
select NMOS on the other), which are not joined inside the macro. The tile draws a
full-height VPWR or VGND strap over every one of them, so all of them reach the tile
supply through metal.

The pins drive the array almost directly. Every array control comes from a register
clocked by `clk`, so the array never sees a glitch, and reset puts it in a safe idle
state (no word selected, no programming PMOS on, precharge off).

Pins:

- `ui[3:0]` word address, `ui[4]` `sel` drives the one-hot word select.
- `ui[5]` `preset` precharges the sense amps, `ui[6]` `sense` enables them.
- `ui[7]` `prog`: a rising edge starts one programming pulse, if armed.
- `uio[1:0]` the bit (column) to blow, 0 to 2. 3 blows nothing.
- `uio[2]` `cfg`: writes `ui[3:0]` to the pulse width code.
- `uio[7:3]` arm key, must be `10101` or `prog` does nothing.
- `uo[2:0]` raw array output (the pulse width code while `cfg` is high).
- `uo[5:3]` array output captured while `sense` is high.
- `uo[6]` the key is right, `uo[7]` a programming pulse is being applied.

Pulse width code n: 0 means the pulse lasts as long as `prog` is held, 1 to 15 means
2^(n-1) clock cycles (1 us to 16 ms at 1 MHz). After reset the code is 7, 64 cycles.
Each pulse blows exactly one fuse. The word select must already be driven when `prog`
rises, it is held until after the pulse, and dropping the key ends a pulse at once.

## Expected behaviour

SPICE of the extracted layout with wire resistance gives about 11.5 mA per fuse at
3.3 V (typical, 27 C) and 9.5 mA at 3.0 V (slow corner). The stock 5 V macro at
4.5 V gives 11.2 mA and 9.5 mA in the same simulation, and 4.5 V blew fuses on the
compiler author's test chip. Programming at 3.3 V is still unproven in silicon: that
is the experiment.

An intact fuse (about 200 ohm) reads 0. A blown fuse reads 1 if it is above about
12 kohm (worst corner in SPICE; 7 kohm at typical).

## How to test

Use the demo board RP2040/RP2350 with a 1 MHz project clock.

Read a word (this order matters, the bitline is only precharged while both `preset`
and `sense` are high; raising `sense` only after `preset` is released fails hot in
SPICE):

1. Set `preset`, then also set `sense`, one clock each.
2. Clear `preset`, keep `sense`.
3. Put the address on `ui[3:0]` and set `sel`. After 2 or 3 clocks read `uo[5:3]`.
4. Clear `sense`, then `sel`.

Program one bit:

1. Optional: set the pulse width with `cfg` high and the code on `ui[3:0]`
   (read back on `uo[3:0]`), then clear `cfg`.
2. Put the bit number on `uio[1:0]` and `10101` on `uio[7:3]`. `uo[6]` goes high.
3. Put the address on `ui[3:0]`, set `sel`, wait one clock, then raise `prog`.
4. `uo[7]` is high during the pulse. When it falls, clear `prog`, `sel` and the key.

A fresh chip reads 0 in all 16 words. Program one bit with the default 64 us pulse
and read it back. If it still reads 0, try longer pulses (codes 8 to 15) on the same
bit. Note the supply current if you can measure it.

## External hardware

None.
