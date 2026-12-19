// Rev C, millimetres. PCB top view: connector axes run along X.
// Export each printable part using -D 'part="base"' or -D 'part="lid"'.
part = "assembly"; // [assembly, base, lid]
/* [Hidden] */
$fn = 56;
board = [56, 30, 1.6];
wall = 1.8;
side_gap = 0.8;
margin = wall + side_gap;
floor_h = 2.6;
under_board = 4.2;
above_board = 13.7;
lid_h = 1.8;
board_top = floor_h + under_board + board[2];
roof = board_top + above_board;
outer = [board[0] + 2 * margin, board[1] + 2 * margin];
holes = [[3.5, 3.5], [52.5, 26.5]];
indicators = [[44.4, 24.25], [36.2, 24]];
board_nut_seat = 2.95;
side_axis_below_rim = 4;
tab_gap = 0.25;
tab_end = 8.8;      // From outer wall to the open face of the captive nut pocket.
side_nut_seat = 5.65;
fastener_l = 8;    // M2.5 cheese head; dimension under the head.
nut_h = 2;
eps = 0.02;

// Nominal print geometry. Check full nut engagement and no tip projection at both PCB limits.
for(t = [1.44, 1.76]) {
    tip_z = floor_h + under_board + t - fastener_l;
    assert(tip_z > 0 && tip_z <= board_nut_seat - nut_h);
}
assert(side_nut_seat + nut_h <= fastener_l && fastener_l < tab_end);

function from_pcb(p) = [margin + p[0], margin + board[1] - p[1]];
module panel(size, radius, h) {
    linear_extrude(height=h)
        offset(r=radius) translate([radius,radius]) square(size - [2*radius,2*radius]);
}
module screw_positions() {
    for(p=holes) translate(from_pcb(p)) children();
}
module bores(h) {
    screw_positions() translate([0,0,-eps]) cylinder(d=2.8,h=h+2*eps);
}
// Local +Y points inward from either long side; the origin is on the screw axis.
module long_sides(z) {
    translate([outer[0]/2,0,z]) children();
    translate([outer[0]/2,outer[1],z]) rotate([0,0,180]) children();
}
module along_y(d,h,n=$fn) {
    rotate([-90,0,0]) cylinder(d=d,h=h,$fn=n);
}
module base() {
    difference() {
        union() {
            difference() {
                panel(outer, 2.4, roof);
                translate([wall,wall,floor_h]) panel(outer-[2*wall,2*wall], 0.6, roof);
                // Through-openings admit the plug shoulders as well as the metal plugs.
                translate([-eps,outer[1]/2-7,board_top+1.63-3.6])
                    cube([wall+2*eps,14,7.2]);
                translate([outer[0]-wall-eps,outer[1]/2,board_top+6.45])
                    rotate([0,90,0]) cylinder(d=11.6,h=wall+2*eps);
            }
            screw_positions() translate([0,0,floor_h-eps]) cylinder(d=5.7,h=under_board+eps);
            // Material above each deeper hex seat, underneath the PCB support.
            screw_positions() translate([0,0,floor_h-eps]) cylinder(d=7.2,h=0.9+eps);
        }
        bores(roof);
        screw_positions() translate([0,0,-eps]) cylinder(d=5.25/cos(30),h=board_nut_seat+eps,$fn=6);
        long_sides(roof-side_axis_below_rim) hull() {
            for(dz=[-0.25,0.25]) translate([0,-eps,dz]) along_y(2.85,wall+2*eps);
        }
    }
}
module inscription(s,p,sz) {
    translate([p[0],p[1],lid_h-0.38])
        linear_extrude(height=0.40) text(s, size=sz, halign="center", valign="center");
}
module lid() {
    difference() {
        union() {
            panel(outer,2.4,lid_h);
            // These two side tabs retain the cover independently of the board fasteners.
            long_sides(-side_axis_below_rim) translate([-4.5,wall+tab_gap,-4])
                cube([9,tab_end-wall-tab_gap,side_axis_below_rim+4+eps]);
            // Optional 2 mm clear light guides stop 1.4 mm above the PCB.
            for(p=indicators) translate(concat(from_pcb(p),-above_board+1.4))
                cylinder(d=3.5,h=above_board-1.4+eps);
            for(x=[9,outer[0]-15], y=[wall+0.35,outer[1]-wall-1.35])
                translate([x,y,-1.5]) cube([6,1,1.5+eps]);
        }
        long_sides(-side_axis_below_rim) {
            translate([0,wall-eps,0]) along_y(2.85,tab_end-wall+2*eps);
            translate([0,side_nut_seat,0]) along_y(5.25/cos(30),tab_end-side_nut_seat+eps,6);
        }
        for(p=indicators) {
            translate(concat(from_pcb(p),-above_board)) cylinder(d=2.2,h=above_board+lid_h-0.7);
            translate(concat(from_pcb(p),lid_h-0.75)) cylinder(d=1.7,h=0.8);
        }
        inscription("5V USB-C", [12,outer[1]/2], 2.1);
        inscription("9V DC", [outer[0]-12,outer[1]/2+2.5], 2.2);
        inscription("CENTER NEG", [outer[0]-13,outer[1]/2-1], 1.7);
        inscription("200mA MAX", [outer[0]-13,outer[1]/2-3.9], 1.5);
        inscription("OUT", from_pcb(indicators[0])+[0,-2.9], 1.35);
        inscription("FAULT", from_pcb(indicators[1])+[0,-2.9], 1.35);
    }
}
if(part == "base") base();
else if(part == "lid")
    translate([0,outer[1],lid_h]) rotate([180,0,0]) lid();
else {
    base();
    translate([0,0,roof]) color("silver") lid();
    // Installed screw heads for the assembly preview only.
    color("ivory") long_sides(roof-side_axis_below_rim) translate([0,-1.6,0])
        difference() {
            along_y(4.5,1.6);
            translate([-2.5,-eps,-0.3]) cube([5,0.55,0.6]);
        }
}
