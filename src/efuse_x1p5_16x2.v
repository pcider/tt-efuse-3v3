// Blackbox for the hard macro made by gf180_efuse_compiler (./efuse.py 16 2 --nmos-w 15.25 --nmos-nf 3 --pmos-w 38.25 --pmos-nf 8, cells renamed with prefix x1p5_)
// The behavioural model for simulation is test/efuse_x1p5_16x2_model.v

`default_nettype none

/* verilator lint_off UNUSEDSIGNAL */
/* verilator lint_off UNDRIVEN */
(* blackbox *)
module efuse_x1p5_16x2 (
`ifdef USE_POWER_PINS
    inout wire VDD,
    inout wire VSS,
`endif
    input wire [15:0] BIT_SEL,
    input wire [1:0] COL_PROG_N,
    input wire PRESET_N,
    input wire SENSE,
    output wire [1:0] OUT
);
endmodule
/* verilator lint_on UNDRIVEN */
/* verilator lint_on UNUSEDSIGNAL */
