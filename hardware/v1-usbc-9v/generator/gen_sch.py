"""从 design.py 生成 KiCad 10 原理图，并调用 check_netlist.py 自检连通性。

所有器件都用本文件生成的统一符号（两引脚或矩形黑盒），引脚端点处接一段导线 + 标签。
GND 用 global label "GND"（不叠加电源符号，避免同一坐标多重对象）。
"""
import os
import subprocess
import sys
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import design as D  # noqa: E402
import klib  # noqa: E402
import toolchain
import footprints

OUT = toolchain.PROJECT
PROJ = "V1_USBC_9V"
ROOT = str(uuid.uuid5(uuid.NAMESPACE_URL, "v1-usbc-9v/root"))
LIBS = klib.Libraries()
STUB = 6.35


def uid(s):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "v1-usbc-9v/" + s))


def q(v):
    return f"{round(v, 3):g}"


def sym_name(lib):
    return lib.replace(":", "")


def graphics(name):
    if name == "SELFR":
        return ["(rectangle (start -1.016 -2.54) (end 1.016 2.54) (stroke (width 0.254) (type default)) (fill (type none)))"]
    if name == "SELFC":
        return ["(polyline (pts (xy -1.778 -0.508) (xy 1.778 -0.508)) (stroke (width 0.4) (type default)) (fill (type none)))",
                "(polyline (pts (xy -1.778 0.508) (xy 1.778 0.508)) (stroke (width 0.4) (type default)) (fill (type none)))"]
    if name == "SELFL":
        return ["(rectangle (start -0.762 -1.524) (end 0.762 1.524) (stroke (width 0.254) (type default)) (fill (type none)))"]
    if name == "SELFF":
        return ["(rectangle (start -1.016 -2.54) (end 1.016 2.54) (stroke (width 0.254) (type default)) (fill (type none)))",
                "(polyline (pts (xy 0 -2.54) (xy 0 2.54)) (stroke (width 0.254) (type default)) (fill (type none)))"]
    if name in ("SELFD", "SELFTVS", "SELFLED", "SELFZENER"):
        g = ["(polyline (pts (xy -1.524 -1.27) (xy 1.524 -1.27) (xy 0 1.27) (xy -1.524 -1.27)) (stroke (width 0.254) (type default)) (fill (type none)))",
             "(polyline (pts (xy -1.524 1.27) (xy 1.524 1.27)) (stroke (width 0.254) (type default)) (fill (type none)))"]
        if name == "SELFTVS":
            g.append("(polyline (pts (xy -2.032 1.905) (xy -2.032 0.635) (xy -0.762 0.635)) (stroke (width 0.254) (type default)) (fill (type none)))")
        if name == "SELFLED":
            g.append("(polyline (pts (xy 1.524 1.905) (xy 2.794 3.175)) (stroke (width 0.254) (type default)) (fill (type none)))")
        return g
    return []


def box_of(lib, pins):
    if lib in ("SELF:TP", "SELF:MOUNT"):
        return (-1.27, -1.27, 1.27, 1.27)
    bounds = {side: (x, y) for _, _, x, y, side in pins}
    return (bounds.get("left", (-10.16, 0))[0] + 2.54,
            bounds["down"][1] + 2.54 if "down" in bounds else min(p[3] for p in pins) - 1.27,
            bounds.get("right", (10.16, 0))[0] - 2.54,
            bounds["up"][1] - 2.54 if "up" in bounds else max(p[3] for p in pins) + 1.27)


