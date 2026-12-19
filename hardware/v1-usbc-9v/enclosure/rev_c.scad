// Rev C-76 断电试装。XY 原点在 PCB 左下角，+Z 朝元件面，单位 mm。
part = "exploded"; // [exploded,assembly,base,lid,interference]
pcb_x = 76;
pcb_y = 32;
pcb_t = 1.6;
hole_x = 4;
hole_y = 3.5;
side_gap = 0.7;
wall = 2.4;
floor_t = 3.5;
below = 5;
above = 13.9;
roof_t = 2;
pad_gap = 0.35;
boss_d = 5;
bore = 2.7;
nut_af = 4.35; // 六角孔对边
nut_depth = 3.2;
usb_window = [14.8,9.2];
dc_window = [13.6,14.2];

/* [Hidden] */
$fn = 48;
eps = 0.02;
edge = side_gap + wall;
total_x = pcb_x + 2*edge;
total_y = pcb_y + 2*edge;
board_bottom = floor_t + below;
board_top = board_bottom + pcb_t;
split = board_top + 1;
roof_z = board_top + above;
total_z = roof_z + roof_t;
radius = wall + 0.9;
axis_y = pcb_y/2;
usb_z = board_top + 1.63;
dc_z = board_top + 6.45;
assert(nut_depth < floor_t && boss_d > bore && boss_d <= 6);
assert(usb_z - usb_window.y/2 > floor_t && dc_z + dc_window.y/2 < roof_z);
assert(usb_z + usb_window.y/2 > split && dc_z - dc_window.y/2 < split);
assert(above > pad_gap && wall >= 2 && side_gap >= 0.5);

module mounts() {
    for (x = [hole_x, pcb_x-hole_x], y = [hole_y, pcb_y-hole_y])
        translate([x,y,0]) children();
}

module rounded(w, h, r) {
    offset(r=r) translate([r,r]) square([w-2*r,h-2*r]);
}

module opening(x, z, size) {
    translate([x-eps,axis_y-size.x/2,z-size.y/2])
        rotate([90,0,90]) linear_extrude(wall+2*eps)
            rounded(size.x,size.y,1.4);
}

// 两条不等长的内侧定位筋，阻止把 USB 端和 DC 端扣反。
module keys(clearance=0) {
    for (i = [0,1]) {
        len = pcb_x - (i ? 32 : 16);
        y = i ? pcb_y+side_gap : -side_gap-1;
        translate([(pcb_x-len)/2-clearance, y-clearance, split-eps])
            cube([len+2*clearance, 1+2*clearance, 1.4+clearance+eps]);
    }
}

module shell(top, contact_gap=0) {
    start = top ? split+contact_gap : 0;
    end = top ? total_z : split;
    difference() {
        union() {
            difference() {
                translate([-edge,-edge,start]) linear_extrude(end-start)
                    rounded(total_x,total_y,radius);
                translate([-side_gap,-side_gap,floor_t])
                    linear_extrude(roof_z-floor_t)
                        rounded(pcb_x+2*side_gap,pcb_y+2*side_gap,radius-wall);
            }
            mounts() translate([0,0,top ? board_top+pad_gap : floor_t-eps])
                cylinder(d=boss_d,h=(top ? above-pad_gap : below-contact_gap)+eps);
            if (!top) keys();
        }
        if (top) keys(0.3);
        opening(-edge,usb_z,usb_window);
        opening(pcb_x+side_gap,dc_z,dc_window);
        mounts() {
            translate([0,0,-eps]) cylinder(d=bore,h=total_z+2*eps);
            if (!top) translate([0,0,-eps])
                cylinder(d=nut_af/cos(30),h=nut_depth+eps,$fn=6);
        }
    }
}

// 仅有板框、端口最大尺寸简化包络和灯位，不能代替带全部器件的机械检查。
module board() {
    color("#177767") difference() {
        translate([0,0,board_bottom]) cube([pcb_x,pcb_y,pcb_t]);
        mounts() translate([0,0,board_bottom-eps]) cylinder(d=2.7,h=pcb_t+2*eps);
    }
    color("silver") translate([-0.49,axis_y-9.09/2,board_top]) cube([7.5,9.09,3.36]);
    color("#343940") translate([pcb_x+1-14.25,axis_y-9.05/2,board_top])
        cube([14.25,9.05,11.05]);
    color("#ff5134") translate([53,pcb_y-5,board_top]) cylinder(d=1.6,h=1);
    color("#a5ff42") translate([59,pcb_y-5,board_top]) cylinder(d=1.6,h=1);
}

module gauges() {
    // 模拟 USB 直头 13×8、DC 直头 Ø12 的包胶，均伸到插座端面。
    translate([-edge-5,axis_y-6.5,usb_z-4]) cube([edge+5-0.49,13,8]);
    translate([pcb_x+1,axis_y,dc_z]) rotate([0,90,0]) cylinder(d=12,h=edge+5);
    // J2 最长脚与焊点的保守检具，超出板底 3.5 mm。
    translate([pcb_x-14,axis_y-6,board_bottom-3.5]) cube([10,12,3.5]);
}

module interference() {
    // 消掉接缝、立柱支承面两处有意共面的零体积薄片。实体导出不减尺寸。
    intersection() { shell(false); shell(true, eps); }
    intersection() {
        union() { shell(false, eps); shell(true); }
        union() { board(); gauges(); }
    }
    intersection() {
        mounts() cylinder(d=2,h=total_z);
        union() { shell(true); shell(false); board(); }
    }
}

if (part == "base")
    translate([edge,edge,0]) shell(false);
else if (part == "lid")
    translate([edge,pcb_y+edge,total_z]) rotate([180,0,0]) shell(true);
else if (part == "interference")
    interference();
else {
    assert(part == "assembly" || part == "exploded", "Unknown part");
    lift = part == "exploded" ? 11 : 0;
    color("#374657") shell(false);
    translate([0,0,lift]) board();
    translate([0,0,2.2*lift]) color([0.70,0.85,0.95,0.45]) shell(true);
}
