"""Rev D 自包含符号库。图纸坐标以 50 mil 为网格，转换为库坐标时反转 Y。"""
from dataclasses import dataclass
import json

import design as D


def mm(grid):
    return f"{grid * 1.27:.4f}".rstrip("0").rstrip(".")


def quote(text):
    return json.dumps(text, ensure_ascii=False)


def field(name, value, x, y, hidden=False):
    visibility = "(hide yes)" if hidden else ""
    return (f'(property "{name}" {quote(value)} (at {mm(x)} {mm(y)} 0) '
            f'(effects (font (size 1.27 1.27)) {visibility}))')


# 以引脚功能排布，左右两列分别从上到下；电气连接始终读 design.PARTS。
COLUMNS = {
    "J1": ("A6 B6 A7 B7 A8 B8 1 2", "A4B9 B4A9 A5 B5 A1B12 B1A12 3 4"),
    "J2": ("1 3 2", ""),
    "U1": ("1 3 2", "6 5 4"),
    "U2": ("6 5 3 7", "4 1 2"),
    "U3": ("5 3 4", "1 6 2"),
    "U5": ("6 3 4", "5 1 2"),
    "U6": ("6 3 4", "5 1 2"),
    "U4": ("8 9 10 12 19 20 15 17 25 1 2 3 4", "23 24 22 13 14 18 5 6 7 11 16 21"),
}
# 多个并联电源脚只指定一个驱动端。无源供电支路以网表及电气专项检查为准。
ELECTRICAL = {
    "U1": {"1": "input", "3": "input", "4": "open_collector", "6": "power_out"},
    "U2": {"1": "input", "2": "output", "4": "open_collector", "5": "input", "6": "power_in"},
    "U3": {"1": "open_collector", "3": "input", "4": "input", "5": "power_in", "6": "open_collector"},
    **{ic: {"1": "open_collector", "3": "input", "4": "input", "5": "output", "6": "input"}
       for ic in ("U5", "U6")},
    "U4": {"8": "input", "9": "input", "10": "input", "12": "input", "13": "input",
           "14": "input", "18": "output", "22": "open_collector", "23": "power_out"},
}


@dataclass(frozen=True)
class Pin:
    number: str
    name: str
    x: int
    y: int
    length: float
    kind: str = "passive"

    def render(self):
        angle = 0 if self.x < 0 else 180
        font = "(effects (font (size 1.016 1.016)))"
        return (f'(pin {self.kind} line (at {mm(self.x)} {mm(-self.y)} {angle}) '
                f'(length {mm(self.length)}) (name {quote(self.name)} {font}) '
                f'(number {quote(self.number)} {font}))')


STROKE = "(stroke (width 0.254) (type default))"


def _line(*points):
    pts = " ".join(f"(xy {mm(x)} {mm(y)})" for x, y in points)
    return f"(polyline (pts {pts}) {STROKE} (fill (type none)))"


def _circle(radius):
    return f"(circle (center 0 0) (radius {mm(radius)}) {STROKE} (fill (type none)))"


def _passive(kind):
    if kind == "TP":
        return [Pin("1", "~", -3, 0, 2)], [_circle(1)]
    if kind == "HOLE":
        return [], [_circle(1.6), _circle(1.1)]
    if kind in ("D", "LED"):
        # 左阳极右阴极。阴极竖线和 1 号焊盘同侧。
        pins = [Pin("2", "A", -4, 0, 2.5), Pin("1", "K", 4, 0, 2.5)]
        marks = [_line((-1.5, 1.5), (1.5, 0), (-1.5, -1.5), (-1.5, 1.5)),
                 _line((1.5, -1.5), (1.5, 1.5))]
        if kind == "LED":
            for x in (-1, 0.5):
                marks += [_line((x, -1.5), (x + 1, -2.5), (x + 0.5, -2.5)),
                          _line((x + 1, -2), (x + 1, -2.5))]
        return pins, marks
    if kind == "C":
        marks = [_line((x, -1.5), (x, 1.5)) for x in (-0.4, 0.4)]
        length = 3.6
    elif kind == "L":
        marks = [f"(arc (start {mm(x - 0.6)} 0) (mid {mm(x)} {mm(0.6)}) (end {mm(x + 0.6)} 0) "
                 f"{STROKE} (fill (type none)))" for x in (-1.8, -0.6, 0.6, 1.8)]
        length = 1.6
    elif kind in ("R", "F"):
        marks = [_line((-2, 0.8), (2, 0.8), (2, -0.8), (-2, -0.8), (-2, 0.8))]
        if kind == "F":
            marks.append(_line((-2, 0), (2, 0)))
        length = 2
    else:
        raise ValueError(f"未定义图形 {kind}")
    return [Pin("1", "~", -4, 0, length), Pin("2", "~", 4, 0, length)], marks


class Symbol:
    def __init__(self, part):
        ref = part["ref"]
        self.name = part["lib"].split(":")[-1]
        self.prefix = ref.rstrip("0123456789")
        self.in_bom = "no" if self.prefix in ("H", "TP") else "yes"
        self.box = ref in COLUMNS
        if self.box:
            self.pins = []
            self.margin = 0
            width = 8 if ref != "J2" else 5
            for side, numbers in zip((-1, 1), COLUMNS[ref]):
                rows = numbers.split()
                for i, number in enumerate(rows):
                    y = (2 * i + 1 - len(rows)) * 2
                    self.margin = max(self.margin, abs(y) + 5)
                    self.pins.append(Pin(number, D.PIN_NAMES[ref][number], side * (width + 4), y,
                                         4, ELECTRICAL.get(ref, {}).get(number, "passive")))
            w, h = mm(width), mm(self.margin - 3)
            self.marks = [f"(rectangle (start -{w} {h}) (end {w} -{h}) {STROKE} (fill (type background)))"]
        else:
            self.pins, self.marks = _passive(self.name)
            self.margin = 3 if self.name != "LED" else 4

        wanted = set(part["pins"]) | {pin for r, pin in D.NC_PINS if r == ref}
        if {p.number for p in self.pins} != wanted or len(self.pins) != len(wanted):
            raise ValueError(f"{ref} 符号与设计引脚不一致")

    def render(self, embedded):
        name = ("RevD:" if embedded else "") + self.name
        style = "(pin_names (offset 1.016))" if self.box else "(pin_numbers hide) (pin_names hide)"
        return "\n".join([
            f'(symbol {quote(name)} {style} (exclude_from_sim no) (in_bom {self.in_bom}) (on_board yes)',
            field("Reference", self.prefix, 0, self.margin),
            field("Value", self.name, 0, -self.margin),
            field("Footprint", "", 0, 0, True),
            field("Datasheet", "", 0, 0, True),
            f'(symbol "{self.name}_0_1"', *self.marks, ')',
            f'(symbol "{self.name}_1_1"', *(p.render() for p in self.pins), '))',
        ])