def lib_symbol(lib):
    name = sym_name(lib)
    pins = LIBS.pins(lib)
    box = None if len(pins) == 2 and lib.startswith("SELF:") and name in (
        "SELFR", "SELFC", "SELFL", "SELFF", "SELFD", "SELFTVS", "SELFLED", "SELFZENER") else box_of(lib, pins)
    gfx = graphics(name)
    if box:
        gfx = [f"(rectangle (start {q(box[0])} {q(box[3])}) (end {q(box[2])} {q(box[1])}) "
               f"(stroke (width 0.254) (type default)) (fill (type none)))"]
    pin_lines = []
    for num, pname, x, y, dirn in pins:
        rot = {"left": 0, "up": 270, "right": 180, "down": 90}[dirn]
        if lib == "SELF:TP":
            length = 0
        elif box:
            length = 2.54
        else:
            body = {"SELFR": 2.54, "SELFF": 2.54, "SELFC": .508, "SELFL": 1.524}.get(name, 1.27)
            length = 5.08 - body
        pin_lines.append(f'(pin passive line (at {q(x)} {q(y)} {rot}) (length {q(length)}) '
                         f'(name "{pname}" (effects (font (size 1.016 1.016)))) '
                         f'(number "{num}" (effects (font (size 1.016 1.016)))))')
    ymax = box[3] if box else 5.08
    ymin = box[1] if box else -5.08
    return "\n".join([
        f'    (symbol "{name}" (exclude_from_sim no) (in_bom yes) (on_board yes)',
        f'      (property "Reference" "U" (at 0 {q(ymax + 3.81)} 0) (effects (font (size 1.27 1.27))))',
        f'      (property "Value" "{name}" (at 0 {q(ymin - 3.81)} 0) (effects (font (size 1.27 1.27))))',
        '      (property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))',
        '      (property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))',
        f'      (property "Description" "{lib}" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))',
        f'      (symbol "{name}_0_1"', *("        " + g for g in gfx), "      )",
        f'      (symbol "{name}_1_1"', *("        " + p for p in pin_lines), "      )",
        "    )",
    ])


def resolve(pins, want):
    out = {}
    for key, net in want.items():
        hit = [p for p in pins if p[0] == key]
        if not hit:
            hit = [p for p in pins if p[1] == key or p[1].replace("~", "") == key]
        if not hit:
            raise SystemExit(f"pin {key} not found among {[p[0] + ':' + p[1] for p in pins]}")
        out[hit[0][0]] = net
    return out


