// Blackbox for the hard macro made by gf180_efuse_compiler (./efuse.py 16 3)
// The behavioural model for simulation is test/efuse_array_16x3_model.v

`default_nettype none

/* verilator lint_off UNUSEDSIGNAL */
/* verilator lint_off UNDRIVEN */
(* blackbox *)
module efuse_array_16x3 (
`ifdef USE_POWER_PINS
    inout wire VDD,
    inout wire VSS,
`endif
    input wire [15:0] BIT_SEL,
    input wire [2:0] COL_PROG_N,
    input wire PRESET_N,
    input wire SENSE,
    output wire [2:0] OUT
);
endmodule
/* verilator lint_on UNDRIVEN */
/* verilator lint_on UNUSEDSIGNAL */
