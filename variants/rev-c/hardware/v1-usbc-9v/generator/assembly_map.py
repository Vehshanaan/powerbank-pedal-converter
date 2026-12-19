"""从实际 PCB 的顶视坐标生成装配定位图；橙点表示 1 脚。"""
from html import escape
import pcbnew


def write_map(board, output):
    points = [p for d in board.GetDrawings() if d.GetLayer() == pcbnew.Edge_Cuts
              for p in (d.GetStart(), d.GetEnd())]
    width, height = max(p.x for p in points)/1e6, max(p.y for p in points)/1e6
    items = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-2 -3 {width+4} {height+7}" width="1200">',
             '<title>Rev C component locations — top view</title>',
             f'<rect width="{width}" height="{height}" rx=".2" fill="#19463d"/>']
    for fp in sorted(board.GetFootprints(), key=lambda f: f.GetReference()):
        ref = fp.GetReference()
        bb = fp.GetCourtyard(pcbnew.F_CrtYd).BBox()
        x, y, w, h = [v / 1e6 for v in (bb.GetLeft(), bb.GetTop(), bb.GetWidth(), bb.GetHeight())]
        cx, cy = x + w / 2, y + h / 2
        label = escape(ref)
        items.append(f'<g><title>{label} · {escape(fp.GetValue())}</title>')
        if ref.startswith("H"):
            items.append(f'<circle cx="{cx}" cy="{cy}" r="1.35" fill="white" stroke="#8da89e" stroke-width=".18"/>')
        else:
            color = {"D9": "#bfebb3", "D10": "#ff9a8b"}.get(ref, "#d2dfcc")
            items.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx=".13" fill="{color}"/>')
            pad = fp.FindPadByNumber("1")
            if pad and not ref.startswith("TP"):
                p = pad.GetPosition()
                items.append(f'<circle cx="{p.x/1e6}" cy="{p.y/1e6}" r=".15" fill="#cd5627"/>')
        size = min(1.05, max(.76, w * 1.4 / len(ref)))
        rotation = f' transform="rotate(-90 {cx} {cy})"' if h > w * 1.5 else ""
        items.append(f'<text x="{cx}" y="{cy}" text-anchor="middle" dominant-baseline="central"{rotation} '
                     f'font-family="Arial,sans-serif" font-size="{size}" fill="#10372c">{label}</text></g>')
    items.extend(['<text x="0" y="-1" font-family="Arial,sans-serif" font-size="1.05">REV C  |  TOP / COMPONENT SIDE</text>',
                  f'<text x="0" y="{height+2.1}" font-family="Arial,sans-serif" font-size=".9">'
                  f'USB-C LEFT   /   DC OUT RIGHT    ·    {width:g} × {height:g} mm    ·    orange dot = pad 1</text>',
                  '</svg>'])
    output.write_text("\n".join(items), encoding="utf-8")
