"""按 design.py 生成 Rev D 单页原理图、可编辑的项目符号库和库表。"""
from pathlib import Path
import uuid

import design as D
from klib import Symbol, field, mm, quote
from toolchain import PROJ, ROOT


def uid(key):
    return uuid.uuid5(uuid.UUID(D.ROOT_UUID), key)


class Sheet:
    def __init__(self):
        self.parts = {p["ref"]: p for p in D.PARTS}
        self.symbols = {}
        self.items = []

    def caption(self, x, y, text, size=1.5, color="29 82 100"):
        bold = "(bold yes)" if size >= 2 else ""
        self.items.append(
            f'(text {quote(text)} (exclude_from_sim no) (at {mm(x)} {mm(y)} 0) '
            f'(effects (font (size {size} {size}) {bold} (color {color} 1)) (justify left)) '
            f'(uuid {uid("text/" + text)}))')

    def panel(self, x, y, right, bottom, title):
        self.items.append(
            f'(rectangle (start {mm(x)} {mm(y)}) (end {mm(right)} {mm(bottom)}) '
            f'(stroke (width 0.2) (type default) (color 100 145 154 1)) (fill (type none)) '
            f'(uuid {uid("panel/" + title)}))')
        self.caption(x + 3, y + 5, title, 2.2)

    def wire(self, x, y, x2, y2):
        self.items.append(
            f'(wire (pts (xy {mm(x)} {mm(y)}) (xy {mm(x2)} {mm(y2)})) '
            f'(stroke (width 0) (type default)) (uuid {uid(f"wire/{x}/{y}/{x2}/{y2}")}))')

    def label(self, name, x, y, left=False):
        angle, align = (180, "right") if left else (0, "left")
        self.items.append(
            f'(global_label {quote(name)} (shape passive) (at {mm(x)} {mm(y)} {angle}) '
            f'(effects (font (size 1.143 1.143)) (justify {align})) (uuid {uid(f"label/{x}/{y}")}))')

    def place(self, ref, x, y, skip=()):
        p = self.parts.pop(ref)
        s = Symbol(p)
        if self.symbols.setdefault(s.name, s).render(True) != s.render(True):
            raise ValueError(f"{ref} 符号名冲突：{s.name}")
        self.items.append("\n".join([
            f'(symbol (lib_id "RevD:{s.name}") (at {mm(x)} {mm(y)} 0) (unit 1)',
            f'(exclude_from_sim no) (in_bom {s.in_bom}) (on_board yes) (dnp no) (uuid {D.symbol_uuid(ref)})',
            field("Reference", ref, x, y - s.margin),
            field("Value", p["value"], x, y + s.margin, s.name == "TP"),
            field("Footprint", D.footprint_id(p), x, y, True),
            field("Datasheet", f"https://www.lcsc.com/datasheet/{p['lcsc']}.pdf"
                  if ref in ("J1", "J2") else "", x, y, True),
            field("LCSC", p["lcsc"], x, y, True),
            *(f'(pin "{pin.number}" (uuid {uid(f"pin/{ref}/{pin.number}")}))' for pin in s.pins),
            f'(instances (project "{PROJ}" (path "/{D.ROOT_UUID}" (reference "{ref}") (unit 1)))))',
        ]))
        for pin in s.pins:
            px, py = x + pin.x, y + pin.y
            if (ref, pin.number) in D.NC_PINS:
                self.items.append(f'(no_connect (at {mm(px)} {mm(py)}) (uuid {uid(f"nc/{ref}/{pin.number}")}))')
            elif pin.number not in skip:
                end = px + (3 if pin.x > 0 else -3)
                self.wire(px, py, end, py)
                self.label(p["pins"][pin.number], end, py, pin.x < 0)

    def branch(self, ref1, ref2, x1, x2, y):
        """水平串联，分压点或 SW 通过全局标签接到上方芯片。"""
        net = self.parts[ref1]["pins"]["2"]
        if self.parts[ref2]["pins"]["1" if not ref2.startswith("D") else "2"] != net:
            raise ValueError(f"原理图布局不匹配：{ref1} 与 {ref2} 未串联")
        self.place(ref1, x1, y, ("2",))
        self.place(ref2, x2, y, ("2",) if ref2.startswith("D") else ("1",))
        mid = (x1 + x2) // 2 - 3
        self.wire(x1 + 4, y, mid, y)
        self.wire(mid, y, x2 - 4, y)
        self.wire(mid, y, mid, y + 3)
        self.label(net, mid, y + 3)
        self.items.append(
            f'(junction (at {mm(mid)} {mm(y)}) (diameter 0) (color 0 0 0 0) (uuid {uid("j/" + ref1)}))')

    def save(self, path):
        if self.parts:
            raise ValueError(f"原理图漏放 {sorted(self.parts)}")
        path.parent.mkdir(parents=True, exist_ok=True)
        (path.parent / "sym-lib-table").write_text(
            '(sym_lib_table (version 7)\n  (lib (name "RevD")(type "KiCad")'
            '(uri "${KIPRJMOD}/RevD.kicad_sym")(options "")(descr ""))\n)\n', encoding="utf-8")
        (path.parent / "RevD.kicad_sym").write_text("\n".join([
            '(kicad_symbol_lib (version 20231120) (generator "gen_sch")',
            *(s.render(False) for s in self.symbols.values()), ')\n',
        ]), encoding="utf-8")
        path.write_text("\n".join([
            '(kicad_sch (version 20231120) (generator "gen_sch")',
            f'(uuid {D.ROOT_UUID}) (paper "User" 420 362)',
            '(title_block (title "USB-C 5 V to 9 V pedal supply") (rev "D") '
            '(comment 1 "Review only | Do not fabricate or connect pedals"))',
            '(lib_symbols', *(s.render(True) for s in self.symbols.values()), ')',
            *self.items, '(sheet_instances (path "/" (page "1")))\n)\n',
        ]), encoding="utf-8")


