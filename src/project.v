/*
 * Copyright (c) 2026 cider
 * SPDX-License-Identifier: Apache-2.0
 *
 * eFuse experiment: a 16 word x 3 bit GF180MCU eFuse array (48 bits) from
 * the open gf180_efuse_compiler, driven straight from the pins.
 * All array controls come from registers clocked by clk, so they never glitch.
 *
 * ui_in[3:0]  word address
 * ui_in[4]    sel: drive the one-hot word select
 * ui_in[5]    preset: precharge the sense amps (PRESET_N low)
 * ui_in[6]    sense: enable the sense amps
 * ui_in[7]    prog: programming pulse (only when armed)
 * uio_in[2:0] bits to blow (1 = blow)
 * uio_in[7:3] arm key, must be 5'b10101 for prog to do anything
 * uo_out[2:0] raw OUT from the array
 * uo_out[5:3] OUT captured on each clk edge while sense is high
 * uo_out[6]   armed
 * uo_out[7]   a programming pulse is being applied
 */

`default_nettype none

module tt_um_efuse_experiment (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);

  localparam [4:0] ARM_KEY = 5'b10101;

  wire [3:0] addr = ui_in[3:0];
  wire sel = ui_in[4];
  wire preset = ui_in[5];
  wire sense = ui_in[6];
  wire prog = ui_in[7];
  wire [2:0] data = uio_in[2:0];
  wire armed = uio_in[7:3] == ARM_KEY;

  // programming excludes reading, and needs sel and the key
  wire prog_ok = prog & armed & sel & ~preset & ~sense;

  reg [15:0] bit_sel;
  reg [2:0] col_prog_n;
  reg preset_n;
  reg sense_r;
  reg prog_r;
  reg [2:0] rd;

  wire [2:0] efuse_out;

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      bit_sel <= 16'd0;
      col_prog_n <= 3'b111;
      preset_n <= 1'b1;
      sense_r <= 1'b0;
      prog_r <= 1'b0;
      rd <= 3'b000;
    end else begin
      bit_sel <= sel ? (16'd1 << addr) : 16'd0;
      col_prog_n <= prog_ok ? ~data : 3'b111;
      preset_n <= ~(preset & ~prog);
      sense_r <= sense & ~prog;
      prog_r <= prog_ok & (data != 3'b000);
      if (sense_r)
        rd <= efuse_out;
    end
  end

  efuse_array_16x3 u_efuse (
      .BIT_SEL(bit_sel),
      .COL_PROG_N(col_prog_n),
      .PRESET_N(preset_n),
      .SENSE(sense_r),
      .OUT(efuse_out)
  );

  assign uo_out = {prog_r, armed, rd, efuse_out};
  assign uio_out = 8'd0;
  assign uio_oe = 8'd0;

  wire _unused = &{ena, 1'b0};

endmodule
