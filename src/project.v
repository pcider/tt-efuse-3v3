/*
 * Copyright (c) 2026 cider
 * SPDX-License-Identifier: Apache-2.0
 *
 * eFuse experiment, two select sizes, from the open gf180_efuse_compiler:
 * block A is a 16 word x 3 bit GF180MCU eFuse array (48 bits) with a 3x select
 * NMOS (91.5 um), block B a 16 word x 2 bit array (32 bits) with a 2x select NMOS
 * (61 um), both with a 306 um programming PMOS, sized so a fuse might be blown
 * from the 3.3 V tile supply. Every input passes a 2-flop synchroniser and every
 * array control comes from a register clocked by clk, so the arrays never see a
 * glitch and no decision is taken on a half-sampled input.
 *
 * ui_in[3:0]  word address (also the pulse code written with cfg)
 * ui_in[4]    sel: drive the one-hot word select of the chosen block
 * ui_in[5]    preset: precharge the chosen block's sense amps (PRESET_N low)
 * ui_in[6]    sense: enable the chosen block's sense amps
 * ui_in[7]    prog: a rising edge starts one programming pulse (only when armed)
 * uio_in[1:0] bit (column) to blow: 0-2 in block A, 0-1 in block B; others blow nothing
 * uio_in[2]   cfg: write ui_in[3:0] to the pulse code, and show the code on uo_out[3:0]
 * uio_in[3]   block: 0 = A (3x select, 48 bits), 1 = B (2x select, 32 bits)
 * uio_in[7:4] arm key, must be 4'b1010 for prog to do anything
 * uo_out[2:0] raw OUT of the chosen block, bit 2 is 0 for B (pulse code while cfg is high)
 * uo_out[5:3] OUT of the chosen block captured on each clk edge while sense is high
 * uo_out[6]   armed
 * uo_out[7]   a programming pulse is being applied
 *
 * Pulse code n: 2^(n-1) clk cycles for n = 1-15 (1 us to 16 ms at 1 MHz), 1 cycle
 * for n = 0, 7 (64 cycles) after reset. A pulse is always counted in clk cycles and
 * a COL_PROG_N bit is only low while the pulse state is active. Exactly one fuse is
 * programmed per pulse. The word select is driven at least one clock before the
 * pulse and held until one clock after it, and dropping the key ends a pulse.
 */

`default_nettype none

module tt_um_pcider_efuse_experiment (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);

  localparam [3:0] ARM_KEY = 4'b1010;
  localparam [1:0] IDLE = 2'd0, PULSE = 2'd1, HOLD = 2'd2, DONE = 2'd3;

  reg [7:0] ui_m, ui_s, uio_m, uio_s;

  wire [3:0] addr = ui_s[3:0];
  wire sel = ui_s[4];
  wire preset = ui_s[5];
  wire sense = ui_s[6];
  wire prog = ui_s[7];
  wire [1:0] col = uio_s[1:0];
  wire cfg = uio_s[2];
  wire blk = uio_s[3];
  wire armed = uio_s[7:4] == ARM_KEY;

  reg [15:0] bit_sel_a, bit_sel_b;
  reg [2:0] col_prog_n_a;
  reg [1:0] col_prog_n_b;
  reg preset_n_a, preset_n_b;
  reg sense_a, sense_b;
  reg [2:0] rd;
  reg [3:0] width;
  reg [1:0] state;
  reg [14:0] cnt;
  reg prog_q;

  wire [2:0] out_a;
  wire [1:0] out_b;
  wire [15:0] onehot = 16'd1 << addr;
  wire idle = state == IDLE;
  wire col_ok = blk ? !col[1] : col != 2'd3;
  wire [15:0] bit_sel = blk ? bit_sel_b : bit_sel_a;

  // a pulse needs the key, a new prog edge, no read and no cfg, a valid bit of the
  // chosen block, and that block's word select already driven for this word
  wire start = idle && prog && !prog_q && armed && sel && !preset && !sense && !cfg && col_ok
      && bit_sel == onehot;
  wire [3:0] wexp = width == 4'd0 ? 4'd0 : width - 4'd1;
  wire last = cnt == (15'd1 << wexp) - 15'd1;

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      ui_m <= 8'd0;
      ui_s <= 8'd0;
      uio_m <= 8'd0;
      uio_s <= 8'd0;
      bit_sel_a <= 16'd0;
      bit_sel_b <= 16'd0;
      col_prog_n_a <= 3'b111;
      col_prog_n_b <= 2'b11;
      preset_n_a <= 1'b1;
      preset_n_b <= 1'b1;
      sense_a <= 1'b0;
      sense_b <= 1'b0;
      rd <= 3'b000;
      width <= 4'd7;
      state <= IDLE;
      cnt <= 15'd0;
      prog_q <= 1'b0;
    end else begin
      ui_m <= ui_in;
      ui_s <= ui_m;
      uio_m <= uio_in;
      uio_s <= uio_m;
      prog_q <= prog;
      preset_n_a <= ~(preset & ~prog & idle & ~blk);
      preset_n_b <= ~(preset & ~prog & idle & blk);
      sense_a <= sense & ~prog & idle & ~blk;
      sense_b <= sense & ~prog & idle & blk;
      if (sense_a)
        rd <= out_a;
      else if (sense_b)
        rd <= {1'b0, out_b};
      if (cfg && !prog && idle)
        width <= addr;
      col_prog_n_a <= 3'b111;
      col_prog_n_b <= 2'b11;
      case (state)
        IDLE: begin
          bit_sel_a <= sel && !blk ? onehot : 16'd0;
          bit_sel_b <= sel && blk ? onehot : 16'd0;
          if (start) begin
            state <= PULSE;
            cnt <= 15'd0;
            if (blk)
              col_prog_n_b <= ~(2'b01 << col[0]);
            else
              col_prog_n_a <= ~(3'b001 << col);
          end
        end
        PULSE: begin
          cnt <= cnt + 15'd1;
          if (last || !armed) begin
            state <= HOLD;
          end else begin
            col_prog_n_a <= col_prog_n_a;
            col_prog_n_b <= col_prog_n_b;
          end
        end
        HOLD: state <= DONE;
        default: begin
          bit_sel_a <= sel && !blk ? onehot : 16'd0;
          bit_sel_b <= sel && blk ? onehot : 16'd0;
          if (!prog)
            state <= IDLE;
        end
      endcase
    end
  end

  efuse_array_16x3 u_efuse_a (
      .BIT_SEL(bit_sel_a),
      .COL_PROG_N(col_prog_n_a),
      .PRESET_N(preset_n_a),
      .SENSE(sense_a),
      .OUT(out_a)
  );

  efuse_x2_16x2 u_efuse_b (
      .BIT_SEL(bit_sel_b),
      .COL_PROG_N(col_prog_n_b),
      .PRESET_N(preset_n_b),
      .SENSE(sense_b),
      .OUT(out_b)
  );

  wire [2:0] out_sel = blk ? {1'b0, out_b} : out_a;

  assign uo_out = {state == PULSE, armed, cfg ? {2'b00, width} : {rd, out_sel}};
  assign uio_out = 8'd0;
  assign uio_oe = 8'd0;

  wire _unused = &{ena, 1'b0};

endmodule