def main():
    libs = sorted({p["lib"] for p in D.PARTS})
    symbols = [lib_symbol(lib) for lib in libs]
    lib_text = "\n".join(s.replace('(symbol "', '(symbol "Pedal:', 1) for s in symbols)
    groups = [
        ("USB-C current detection", "J1 U5 U6 R1 R2 R31 R32 R33 R34 C12 C13"),
        ("Input protection and controlled start", "U1 Q1 F1 D11 D1 C1 C2 R35 R36 TP4"),
        ("Boost converter and feedback", "U2 L1 D3 C3 C4 C5 C6 R4 R5 R6 C7 C8 D6 TP1"),
        ("Independent voltage supervision", "U3 C9 R7 R8 R9 R10 R11"),
        ("Output window and latched circuit breaker", "U4 R20 C10 R12 R13 R14 R15 R16 R17 R18 C11 TP5"),
        ("Pedal output, indicators and mounting", "J2 F2 D7 C15 R19 D9 R26 D10 R27 TP2 TP3 H1 H2"),
    ]
    parts = {p["ref"]: p for p in D.PARTS}
    pos, items = {}, []
    for i, (heading, refs) in enumerate(groups):
        x0, y0 = 12.7 + i % 3 * 270.51, 12.7 + i // 3 * 269.24
        items.append(f'  (text "{heading}" (at {q(x0 + 5.08)} {q(y0 + 10.16)} 0) '
                     f'(effects (font (size 3.81 3.81)) (justify left)) (uuid {uid(heading)}))')
        x1, y1 = x0 + 262.89, y0 + 256.54
        items.append(f'  (rectangle (start {q(x0)} {q(y0)}) (end {q(x1)} {q(y1)}) '
                     f'(stroke (width 0.254) (type default)) (fill (type none)) (uuid {uid(heading + "/box")}))')
        big = small = 0
        for ref in refs.split():
            if ref in pos:
                raise ValueError(f"重复原理图位号 {ref}")
            if len(LIBS.pins(parts[ref]["lib"])) > 2:
                pos[ref] = x0 + 41.91 + big * 88.9, y0 + 53.34
                big += 1
            else:
                pos[ref] = x0 + 22.86 + small % 5 * 50.8, y0 + 109.22 + small // 5 * 52.07
                small += 1
    if pos.keys() != parts.keys():
        raise ValueError("原理图分区缺少器件")

    for p in D.PARTS:
        lib, name = p["lib"], sym_name(p["lib"])
        pins = LIBS.pins(lib)
        x, y = pos[p["ref"]]
        # 字段避开竖直电源标签及高引脚数器件。
        field_x = x + 8.89 if len(pins) <= 2 or any(pin[4] == "up" for pin in pins) else x
        field_y = y - max((pin[3] for pin in pins), default=0) - 6.35 if len(pins) > 2 else y
        s = [f'  (symbol (lib_id "Pedal:{name}") (at {q(x)} {q(y)} 0) (unit 1)',
             f"    (exclude_from_sim no) (in_bom {'no' if lib in D.NON_ASSEMBLED else 'yes'}) (on_board yes) (dnp no)",
             f"    (uuid {uid('sym/' + p['ref'] + '/' + name)})",
             f'    (property "Reference" "{p["ref"]}" (at {q(field_x)} {q(field_y - 2.54)} 0) (effects (font (size 1.27 1.27))))',
             f'    (property "Value" "{p["value"]}" (at {q(field_x)} {q(field_y)} 0) (effects (font (size 1.27 1.27))))',
             f'    (property "Footprint" "Pedal:{footprints.name(p["unit"])}" (at {q(x)} {q(y)} 0) (effects (font (size 1.27 1.27)) (hide yes)))',
             '    (property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))',
             f'    (property "LCSC" "{p["lcsc"]}" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))']
        for pn in pins:
            s.append(f'    (pin "{pn[0]}" (uuid {uid("pin/" + p["ref"] + "/" + name + "/" + pn[0])}))')
        s.append(f'    (instances (project "{PROJ}" (path "/{ROOT}" (reference "{p["ref"]}") (unit 1))))')
        s.append("  )")
        items.append("\n".join(s))

        pmap = resolve(pins, p["pins"])
        for num, pname, px, py, dirn in pins:
            ex, ey = x + px, y - py
            node_id = p["ref"] + "/" + num
            if num not in pmap:
                items.append(f'  (no_connect (at {q(ex)} {q(ey)}) (uuid {uid("nc/" + node_id)}))')
                continue
            dx, dy = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}[dirn]
            sx, sy = ex + dx * STUB, ey + dy * STUB
            items.append(f'  (wire (pts (xy {q(ex)} {q(ey)}) (xy {q(sx)} {q(sy)})) (stroke (width 0) (type default)) '
                         f'(uuid {uid("w/" + node_id)}))')
            net = pmap[num]
            rot = {"right": 0, "left": 180, "up": 90, "down": 270}[dirn]
            just = "(justify left)" if rot in (0, 90) else "(justify right)"
            items.append(f'  (global_label "{net}" (shape passive) (at {q(sx)} {q(sy)} {rot}) '
                         f'(effects (font (size 1.016 1.016)) {just}) (uuid {uid("l/" + node_id)}))')

    doc = ['(kicad_sch (version 20231120) (generator "gen_sch")',
           f'  (uuid {ROOT})', '  (paper "A1")',
           '  (title_block (title "V1 USB-C to 9V pedal supply - engineering review") (rev "C"))',
           '  (lib_symbols', lib_text, '  )', *items,
           '  (sheet_instances (path "/" (page "1")))', ')']
    toolchain.prepare_project()
    footprints.install()
    (OUT / "Pedal.kicad_sym").write_text(
        '(kicad_symbol_lib (version 20231120) (generator "gen_sch")\n'
        + "\n".join(symbols) + "\n)\n", encoding="utf-8")
    (OUT / "sym-lib-table").write_text(
        '(sym_lib_table (version 7) (lib (name "Pedal")(type "KiCad")'
        '(uri "${KIPRJMOD}/Pedal.kicad_sym")(options "")(descr "")))\n', encoding="utf-8")
    path = OUT / (PROJ + ".kicad_sch")
    path.write_text("\n".join(doc) + "\n", encoding="utf-8")
    print("wrote", path, "libs", len(libs), "parts", len(D.PARTS), "items", len(items))
    net_path = os.path.join(OUT, PROJ + "_netlist.net")
    subprocess.run([toolchain.kicad_cli(), "sch", "export", "netlist", "--format",
                    "kicadsexpr", "-o", net_path, path], check=True)
    subprocess.run([sys.executable, os.path.join(HERE, "check_netlist.py"), net_path], check=True)


if __name__ == "__main__":
    main()
