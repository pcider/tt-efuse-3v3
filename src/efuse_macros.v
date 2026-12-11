// Blackboxes for the hard macros made by the patched gf180_efuse_compiler
// The behavioural models for simulation are in test/efuse_models.v

`default_nettype none

/* verilator lint_off UNUSEDSIGNAL */
/* verilator lint_off UNDRIVEN */
(* blackbox *)
module efuse_x1_16x1 (
`ifdef USE_POWER_PINS
    inout wire VDD,
    inout wire VSS,
`endif
    input wire [15:0] BIT_SEL,
    input wire COL_PROG_N,
    input wire PRESET_N,
    input wire SENSE,
    output wire OUT
);
endmodule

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

(* blackbox *)
module efuse_x2_16x2 (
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

(* blackbox *)
module efuse_x3_16x2 (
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

(* blackbox *)
module efuse_x5_16x2 (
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
