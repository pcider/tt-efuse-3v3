/*
 * Copyright (c) 2026 cider
 * SPDX-License-Identifier: Apache-2.0
 *
 * eFuse experiment, stage 2: five GF180MCU eFuse arrays from a patched
 * gf180_efuse_compiler, one per select NMOS size, 144 bits in all:
 *
 *   bit 0     efuse_x1_16x1    1x   (30.5 um NMOS, stock 153 um PMOS), the control
 *   bits 1-2  efuse_x1p5_16x2  1.5x (45.75 um NMOS, 306 um PMOS)
 *   bits 3-4  efuse_x2_16x2    2x   (61 um, 306 um)
 *   bits 5-6  efuse_x3_16x2    3x   (91.5 um, 306 um)
 *   bits 7-8  efuse_x5_16x2    5x   (152.5 um, 459 um)
 *
 * All arrays share the word select, preset and sense. All array controls
 * come from registers clocked by clk, so they never glitch, and every pin
 * goes through a two-flop synchroniser first. A pulse blows exactly one fuse
 * and lasts a counted number of clk cycles.
 *
 * ui_in[3:0]  word address
 * ui_in[4]    sel: drive the one-hot word select
 * ui_in[5]    preset: precharge the sense amps (PRESET_N low)
 * ui_in[6]    sense: enable the sense amps; raise it while preset is still
 *             high, then drop preset, then sel (the read order that works hot)
 * ui_in[7]    prog: a rising edge starts a pulse sequence (only when armed)
 * uio_in[3:0] bit 0-8 (see above), 9-15 none; register address while cfg
 * uio_in[4]   cfg: ui_in is written to the register at uio_in[3:0] (0-3)
 *             and uo_out shows that register
 * uio_in[7:5] key, must be 3'b101 (and register 3 must hold 8'hA5)
 * uo_out[0]   raw OUT of the bit at uio_in[3:0]
 * uo_out[1]   OUT of that bit captured while sense is high
 * uo_out[2]   busy (a pulse sequence is running or prog is still high after it)
 * uo_out[3]   done: the sequence is over, prog is still high
 * uo_out[5:4] 0
 * uo_out[6]   armed
 * uo_out[7]   a programming pulse is being applied
 *
 * Registers: 0 pulse mantissa M (0 = no pulse),
 * 1 {repeats R[7:4], 0, exponent E[2:0]}, 2 gap mantissa G (0 = same as M),
 * 3 arm (8'hA5 arms), 8 OUT bits 7-0 captured, 9 OUT bit 8 captured,
 * 10 status, 11 pulses applied since reset, 12 design id 8'hE2.
 * A pulse lasts M x 10^E clk cycles (E 0-5), then R more pulses follow,
 * each after a gap of G x 10^E cycles. After reset M = 1, E = 2, R = 0.
 */

