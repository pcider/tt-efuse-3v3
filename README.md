![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg) ![](../../workflows/fpga/badge.svg)

# GF180 eFuse at 3.3 V: five select sizes

A [Tiny Tapeout](https://tinytapeout.com) GF180MCU tile (1x2, analog template) for the
TTGF26G shuttle. It asks whether a GF180 poly eFuse blows from the 3.3 V tile supply if
the programming path is wide enough.

The open [gf180_efuse_compiler](https://github.com/egorxe/gf180_efuse_compiler) sizes its
arrays for 5 V; on one chip its fuses programmed at 4.5 V and 5 V but not at 3.3 V
([issue #1](https://github.com/egorxe/gf180_efuse_compiler/issues/1)). This tile holds
five arrays from a patched compiler with the select NMOS at 1x (stock, the control),
1.5x, 2x, 3x and 5x the stock width, 144 bits in all. A controller pulses one fuse at a
time for 100 ns to 10 ms, reads every bit back, and `ua[0]` shows VDD / 3 so the supply
sag during a pulse can be measured.

Simulation predicts that the stock size mostly fails at 3.3 V and that 2x and larger
mostly blow on typical silicon. That is a model calibrated on one silicon data point;
the measurements from this tile are the result.

## Documentation

[docs/info.md](docs/info.md) is the datasheet:

- the experiment, the five arrays and their positions;
- pinout, registers, read and program sequences, pulse widths;
- safety notes (power-up gating, reset, reads never program);
- the bench procedure and the CSV formats for results;
- expected results from simulation, clearly labelled;
- the `ua[0]` VDD monitor;
- limitations, open questions and credits.

## Results wanted

If you have a TTGF26G chip, run `docs/efuse_experiment.py` on the demo board (see the
bench procedure in the datasheet) and share the CSV in an issue on this repository.
Results from many dies, sizes and pulse widths are what this experiment is for.

## Repository layout

| Path | Contents |
|---|---|
| `src/project.v` | controller (`tt_um_pcider_efuse_variants`) |
| `src/efuse_macros.v`, `src/pcider_pump_vmon.v` | black boxes for the hard macros |
| `src/config.json`, `src/pdn_cfg.tcl` | LibreLane placement and power straps |
| `macros/` | GDS, LEF and SPICE of the five arrays; GDS and LEF of the divider |
| `gds/`, `lef/`, `gl/` | the hardened tile (custom GDS package) |
| `test/` | cocotb tests, behavioural array models |
| `docs/efuse_experiment.py` | MicroPython bench script for the demo board |

This is a custom GDS project: `gds/`, `lef/` and `gl/` come from one local LibreLane build
of `src/` with the macros from `macros/`. The gds action only packages and prechecks them.
After any change to `src/` or `macros/`, rebuild locally and copy the three files back.

Build status: route DRC 0, Magic DRC 0, LVS 0, antenna 0; Tiny Tapeout precheck 13 of 13
including the analog pin check; cocotb tests 8 of 8 on RTL and gate level.

## Credits

- [gf180_efuse_compiler](https://github.com/egorxe/gf180_efuse_compiler) by egorxe
  (Apache-2.0), which generates the arrays (patched for transistor sizes).
- barakhoffer's chargepump27 (Tiny Tapeout ttsky26e), for the divider-monitor idea
  behind `ua[0]`.
- The Tiny Tapeout team, for the shuttle, templates, tools and demo board firmware.

## License

Apache-2.0, see [LICENSE](LICENSE).
