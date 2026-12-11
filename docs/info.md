## Selecting this project safely

**Read this before selecting the project on a demo board.** Tiny Tapeout GF180 tiles are
power-gated: selecting this project powers it up with random register states and
`ena` = 1, while `rst_n` is whatever the board drives (released, so high, by default).
Fuse drive is gated only by `ena & rst_n`, so a selection with `rst_n` high lets the
random registers drive fuses until the first reset. `BIT_SEL` (16 lines) and
`COL_PROG_N` (9 lines) are plain registers, so several fuses can be driven at once. The
gating protects only while `rst_n` is held low or the project is unselected.

Always select it in this order:

1. Deselect any project. Set `ui` and `uio` to all zeros: never select this project
   with fuse-command inputs set.
2. Hold `rst_n` low.
3. Select the project.
4. Start the 10 MHz clock and wait at least 1 ms.
5. Release `rst_n`.

With the demo board SDK ([tt-micropython-firmware](https://github.com/TinyTapeout/tt-micropython-firmware)),
as `docs/efuse_experiment.py` does:

```python
tt = DemoBoard.get()
tt.shuttle.disable()                # nothing selected
tt.mode = RPMode.ASIC_RP_CONTROL    # before reset: a mode change releases rst_n
tt.ui_in.value = 0
tt.reset_project(True)              # rst_n low
tt.apply_configs = False            # keep config.ini out of the selection
tt.shuttle.tt_um_pcider_efuse_variants.enable()
tt.apply_configs = True
tt.uio_oe_pico.value = 0xff
tt.uio_in.value = 0
tt.clock_project_PWM(10_000_000)
time.sleep_ms(1)
tt.reset_project(False)
```

`enable()` does not hold reset. After selecting, it applies `config.ini`: it can set
`ui_in`, stop and restart the clock and, the first time a project is loaded, pulse reset
and leave it released. `apply_configs = False` skips that, so `rst_n` stays low through
the selection (`rst_n` is its own RP2350 GPIO, apart from the mux control lines). Do not
make this project the `default_project` in `config.ini`: the board would select it at
boot before reset is asserted.

## How it works

### The question

GF180MCU has a poly eFuse (PLFUSE layer). The open
[gf180_efuse_compiler](https://github.com/egorxe/gf180_efuse_compiler) builds arrays of
it for a 5 V supply. On one wafer.space Run 1 chip, its fuses programmed at 5 V and 4.5 V
but not at 3.3 V
([issue #1](https://github.com/egorxe/gf180_efuse_compiler/issues/1)). A Tiny Tapeout
GF180 tile only has 3.3 V. This tile asks: **does 3.3 V blow a GF180 eFuse if the
programming path (select NMOS and programming PMOS) is wide enough to pass more current?**

The tile holds five one-time-programmable arrays that differ only in transistor size,
from the stock size (the control) up to five times the stock select NMOS. Each chip
gives a yes or no per size and per pulse width, and the results of many chips can be
pooled.

### The five arrays

The arrays come from the compiler's synchronous `efuse_array` block, with a patch that
makes the select NMOS and programming PMOS sizes parameters
(`--nmos-w --nmos-nf --pmos-w --pmos-nf`). The patch is on the `1x1-3x` branch of this
repository (`macros/gf180_efuse_compiler-3v3.patch`); this tile used the same patch with
a VSS stripe pitch of 15.25 um.

| Bits (`uio[3:0]`) | Block | Select NMOS | Programming PMOS | Words x bits | Macro size (um) | Position (um, lower left) |
|---|---|---|---|---|---|---|
| 0 | x1 (stock, control) | 30.5 um | 153 um | 16 x 1 | 44.5 x 40.1 | 253.0, 207.8 (top row) |
| 1, 2 | x1p5 | 45.75 um | 306 um | 16 x 2 | 63.8 x 79.5 | 111.8, 113.7 (middle row) |
| 3, 4 | x2 | 61 um (2 x 30.5) | 306 um | 16 x 2 | 79.1 x 79.5 | 222.5, 113.7 (middle row) |
| 5, 6 | x3 | 91.5 um (3 x 30.5) | 306 um | 16 x 2 | 109.6 x 79.5 | 192.1, 19.6 (bottom row) |
| 7, 8 | x5 | 152.5 um (5 x 30.5) | 459 um | 16 x 2 | 174.6 x 79.5 | 5.0, 19.6 (bottom row) |

All select NMOS have L = 0.6 um and all programming PMOS L = 0.5 um, 6 V devices
(`nfet_06v0`, `pfet_06v0`) as in the stock array.
144 bits in all: 16 for the control and 32 for each larger size. The die is
346.64 x 325.36 um (1x2 analog tile). The `ua[0]` divider sits at (312.1, 19.6), next to
the `ua[0]` pin on the bottom edge.

Each array has two VDD and two VSS ports (sense amplifiers on one pair, programming PMOS
and select NMOS on the other) that are not joined inside the array. The tile runs a
full-height VPWR or VGND strap over every port, so all of them reach the tile supply
through metal. The fuses program straight from the 3.3 V tile supply: there is no pump.

### Controller

- Every input goes through a two-flop synchroniser, and every array control comes from a
  register clocked by `clk`, so the arrays never see a glitch.
- Fuse drive is gated with `ena & rst_n`: every BIT_SEL line is ANDed with it and every
  COL_PROG_N line is ORed with its inverse, combinationally. While the project is not
  selected or is in reset, no fuse can see programming current, whatever state the
  registers power up in. Selecting the tile powers it up with random registers, so this
  holds only if `rst_n` is already low when it is selected (see Selecting this project
  safely).
- A programming sequence blows one bit of one word. Its pulse lasts a counted number of
  clock cycles: `M x 10^E`, then `R` more pulses, each after a gap of `G x 10^E` cycles.
- Programming needs three things at once: the key `101` on `uio[7:5]`, `A5` in register 3,
  and a new rising edge on `prog`.

## How to test

### Pinout

| Pin | Normal mode (`cfg` = 0) | Register mode (`cfg` = 1) |
|---|---|---|
| `ui[3:0]` | word address 0 to 15 | data bits 3:0 |
| `ui[4]` | `sel`: drive the word select | data bit 4 |
| `ui[5]` | `preset`: precharge the sense amplifiers | data bit 5 |
| `ui[6]` | `sense`: enable the sense amplifiers | data bit 6 |
| `ui[7]` | `prog`: a rising edge starts a sequence, if armed | data bit 7 |
| `uio[3:0]` | bit 0 to 8 (table above); 9 to 15 select no bit | register address |
| `uio[4]` | `cfg` = 0 | `cfg` = 1 |
| `uio[7:5]` | key, must be `101` to program | (ignored) |
| `uo[0]` | raw array output of the bit on `uio[3:0]` | register bit 0 |
| `uo[1]` | that bit as captured while `sense` was high | register bit 1 |
| `uo[2]` | busy: a sequence is running or `prog` is still high after it | register bit 2 |
| `uo[3]` | done: the sequence is over, waiting for `prog` to drop | register bit 3 |
| `uo[5:4]` | 0 | register bits 5:4 |
| `uo[6]` | armed (key right and register 3 = `A5`) | register bit 6 |
| `uo[7]` | a programming pulse is on (use it as a scope trigger) | register bit 7 |
| `ua[0]` | VDD / 3 monitor (see below) | |

All `uio` pins are inputs. Use a 10 MHz project clock; the pulse table below assumes it.

### Registers

While `cfg` is high and no sequence runs, `ui[7:0]` is written every clock to register
`uio[3:0]` if that is 0 to 3, and `uo[7:0]` shows register `uio[3:0]`. Registers 0 to 3 therefore show what was
just written; registers 8 to 12 are read-only (hold `ui` at 0 while reading them).

| Address | Name | Meaning | After reset |
|---|---|---|---|
| 0 | M | pulse mantissa, 1 to 255; 0 means no pulse | 1 |
| 1 | R, E | bits 7:4 `R`, extra pulses after the first; bits 2:0 `E`, exponent 0 to 5 (6 and 7 read as 5) | R = 0, E = 2 |
| 2 | G | gap mantissa between repeated pulses; 0 means the same as M | 0 |
| 3 | ARM | `A5` arms; anything else disarms | 0 |
| 8 | OUT | captured read, bits 7:0 | 0 |
| 9 | OUT | captured read, bit 8 in bit 0 | 0 |
| 10 | status | bit 7 pulse on, 6 busy, 5 armed, 4 key right, 3 ARM = `A5`, 2:0 state | |
| 11 | count | pulses applied since reset (wraps at 256) | 0 |
| 12 | id | `E2` | |

State codes: 0 idle, 1 pulse, 2 gap, 3 hold, 4 done.

### Pulse widths at 10 MHz

| Width | M | E (register 1) |
|---|---|---|
| 100 ns | 1 | 0 |
| 300 ns | 3 | 0 |
| 1 us | 1 | 1 |
| 10 us (reset default) | 1 | 2 |
| 100 us | 1 | 3 |
| 1 ms | 1 | 4 |
| 10 ms | 1 | 5 |

The longest pulse is 255 x 10^5 cycles (2.55 s at 10 MHz). Short pulses come from the
same counter, so the clock sets their resolution.

### Write a register

1. Put the value on `ui`.
2. Set `uio` to the address with `cfg` (`0x10 | addr`) in one write.
3. Wait a few clocks; `uo` shows the value.
4. Clear `uio` first, then `ui`.

### Read a bit

One read captures all 9 bits of a word into registers 8 and 9.

1. Set `uio` to the bit number (key bits 0).
2. Set `preset`. Then also set `sense`. Then clear `preset` (keep `sense`).
3. Put the word address on `ui[3:0]` with `sel`, wait a few clocks, read `uo[1]`
   (or registers 8 and 9 afterwards).
4. Clear `sense`, then `sel`.

Raise `sense` while `preset` is still on: that also precharges the bitline. In SPICE of
the extracted arrays, raising `sense` only after `preset` is off reads every fuse as
intact at 125 C.

An intact fuse (about 200 ohm) reads 0. A blown fuse reads 1 only above the read trip
resistance (simulated, 1 us sense window, sense raised during preset):

| Corner | x1 | x1p5 | x2 | x3 | x5 |
|---|---|---|---|---|---|
| typical 27 C | 7.3 k | 7.3 k | 7.3 k | 7.3 k | 7.4 k |
| ff -40 C | 5.1 k | 5.1 k | 5.1 k | 5.1 k | 5.1 k |
| ss -40 C | 6.9 k | 7.0 k | 7.0 k | 7.0 k | 7.0 k |
| ff 125 C | 7.0 k | 7.1 k | 7.1 k | 7.1 k | 7.1 k |
| ss 125 C | 11.1 k | 11.2 k | 11.2 k | 11.2 k | 11.2 k |

Mismatch adds about 0.5 kohm (one sigma, typical corner, Monte Carlo). A fuse that is
damaged but still below the trip resistance reads 0; this design has no margin read.

### Program a bit

1. Write M, E (and R, G if wanted), then write `A5` to register 3.
2. Set `uio = bit | 0xA0` (bit number plus key `101`). `uo[6]` goes high.
3. Put the word address on `ui[3:0]` with `sel`. Wait a few clocks, then raise `prog`.
4. Wait for `uo[3]` (done). Clear `prog`, then `sel` and `uio`.
5. Write anything other than `A5` to register 3 to disarm. Register 11 counts the pulses
   applied.

A sequence starts only if, in the same clock: the controller is idle, `prog` has a new
rising edge, the key and register 3 are right, `sel` is high and the word select has
already been on for that word for a clock, `preset`, `sense` and `cfg` are low, the bit
is 0 to 8 and M is not 0. Otherwise nothing happens. The pulse starts about three clocks
after the `prog` edge at the pin (synchroniser).

To stop a pulse early, clear any key bit or raise `cfg`: the pulse ends within a few
clocks. Dropping `prog` does not stop a pulse. Pulling `rst_n` low cuts all fuse drive
at once.

### Safety

- **Power-up:** fuse drive is gated with `ena & rst_n` (see Controller). That protects
  only while the project is unselected or `rst_n` is held low. Selecting the tile powers
  it up with random registers, so a selection with `rst_n` high can drive fuses, several
  at once, until reset. Hold `rst_n` low before selecting (see Selecting this project
  safely).
- **Idle inputs before releasing reset.** Set `ui` and `uio` to 0, then release `rst_n`.
  The controller does not latch a command across reset: reset clears the synchronisers,
  the `prog` edge detector and register 3 (disarmed). A `prog` held high through reset is
  seen as one edge just after reset, while still disarmed, so it does nothing; a new edge
  is needed. But register writes are live from the first clock after reset, so a
  leftover `cfg` with `A5` on `ui` and address 3 would arm the tile. Start from all zeros.
- **Reading never programs.** Outside a programming sequence every COL_PROG_N line is
  held high (all programming PMOS off). A sequence cannot start while `preset`, `sense`
  or `cfg` is high, and `preset` and `sense` are ignored while a sequence runs.
- **One bit at a time.** At most one COL_PROG_N line is low, and the word select cannot
  change during a pulse (both checked on every clock in the cocotb tests).
- Fuses are one-time programmable. Program each chip once.

### Bench procedure

Equipment: the TT demo board (RP2350, tt-micropython-firmware), optionally a scope on
`ua[0]` triggered on `uo[7]`, and a current meter on the 3.3 V supply.

1. Give the chip a label and write it on the board or carrier. Note the shuttle
   (TTGF26G), the date, the ambient temperature and the 3.3 V rail measured at the board.
2. Copy `docs/efuse_experiment.py` to the board.
3. From the REPL: `import efuse_experiment; efuse_experiment.run('your-label')`.
   The script deselects any project, sets all inputs to 0, holds reset, selects the
   project, starts a 10 MHz clock, then releases reset and checks the design id (`E2`).
4. It reads all 144 bits (all should be 0), then programs words 0 to 13 of every bit,
   one width per word, shortest first. Each fuse gets up to three attempts at its width,
   with a read before and after each; it stops at the first read of 1. Words 14 and 15
   stay blank. It ends with a full read.

   | Words | 0, 7 | 1, 8 | 2, 9 | 3, 10 | 4, 11 | 5, 12 | 6, 13 |
   |---|---|---|---|---|---|---|---|
   | Pulse | 100 ns | 300 ns | 1 us | 10 us | 100 us | 1 ms | 10 ms |

5. Copy `efuse_<label>.csv` off the board. If you measure `ua[0]`, add rows to a second
   file (format below).
6. Please share both files in an issue on this project's repository, so dies can be
   compared.

The cocotb test `test_micropython_script` runs this same script against the RTL and the
gate-level netlist.

### Results log (written by the script)

One row per action, header first:

```
chip,board,design,action,block,nmos_um,pmos_um,bit,word,clk_hz,pulse_ns,pulses,attempt,before,after,margin,ms
```

| Column | Meaning |
|---|---|
| chip | your label |
| board | RP2350 unique id of the demo board |
| design | design id register, `e2` |
| action | `blank` (first read), `program`, or `final` (last read) |
| block, nmos_um, pmos_um | array name and transistor widths |
| bit, word | bit 0 to 8, word 0 to 15 |
| clk_hz | project clock |
| pulse_ns | pulse width, 0 for reads |
| pulses | pulses applied in this action, from the pulse counter |
| attempt | 1, 2 or 3 on the same fuse at the same width |
| before, after | read just before and just after (0 intact, 1 blown) |
| margin | always `NA` (no margin read in this design) |
| ms | milliseconds since the run started |

When comparing dies, count first-attempt blows separately from second and third
attempts, and check that every `blank` row and every word 14 and 15 in the `final` rows
reads 0.

### Bench log (by hand, optional)

```
chip,date,shuttle,vdd_board_v,ambient_c,block,bit,word,pulse_ns,ua0_idle_v,ua0_pulse_v,idd_pulse_ma,notes
```

One row per scope or meter observation. `ua0_pulse_v` is the level in the middle of the
pulse; `idd_pulse_ma` is the extra supply current during the pulse, if measured.

### Analog pin ua[0]: on-die VDD monitor

`ua[0]` carries VDD / 3 from a 60 kohm unsalicided poly divider (three 20 kohm sections)
next to the pad. The fuses program straight from VDD, so this shows how much the on-die
supply sags during a programming pulse.

- The divider is fed through a tie-high cell, which adds a small, nearly constant drop
  (about 0.1 V at 55 uA). Expect about 1.05 to 1.10 V at idle. Read the change between
  idle and mid-pulse: delta VDD is about 3 x delta `ua[0]`.
- Expect `ua[0]` to drop by about 10 to 20 mV during a 10 mA pulse.
- Use a scope (the 1 ms and 10 ms pulses are easy to see), triggered on `uo[7]`. The
  output resistance is about 13 kohm plus about 500 ohm of pad path, so use a
  high-impedance probe (a 1 Mohm probe reads about 1 % low).
- `ua[0]` never exceeds VDD / 3, so it is safe at any VIO.

## Expected results (simulation, not measurement)

Everything in this section is simulation. Nothing here has been measured on silicon.

### Programming current

SPICE of the extracted arrays (macro wire resistance included, all power ports tied to
the tile straps, plus 12 ohm for the chip supply path), fuse 200 ohm:

| Block | typical 27 C 3.3 V | ss 125 C 3.0 V |
|---|---|---|
| x1 | 7.0 mA | 4.1 mA |
| x1p5 | 9.2 mA | 5.9 mA |
| x2 | 10.3 mA | 7.2 mA |
| x3 | 11.0 mA | 8.2 mA |
| x5 | 11.9 mA | 9.5 mA |

For comparison, the stock array at 4.5 V (the lowest voltage known to blow fuses) gives
11.2 mA in the same simulation (typical, no supply path).

### Blow probability at 1 ms

A compact electro-thermal model of the fuse link (Joule heating, conduction to the heads
and substrate, silicide electromigration damage) was driven by a load-line fit of each
programming path, including an estimated chip supply path. Its unknown physical
parameters were sampled over literature and geometry ranges; 300 samples were kept, each
calibrated to the one silicon data point (stock array: 7.4 mA did not blow, 11.8 mA did;
the pulse width of that test is unknown and was sampled from 10 us to 10 ms). P(blow) is
the share of those samples in which the fuse blows. It shows the model's uncertainty; it
is not a yield.

| Size | Cold current, typical 27 C | typical 27 C | typical -40 C | typical 125 C | ss 3.0 V -40 C | ss 3.0 V 125 C | ff 3.6 V -40 C |
|---|---|---|---|---|---|---|---|
| x1 | 7.1 mA | 6 % | 19 % | 1 % | 0 % | 0 % | 88 % |
| x2 | 10.7 mA | 83 % | 89 % | 74 % | 25 % | 9 % | 100 % |
| x3 | 11.7 mA | 96 % | 96 % | 89 % | 45 % | 23 % | 100 % |
| x5 | 12.4 mA | 98 % | 98 % | 97 % | 59 % | 42 % | 100 % |

Typical corner, 27 C, by pulse width:

| Size | 100 ns | 300 ns | 1 us | 10 us | 100 us | 1 ms | 10 ms |
|---|---|---|---|---|---|---|---|
| x1 | 0 % | 0 % | 0 % | 0 % | 0.3 % | 6 % | 12 % |
| x2 | 9 % | 59 % | 77 % | 78 % | 80 % | 83 % | 84 % |
| x3 | 17 % | 77 % | 93 % | 94 % | 95 % | 96 % | 97 % |
| x5 | 24 % | 86 % | 97 % | 97 % | 97 % | 98 % | 98 % |

The model puts the blow threshold for a 1 ms pulse at 8.9 / 10.4 / 11.6 mA of cold
current (10 / 50 / 90 % of samples). For x2 and larger, pulses longer than about 1 us
help little; 100 ns is too short for most samples.

Notes on the model:

- Its sizes are schematic-level: x1 with a 153 um PMOS and x2 to x5 with a 306 um PMOS.
  x1p5 was not modelled; the tile's x5 has a 459 um PMOS.
- Its currents are 0.1 to 0.7 mA above the extracted currents in the table above, so the
  real probabilities may be lower.
- The expected pattern, if the model is right: x1 mostly fails, x2 and larger mostly
  blow at typical silicon, and slow silicon at high temperature is marginal for all sizes.

## Limitations and open questions

- The model rests on one silicon data point from one chip, with an unknown pulse width.
  The measurements from this tile are the real result.
- There is no margin read and no resistance measurement. A partly blown fuse below the
  read trip resistance (about 5 to 11 kohm) reads 0, the same as an intact fuse.
- Long-term stability of blown fuses is not tested.
- The supply path resistance (package, chip grid, tile power switch) is estimated, not
  measured; `ua[0]` is the only on-die check.
- `ua[0]` sees the supply at the bottom-right corner of the tile, not inside each array,
  and the scope measures it against board ground, so ground bounce on the tile also
  shows in the delta. The tie-cell drop is estimated.
- The die's process corner is unknown, so a pass or fail on one chip cannot be placed on
  the model's corner axis without more chips.
- Reads are only done at the tile supply (3.3 V nominal).

## Build

LibreLane build of `src/` with the five macros and the divider (custom GDS): route DRC 0,
Magic DRC 0, LVS 0 (the divider is a black box in tile LVS and was LVS-checked on its
own), antenna 0. Tiny Tapeout precheck 13 of 13, including the analog pin check. cocotb
tests 8 of 8 on RTL and on the gate-level netlist, against behavioural models of the
arrays. Setup slack against a 20 ns clock: +7.1 ns typical, -5.0 ns at ss 125 C 3.0 V,
so the design has ample margin at 10 MHz.

## External hardware

None required. Optional: a scope on `ua[0]` (trigger on `uo[7]`) and a current meter on
the 3.3 V supply.

## Credits

- The eFuse arrays are generated by a patched
  [gf180_efuse_compiler](https://github.com/egorxe/gf180_efuse_compiler) by egorxe
  (Apache-2.0). Its issue #1 is the silicon data point the model is calibrated to.
- The `ua[0]` divider monitor follows the idea in barakhoffer's chargepump27 (Tiny
  Tapeout ttsky26e).
- The Tiny Tapeout team: the GF180 shuttle, the analog tile template, the tools and the
  demo board firmware.
- The open GF180MCU PDK.