`default_nettype none

module tt_um_pcider_efuse_variants (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    inout  wire [7:0] ua,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);

  localparam [2:0] KEY = 3'b101;
  localparam [7:0] ARM = 8'hA5;
  localparam [3:0] NBITS = 4'd9;
  localparam [2:0] IDLE = 3'd0, PULSE = 3'd1, GAP = 3'd2, HOLD = 3'd3, DONE = 3'd4;

  reg [7:0] ui_m, ui_s, uio_m, uio_s;
  wire [3:0] addr = ui_s[3:0];
  wire sel = ui_s[4];
  wire preset = ui_s[5];
  wire sense = ui_s[6];
  wire prog = ui_s[7];
  wire [3:0] tgt = uio_s[3:0];
  wire cfg = uio_s[4];

  reg [15:0] bit_sel;
  reg [8:0] col_prog_n;

  // fuse drive only while selected and out of reset: ena and rst_n are inputs, so a random
  // power-up state of bit_sel / col_prog_n can never pass programming current
  wire live = ena & rst_n;
  wire [15:0] bit_sel_g = bit_sel & {16{live}};
  wire [8:0] col_prog_n_g = col_prog_n | {9{~live}};
  reg preset_n;
  reg sense_r;
  reg [8:0] rd;
  reg [7:0] mant;
  reg [2:0] expo;
  reg [3:0] reps;
  reg [7:0] gap;
  reg [7:0] arm;
  reg [2:0] state;
  reg [16:0] pre;
  reg [7:0] cnt;
  reg [3:0] left;
  reg [3:0] tq;
  reg [7:0] npulse;
  reg prog_q;

  wire [8:0] efuse_out;
  wire [15:0] onehot = 16'd1 << addr;
  wire armed = uio_s[7:5] == KEY && arm == ARM;
  wire idle = state == IDLE;

  // a sequence needs the key, a new prog edge, no read and no cfg, a valid
  // bit, and the word select already driven for this word since the last clock
  wire start = idle && prog && !prog_q && armed && sel && !preset && !sense && !cfg
      && tgt < NBITS && bit_sel == onehot && mant != 8'd0;

  wire [16:0] pmax = expo == 3'd0 ? 17'd0 : expo == 3'd1 ? 17'd9 : expo == 3'd2 ? 17'd99 :
      expo == 3'd3 ? 17'd999 : expo == 3'd4 ? 17'd9999 : 17'd99999;
  wire [7:0] len = state == GAP && gap != 8'd0 ? gap : mant;
  wire tick = pre == pmax;
  wire last = tick && cnt == len - 8'd1;
  wire [8:0] fire = ~(9'd1 << tq);

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      ui_m <= 8'd0;
      ui_s <= 8'd0;
      uio_m <= 8'd0;
      uio_s <= 8'd0;
      bit_sel <= 16'd0;
      col_prog_n <= 9'h1ff;
      preset_n <= 1'b1;
      sense_r <= 1'b0;
      rd <= 9'd0;
      mant <= 8'd1;
      expo <= 3'd2;
      reps <= 4'd0;
      gap <= 8'd0;
      arm <= 8'd0;
      state <= IDLE;
      pre <= 17'd0;
      cnt <= 8'd0;
      left <= 4'd0;
      tq <= 4'd0;
      npulse <= 8'd0;
      prog_q <= 1'b0;
    end else begin
      ui_m <= ui_in;
      ui_s <= ui_m;
      uio_m <= uio_in;
      uio_s <= uio_m;
      prog_q <= prog;
      preset_n <= ~(preset & ~prog & ~cfg & idle);
      sense_r <= sense & ~prog & ~cfg & idle;
      if (sense_r)
        rd <= efuse_out;
      if (cfg && idle)
        case (tgt)
          4'd0: mant <= ui_s;
          4'd1: {reps, expo} <= {ui_s[7:4], ui_s[2:0] > 3'd5 ? 3'd5 : ui_s[2:0]};
          4'd2: gap <= ui_s;
          4'd3: arm <= ui_s;
          default: ;
        endcase
      if (state == PULSE || state == GAP) begin
        pre <= tick ? 17'd0 : pre + 17'd1;
        if (tick)
          cnt <= cnt + 8'd1;
      end
      case (state)
        IDLE: begin
          bit_sel <= sel && !cfg ? onehot : 16'd0;
          col_prog_n <= 9'h1ff;
          if (start) begin
            state <= PULSE;
            pre <= 17'd0;
            cnt <= 8'd0;
            left <= reps;
            tq <= tgt;
            col_prog_n <= ~(9'd1 << tgt);
            npulse <= npulse + 8'd1;
          end
        end
        PULSE: begin
          if (!armed || cfg) begin
            state <= HOLD;
            col_prog_n <= 9'h1ff;
          end else if (last) begin
            col_prog_n <= 9'h1ff;
            pre <= 17'd0;
            cnt <= 8'd0;
            state <= left == 4'd0 ? HOLD : GAP;
          end
        end
        GAP: begin
          col_prog_n <= 9'h1ff;
          if (!armed || cfg) begin
            state <= HOLD;
          end else if (last) begin
            col_prog_n <= fire;
            pre <= 17'd0;
            cnt <= 8'd0;
            left <= left - 4'd1;
            npulse <= npulse + 8'd1;
            state <= PULSE;
          end
        end
        HOLD: begin
          col_prog_n <= 9'h1ff;
          state <= DONE;
        end
        default: begin
          col_prog_n <= 9'h1ff;
          bit_sel <= sel && !cfg ? onehot : 16'd0;
          if (!prog)
            state <= IDLE;
        end
      endcase
    end
  end

  efuse_x1_16x1 u_x1 (
      .BIT_SEL(bit_sel_g),
      .COL_PROG_N(col_prog_n_g[0]),
      .PRESET_N(preset_n),
      .SENSE(sense_r),
      .OUT(efuse_out[0])
  );

  efuse_x1p5_16x2 u_x1p5 (
      .BIT_SEL(bit_sel_g),
      .COL_PROG_N(col_prog_n_g[2:1]),
      .PRESET_N(preset_n),
      .SENSE(sense_r),
      .OUT(efuse_out[2:1])
  );

  efuse_x2_16x2 u_x2 (
      .BIT_SEL(bit_sel_g),
      .COL_PROG_N(col_prog_n_g[4:3]),
      .PRESET_N(preset_n),
      .SENSE(sense_r),
      .OUT(efuse_out[4:3])
  );

  efuse_x3_16x2 u_x3 (
      .BIT_SEL(bit_sel_g),
      .COL_PROG_N(col_prog_n_g[6:5]),
      .PRESET_N(preset_n),
      .SENSE(sense_r),
      .OUT(efuse_out[6:5])
  );

  efuse_x5_16x2 u_x5 (
      .BIT_SEL(bit_sel_g),
      .COL_PROG_N(col_prog_n_g[8:7]),
      .PRESET_N(preset_n),
      .SENSE(sense_r),
      .OUT(efuse_out[8:7])
  );

  wire pulsing = col_prog_n != 9'h1ff;
  wire busy = !idle;
  wire [7:0] status = {pulsing, busy, armed, uio_s[7:5] == KEY, arm == ARM, state};
  reg [7:0] view;
  always @(*) begin
    case (tgt)
      4'd0: view = mant;
      4'd1: view = {reps, 1'b0, expo};
      4'd2: view = gap;
      4'd3: view = arm;
      4'd8: view = rd[7:0];
      4'd9: view = {7'd0, rd[8]};
      4'd10: view = status;
      4'd11: view = npulse;
      4'd12: view = 8'hE2;
      default: view = 8'd0;
    endcase
  end

  wire raw_bit = tgt < NBITS ? efuse_out[tgt] : 1'b0;
  wire rd_bit = tgt < NBITS ? rd[tgt] : 1'b0;
  assign uo_out = cfg ? view : {pulsing, armed, 2'b00, state == DONE, busy, rd_bit, raw_bit};
  assign uio_out = 8'd0;
  assign uio_oe = 8'd0;

  pcider_pump_vmon u_vmon (
      .VPROG(1'b1),
      .VMON(ua[0])
  );

  wire _unused = &{ena, ua[7:1], 1'b0};

endmodule
