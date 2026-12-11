/*
 * Copyright (c) 2026 cider
 * SPDX-License-Identifier: Apache-2.0
 *
 * eFuse experiment: a 16 word x 3 bit GF180MCU eFuse array (48 bits) from
 * the open gf180_efuse_compiler, with the select NMOS (91.5 um) and the
 * programming PMOS (306 um) sized so a fuse can be blown from the 3.3 V
 * tile supply. All array controls come from registers clocked by clk, so
 * they never glitch.
 *
 * ui_in[3:0]  word address (also the pulse width code written with cfg)
 * ui_in[4]    sel: drive the one-hot word select
 * ui_in[5]    preset: precharge the sense amps (PRESET_N low)
 * ui_in[6]    sense: enable the sense amps
 * ui_in[7]    prog: a rising edge starts one programming pulse (only when armed)
 * uio_in[1:0] bit (column) to blow, 0-2; 3 blows nothing
 * uio_in[2]   cfg: write ui_in[3:0] to the pulse width code, and show the code on uo_out[3:0]
 * uio_in[7:3] arm key, must be 5'b10101 for prog to do anything
 * uo_out[2:0] raw OUT from the array (pulse width code while cfg is high)
 * uo_out[5:3] OUT captured on each clk edge while sense is high
 * uo_out[6]   armed
 * uo_out[7]   a programming pulse is being applied
 *
 * Pulse width code n: 0 = for as long as prog is held, 1-15 = 2^(n-1) clk
 * cycles (1 us to 16 ms at 1 MHz), 7 (64 cycles) after reset. Exactly one
 * fuse is programmed per pulse. The word select is driven at least one clock
 * before the pulse and held until one clock after it, and dropping the key
 * ends a pulse at once.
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
  localparam [1:0] IDLE = 2'd0, PULSE = 2'd1, HOLD = 2'd2, DONE = 2'd3;

  wire [3:0] addr = ui_in[3:0];
  wire sel = ui_in[4];
  wire preset = ui_in[5];
  wire sense = ui_in[6];
  wire prog = ui_in[7];
  wire [1:0] col = uio_in[1:0];
  wire cfg = uio_in[2];
  wire armed = uio_in[7:3] == ARM_KEY;

  reg [15:0] bit_sel;
  reg [2:0] col_prog_n;
  reg preset_n;
  reg sense_r;
  reg [2:0] rd;
  reg [3:0] width;
  reg [1:0] state;
  reg [14:0] cnt;
  reg prog_q;

  wire [2:0] efuse_out;
  wire [15:0] onehot = 16'd1 << addr;

  // a pulse needs the key, a new prog edge, no read and no cfg, a valid bit,
  // and the word select already driven for this word since the last clock
  wire start = state == IDLE && prog && !prog_q && armed && sel && !preset && !sense && !cfg
      && col != 2'd3 && bit_sel == onehot;
  wire last = width == 4'd0 ? !prog : cnt == (15'd1 << (width - 4'd1)) - 15'd1;

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      bit_sel <= 16'd0;
      col_prog_n <= 3'b111;
      preset_n <= 1'b1;
      sense_r <= 1'b0;
      rd <= 3'b000;
      width <= 4'd7;
      state <= IDLE;
      cnt <= 15'd0;
      prog_q <= 1'b0;
    end else begin
      prog_q <= prog;
      preset_n <= ~(preset & ~prog & state == IDLE);
      sense_r <= sense & ~prog & state == IDLE;
      if (sense_r)
        rd <= efuse_out;
      if (cfg && !prog && state == IDLE)
        width <= addr;
      case (state)
        IDLE: begin
          bit_sel <= sel ? onehot : 16'd0;
          if (start) begin
            state <= PULSE;
            cnt <= 15'd0;
            col_prog_n <= ~(3'b001 << col);
          end
        end
        PULSE: begin
          cnt <= cnt + 15'd1;
          if (last || !armed) begin
            state <= HOLD;
            col_prog_n <= 3'b111;
          end
        end
        HOLD: state <= DONE;
        default: begin
          bit_sel <= sel ? onehot : 16'd0;
          if (!prog)
            state <= IDLE;
        end
      endcase
    end
  end

  efuse_array_16x3 u_efuse (
      .BIT_SEL(bit_sel),
      .COL_PROG_N(col_prog_n),
      .PRESET_N(preset_n),
      .SENSE(sense_r),
      .OUT(efuse_out)
  );

  assign uo_out = {state == PULSE, armed, cfg ? {2'b00, width} : {rd, efuse_out}};
  assign uio_out = 8'd0;
  assign uio_oe = 8'd0;

  wire _unused = &{ena, 1'b0};

endmodule
