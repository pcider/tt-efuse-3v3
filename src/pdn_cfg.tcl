# Copyright 2025 LibreLane Contributors
#
# Adapted from OpenLane
#
# Copyright 2020-2022 Efabless Corporation
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
source $::env(SCRIPTS_DIR)/openroad/common/set_global_connections.tcl
set_global_connections

set secondary []
foreach vdd $::env(VDD_NETS) gnd $::env(GND_NETS) {
    if { $vdd != $::env(VDD_NET)} {
        lappend secondary $vdd

        set db_net [[ord::get_db_block] findNet $vdd]
        if {$db_net == "NULL"} {
            set net [odb::dbNet_create [ord::get_db_block] $vdd]
            $net setSpecial
            $net setSigType "POWER"
        }
    }

    if { $gnd != $::env(GND_NET)} {
        lappend secondary $gnd

        set db_net [[ord::get_db_block] findNet $gnd]
        if {$db_net == "NULL"} {
            set net [odb::dbNet_create [ord::get_db_block] $gnd]
            $net setSpecial
            $net setSigType "GROUND"
        }
    }
}

set_voltage_domain -name CORE -power $::env(VDD_NET) -ground $::env(GND_NET) \
    -secondary_power $secondary



if { $::env(PDN_MULTILAYER) == 1 } {

    set arg_list [list]
    if { $::env(PDN_ENABLE_PINS) } {
        lappend arg_list -pins "$::env(PDN_VERTICAL_LAYER) $::env(PDN_HORIZONTAL_LAYER)"
    }

    define_pdn_grid \
        -name stdcell_grid \
        -starts_with POWER \
        -voltage_domain CORE \
        {*}$arg_list

    set arg_list [list]
    append_if_equals arg_list PDN_EXTEND_TO "core_ring" -extend_to_core_ring
    append_if_equals arg_list PDN_EXTEND_TO "boundary" -extend_to_boundary

    add_pdn_stripe \
        -grid stdcell_grid \
        -layer $::env(PDN_VERTICAL_LAYER) \
        -width $::env(PDN_VWIDTH) \
        -pitch $::env(PDN_VPITCH) \
        -offset $::env(PDN_VOFFSET) \
        -spacing $::env(PDN_VSPACING) \
        -starts_with POWER \
        {*}$arg_list

    add_pdn_stripe \
        -grid stdcell_grid \
        -layer $::env(PDN_HORIZONTAL_LAYER) \
        -width $::env(PDN_HWIDTH) \
        -pitch $::env(PDN_HPITCH) \
        -offset $::env(PDN_HOFFSET) \
        -spacing $::env(PDN_HSPACING) \
        -starts_with POWER \
        {*}$arg_list

    add_pdn_connect \
        -grid stdcell_grid \
        -layers "$::env(PDN_VERTICAL_LAYER) $::env(PDN_HORIZONTAL_LAYER)"
} else {

    set arg_list [list]
    if { $::env(PDN_ENABLE_PINS) } {
        lappend arg_list -pins "$::env(PDN_VERTICAL_LAYER)"
    }

    define_pdn_grid \
        -name stdcell_grid \
        -starts_with POWER \
        -voltage_domain CORE \
        {*}$arg_list

    set arg_list [list]
    append_if_equals arg_list PDN_EXTEND_TO "core_ring" -extend_to_core_ring
    append_if_equals arg_list PDN_EXTEND_TO "boundary" -extend_to_boundary

    add_pdn_stripe \
        -grid stdcell_grid \
        -layer $::env(PDN_VERTICAL_LAYER) \
        -width $::env(PDN_VWIDTH) \
        -pitch $::env(PDN_VPITCH) \
        -offset $::env(PDN_VOFFSET) \
        -spacing $::env(PDN_VSPACING) \
        -starts_with POWER \
        {*}$arg_list
}

# Adds the standard cell rails if enabled.
if { $::env(PDN_ENABLE_RAILS) == 1 } {
    add_pdn_stripe \
        -grid stdcell_grid \
        -layer $::env(PDN_RAIL_LAYER) \
        -width $::env(PDN_RAIL_WIDTH) \
        -followpins

    add_pdn_connect \
        -grid stdcell_grid \
        -layers "$::env(PDN_RAIL_LAYER) $::env(PDN_VERTICAL_LAYER)"
}


