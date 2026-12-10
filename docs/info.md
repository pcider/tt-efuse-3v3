## How it works

This tile holds a 16 word x 3 bit (48 bit) one-time-programmable eFuse array,
made with the open [gf180_efuse_compiler](https://github.com/egorxe/gf180_efuse_compiler)
(`./efuse.py 16 3`, basic `efuse_array` block, no digital wrapper). Each bit is a
GF180MCU poly eFuse (PLFUSE layer) with a 30.5 um wide select NMOS. Each column has
a large programming PMOS and a sense amplifier. The macro is 44.48 x 118.90 um.

The pins drive the array almost directly. Every control signal is registered on
`clk`, so the array never sees a glitch, and reset puts it in a safe idle state
(no word selected, no programming PMOS on).

- `ui[3:0]` word address, `ui[4]` select the word.
- Read: set `preset` (`ui[5]`) for a few cycles, clear it, set `sense` (`ui[6]`),
  then select the word. `uo[2:0]` shows the raw array output and `uo[5:3]` the value
  captured while `sense` is high. A blown fuse reads 1.
- Program: put the bits to blow on `uio[2:0]`, the key `10101` on `uio[7:3]`, select
  the word, then hold `prog` (`ui[7]`) for at least 50 us. `uo[6]` shows the key is
  right and `uo[7]` that a programming pulse is applied.

## Important limitation

The compiler targets a 5 V supply: about 12 mA per fuse for 10 us or more. On the
designer's test chip, fuses programmed at 5 V (and at 4.5 V) but not at 3.3 V.
Tiny Tapeout GF180 digital tiles run at 3.3 V, so on a normal TT chip this design
is expected to read (all zeros) but not to program. It is a flow and read-path
experiment unless the chip can be run with a core supply of about 5 V.

## How to test

Drive the pins from the demo board RP2040/RP2350 with a 1 MHz project clock.
Read all 16 words: all should be 0 on a fresh chip. Then try to program one bit with
a long pulse (for example 100 us to 1 ms) and read it back.

## External hardware

None.
