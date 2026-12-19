"""由实际 PCB 生成顶视位号图。焊盘只用于定位，不可用此图制板或判断机贴角度。"""
from html import escape
from xml.etree import ElementTree

import pcbnew


def draw(board, path):
    outline = board.GetBoardEdgesBoundingBox()
    x0, y0 = pcbnew.ToMM(outline.GetPosition())
    w, h = pcbnew.ToMM(outline.GetSize())
    scale = 1520 / w
    bottom = 154 + h * scale
    height = int(bottom + 228)
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1680 {height}" width="1680" height="{height}">',
        '<title>Rev C-76 顶面位号图，仅供审阅。首件不装 R20。</title>',
        '<style>text{font-family:Arial,"Noto Sans CJK SC","Microsoft YaHei",sans-serif}</style>',
        f'<rect width="1680" height="{height}" fill="#f7f8f6"/>',
    ]

    def pos(point):
        x, y = pcbnew.ToMM(point)
        return 80 + (x - x0) * scale, 154 + (y - y0) * scale

    def label(x, y, text, size, color, anchor="start", angle=0):
        lines.append(f'<text transform="translate({x:.1f} {y:.1f}) rotate({angle})" '
                     f'y="{size * .35:.1f}" font-size="{size}" fill="{color}" font-weight="bold" '
                     f'text-anchor="{anchor}">{escape(text)}</text>')

    def box(x, y, width, height, color, radius=3):
        lines.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{width:.1f}" height="{height:.1f}" '
                     f'rx="{radius}" fill="{color}"/>')

    navy, gray, orange = "#112f3c", "#536b73", "#ffbd51"
    label(80, 42, "USB-C  /  9 V DC     •     REV C-76", 19, gray)
    label(80, 91, "顶面装配定位图", 37, navy)
    label(380, 96, "正视元件面   ·   左侧 USB-C 输入   /   右侧 DC 输出", 21, gray)
    box(1254, 50, 346, 57, "#fae6e0", 8)
    label(1427, 77, "仅供审阅   /   暂停投板", 24, "#a53226", "middle")
    box(80, 154, 1520, h * scale, navy, 5)
    for i in range(0, int(w), 5):
        label(80 + i * scale, 137, str(i), 13, gray, "middle")
    for i in range(0, int(h), 5):
        label(58, 154 + i * scale, str(i), 13, gray, "end")
    label(1624, 137, "mm", 13, gray)

    tests = []
    for fp in sorted(board.GetFootprints(), key=lambda f: f.GetReference()):
        ref, value = fp.GetReference(), fp.GetValue()
        x, y = pos(fp.GetPosition())
        lines.append(f'<g id="{escape(ref)}"><title>{escape(ref)} · {escape(value)}</title>')
        if ref.startswith("H"):
            lines.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{scale * 1.35:.1f}" fill="#f7f8f6"/>')
            label(x, y, ref, 16, gray, "middle")
        elif ref.startswith("TP"):
            tests.append((ref, value))
            lines.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{scale * .8:.1f}" fill="#73e9c6"/>')
            label(x, y, ref, 12, navy, "middle")
        else:
            if ref.startswith("J"):
                outline = fp.GetBoundingBox(False, False)
                width, height_mm = pcbnew.ToMM(outline.GetSize())
                box(*pos(outline.GetPosition()), width * scale, height_mm * scale, "#245065", 5)
            first = None
            for pad in fp.Pads():
                if not pad.GetNumber():
                    continue
                px, py = pos(pad.GetPosition())
                size = pad.GetBoundingBox()
                width, ph = pcbnew.ToMM(size.GetSize())
                box(*pos(size.GetPosition()), width * scale, ph * scale, "#517889", 2)
                if ref.startswith(("U", "D")) and pad.GetNumber() == "1":
                    first = px, py
                if ref == "J2":
                    label(px, py, pad.GetNumber(), 16, "white", "middle")
            if first:
                lines.append(f'<circle cx="{first[0]:.1f}" cy="{first[1]:.1f}" r="3" fill="#ff895d"/>')
            # 狭长封装沿长边排字，使密集的 0603 位号仍能逐个读清。
            angle = -90 if ref[0] in "RCD" and fp.GetOrientationDegrees() % 180 else 0
            size = 19 if ref.startswith(("U", "J", "L")) else 15
            if ref == "R20":
                box(x - 27, y - 12, 54, 24, orange)
            if ref in ("D9", "D10"):
                x += 4 if first[0] < x else -4
            label(x, y, ref, size, navy if ref == "R20" else "white", "middle", angle)
        lines.append("</g>")

    label(80, bottom + 45, "测试点", 19, gray)
    for i, (ref, net) in enumerate(tests):
        x = 215 + i * 1380 / len(tests)
        box(x, bottom + 27, 63, 36, "#c2f3e5", 5)
        label(x + 31, bottom + 44, ref, 17, navy, "middle")
        label(x + 76, bottom + 44, net, 18, navy)
    box(80, bottom + 88, 1520, 2, "#d7e0e0")
    box(80, bottom + 117, 180, 46, orange, 5)
    label(170, bottom + 139, "首件留空 R20", 21, navy, "middle")
    label(285, bottom + 138, "分开验证升压与保护级。橙点标示 U、D 的 1 脚，二极管 1 脚为阴极。", 21, navy)
    label(1600, bottom + 138, "J2  ·  3 中心负   /   1 外筒正", 21, navy, "end")
    label(80, bottom + 190, "焊盘为定位示意，悬停位号可查看标称值。须断电核对实物引脚与线缆两端，再用假负载验收，禁止直接连接效果器。", 18, gray)
    lines.append("</svg>")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    ElementTree.parse(path)