# Adds the core ring if enabled.
if { $::env(PDN_CORE_RING) == 1 } {
    if { $::env(PDN_MULTILAYER) == 1 } {
        set arg_list [list]
        append_if_flag arg_list PDN_CORE_RING_ALLOW_OUT_OF_DIE -allow_out_of_die
        append_if_flag arg_list PDN_CORE_RING_CONNECT_TO_PADS -connect_to_pads
        append_if_equals arg_list PDN_EXTEND_TO "boundary" -extend_to_boundary

        set pdn_core_vertical_layer $::env(PDN_VERTICAL_LAYER)
        set pdn_core_horizontal_layer $::env(PDN_HORIZONTAL_LAYER)

        if { [info exists ::env(PDN_CORE_VERTICAL_LAYER)] } {
            set pdn_core_vertical_layer $::env(PDN_CORE_VERTICAL_LAYER)
        }

        if { [info exists ::env(PDN_CORE_HORIZONTAL_LAYER)] } {
            set pdn_core_horizontal_layer $::env(PDN_CORE_HORIZONTAL_LAYER)
        }

        add_pdn_ring \
            -grid stdcell_grid \
            -layers "$pdn_core_vertical_layer $pdn_core_horizontal_layer" \
            -widths "$::env(PDN_CORE_RING_VWIDTH) $::env(PDN_CORE_RING_HWIDTH)" \
            -spacings "$::env(PDN_CORE_RING_VSPACING) $::env(PDN_CORE_RING_HSPACING)" \
            -core_offset "$::env(PDN_CORE_RING_VOFFSET) $::env(PDN_CORE_RING_HOFFSET)" \
            {*}$arg_list

        if { [info exists ::env(PDN_CORE_VERTICAL_LAYER)] } {
            add_pdn_connect \
                -grid stdcell_grid \
                -layers "$::env(PDN_CORE_VERTICAL_LAYER) $::env(PDN_HORIZONTAL_LAYER)"
        }

        if { [info exists ::env(PDN_CORE_HORIZONTAL_LAYER)] } {
            add_pdn_connect \
                -grid stdcell_grid \
                -layers "$::env(PDN_CORE_HORIZONTAL_LAYER) $::env(PDN_VERTICAL_LAYER)"
        }

        if { [info exists ::env(PDN_CORE_VERTICAL_LAYER)] && [info exists ::env(PDN_CORE_HORIZONTAL_LAYER)] } {
            add_pdn_connect \
                -grid stdcell_grid \
                -layers "$::env(PDN_CORE_VERTICAL_LAYER) $::env(PDN_CORE_HORIZONTAL_LAYER)"
        }

    } else {
        throw APPLICATION "PDN_CORE_RING cannot be used when PDN_MULTILAYER is set to false."
    }
}

# eFuse experiment: no macro grid. The eFuse macro has its VDD/VSS pins on
# Metal4, the top layer a TT tile may use, so there is no layer above them to
# strap with (the default macro grid wants Metal4-Metal5 and fails with
# PDN-0232/0233). The macro is placed instead under one VPWR/VGND Metal4
# stripe pair (see config.json). pdngen cuts a stripe at the macro when it
# comes within about 2.2 um of the other net's pin (VGND here, which also
# leaves VSS unconnected, PSM-0069), and the TT pin check needs every power
# pin to run the full tile height. So after pdngen, a cut stripe over the
# macro is put back at full height, widened to cover the macro pin, and its
# pin shape is replaced to match.

proc efx_extend_cut_stripes {} {
    set block [ord::get_db_block]
    set dbu [$block getDefUnits]
    set tech [ord::get_db_tech]
    set m4 [$tech findLayer Metal4]
    set bb [[$block findInst u_efuse] getBBox]
    set mx [$bb xMin]
    foreach {n px2} {VPWR 1.07 VGND 4.71} {
        set net [$block findNet $n]
        set ylo {}
        set yhi {}
        set over [dict create]
        foreach w [$net getSWires] {
            foreach b [$w getWires] {
                if {[$b isVia]} { continue }
                if {[[$b getTechLayer] getName] ne "Metal4"} { continue }
                set y1 [$b yMin]
                set y2 [$b yMax]
                if {$ylo eq {} || $y1 < $ylo} { set ylo $y1 }
                if {$yhi eq {} || $y2 > $yhi} { set yhi $y2 }
                if {[$b xMax] <= [$bb xMin] || [$b xMin] >= [$bb xMax]} { continue }
                set x1 [$b xMin]
                if {[dict exists $over $x1]} {
                    lassign [dict get $over $x1] x2 a b2
                    dict set over $x1 [list $x2 [expr {min($a, $y1)}] [expr {max($b2, $y2)}]]
                } else {
                    dict set over $x1 [list [$b xMax] $y1 $y2]
                }
            }
        }
        set sw [lindex [$net getSWires] 0]
        set bt [$block findBTerm $n]
        dict for {x1 v} $over {
            lassign $v x2 a b2
            if {$a <= $ylo && $b2 >= $yhi} { continue }
            set x2 [expr {max($x2, $mx + int(round($px2 * $dbu)))}]
            odb::dbSBox_create $sw $m4 $x1 $ylo $x2 $yhi STRIPE
            foreach bp [$bt getBPins] {
                set boxes {}
                set hit 0
                foreach bx [$bp getBoxes] {
                    set r [list [[$bx getTechLayer] getName] [$bx xMin] [$bx yMin] [$bx xMax] [$bx yMax]]
                    if {[$bx xMin] == $x1} {
                        set hit 1
                        set r [list Metal4 $x1 $ylo $x2 $yhi]
                    }
                    lappend boxes $r
                }
                if {!$hit} { continue }
                set st [$bp getPlacementStatus]
                odb::dbBPin_destroy $bp
                set nbp [odb::dbBPin_create $bt]
                foreach r $boxes {
                    lassign $r ln p1 p2 p3 p4
                    odb::dbBox_create $nbp [$tech findLayer $ln] $p1 $p2 $p3 $p4
                }
                $nbp setPlacementStatus $st
            }
            puts "efuse experiment: $n Metal4 stripe at x $x1 restored to y $ylo-$yhi, x2 $x2"
        }
    }
}

rename pdngen efx_pdngen_orig
proc pdngen {args} {
    efx_pdngen_orig {*}$args
    if {[catch efx_extend_cut_stripes err]} {
        puts "efuse experiment: stripe fix failed: $err"
    }
}