def generate(path):
    sheet = Sheet()
    sheet.caption(14, 17, "V1   /   USB-C  5 V    →    9 V DC   ·   单路 200 mA    ·    中心负极", 3)
    sheet.caption(207, 17, "REV D    /    仅供审阅    ·    暂停投板和连接效果器", 2.25, "160 62 28")

    sheet.panel(14, 25, 110, 108, "01    USB-C 输入与限流")
    sheet.place("J1", 38, 56)
    sheet.place("U1", 86, 53)
    sheet.place("R1", 38, 85)
    sheet.place("R2", 38, 100)
    sheet.place("F1", 86, 71)
    sheet.place("D1", 86, 85)
    sheet.place("C1", 69, 100)
    sheet.place("R3", 96, 100)

    sheet.panel(113, 25, 226, 108, "02    升压与反馈补偿")
    sheet.branch("L1", "D3", 140, 199, 41)
    sheet.place("U2", 169, 63)
    sheet.place("C3", 129, 56)
    sheet.place("C4", 129, 70)
    sheet.place("C5", 210, 56)
    sheet.place("C6", 210, 70)
    sheet.branch("R5", "R4", 140, 199, 86)
    sheet.place("R6", 140, 100)
    sheet.place("C7", 199, 100)

    sheet.panel(229, 25, 317, 108, "03    输入欠压与升压过压监测")
    sheet.place("U3", 273, 46)
    sheet.place("C2", 251, 61)
    sheet.place("R7", 294, 61)
    sheet.place("R31", 273, 74)
    sheet.branch("R8", "R9", 251, 294, 87)
    sheet.branch("R10", "R30", 251, 294, 100)

    sheet.panel(14, 111, 172, 195, "04    独立输出保护与分级测试")
    sheet.place("U4", 49, 155)
    sheet.place("R20", 102, 129)
    sheet.caption(121, 129, "首件暂不装 R20", 1.7, "160 62 28")
    sheet.branch("R11", "R12", 102, 149, 144)
    sheet.branch("R13", "R14", 102, 149, 158)
    sheet.place("R15", 102, 172)
    sheet.place("C12", 149, 172)
    sheet.place("C11", 102, 186)
    sheet.place("C13", 149, 186)

    sheet.panel(175, 111, 317, 195, "05    输出、泄放与指示")
    sheet.caption(183, 128, "绿灯   /   输出端有电")
    sheet.place("R26", 202, 138)
    sheet.place("D9", 246, 138)
    sheet.caption(183, 151, "红灯   /   故障信号拉低")
    sheet.place("R27", 202, 161)
    sheet.place("D10", 246, 161)
    sheet.place("R21", 202, 181)
    sheet.place("J2", 300, 148)
    sheet.caption(231, 179, "核对线缆远端中心负极、外筒正极。", 1.7)
    sheet.caption(231, 186, "非隔离输出。指示灯不能代替测量。", 1.7)

    sheet.place("D4", 293, 168)

    sheet.panel(14, 198, 317, 247, "06    USB-C 电流广告判别    /    CC_OK_N 低有效")
    for i, x in enumerate((44, 165)):
        sheet.place(f"U{5+i}", x, 220)
        sheet.place(f"R{45+i}", x, 238)
        sheet.place(f"C{14+i}", x + 46, 238)
        sheet.branch(f"R{40+2*i}", f"R{41+2*i}", x + 43, x + 77, 220)
    sheet.place("R44", 286, 214)
    sheet.caption(264, 225, "仅 5 V、1.5 A 或 3 A 广告。")
    sheet.caption(264, 232, "U1 低有效，禁止换为 TPS2553。")
    sheet.caption(264, 239, "无 PD 协商，无输入高压切断。")
    sheet.panel(14, 250, 235, 272, "07    测试点与安装孔")
    for i in range(1, 8):
        sheet.place(f"TP{i}", 33 + (i - 1) * 24, 264)
    for i in range(1, 5):
        sheet.place(f"H{i}", 185 + (i - 1) * 14, 263)
    sheet.save(Path(path))


if __name__ == "__main__":
    generate(ROOT / PROJ / f"{PROJ}.kicad_sch")
