"""从 design.py 和封装库生成待布线的 KiCad PCB。

流程：
  1. 解析 design.py 的器件表；按功能分区给出每个器件的位置与旋转。
  2. 加载封装（KiCad 官方库 / 立创库），把引用号、值、LCSC 写入字段。
  3. 每对 (ref, pin) 用网名建 NETINFO_ITEM 并设置到焊盘上 —— 连通性以本表为准，不依赖原理图标签。
  4. 校验：每个焊盘都有网络或属于"允许悬空"列表。
  5. 预布 CC 和补偿引线，保存工程。自动布线和铺铜由 build_all.py 执行。
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import design as D  # noqa: E402
import toolchain
import footprints
import check_netlist

import pcbnew  # noqa: E402

OUT = toolchain.PROJECT
PROJ = "V1_USBC_9V"
MM = pcbnew.FromMM


# 固定板框，原点为左上角。两个接口分别朝向短边。
WIDTH, HEIGHT = 56.0, 30.0
PLACE = {
    "H1": (3.5, 3.5, 0), "H2": (52.5, 26.5, 0),
    "J1": (4.58, 15, 270), "J2": (44.5, 12.65, 180),
    "R1": (10.4, 13.75, 0), "R2": (10.4, 16.75, 0),
    "U5": (14.45, 16.55, 0), "U6": (4.5, 23.5, 0), "Q1": (6.3, 27.25, 180),
    "R31": (8.9, 1.45, 0), "R32": (9.75, 11.5, 0), "R33": (3.3, 27.05, 90),
    "R34": (10.25, 27.7, 0), "R35": (1.3, 22, 90), "R36": (13.1, 23.25, 90),
    "C12": (10.1, 9.6, 0), "C13": (9.9, 20.7, 0),
    "F1": (10.6, 5.1, 0), "D11": (17.7, 4.6, 180), "D1": (25.6, 3.25, 0),
    "C1": (13.25, 10, 90), "U1": (16.55, 10.9, 0), "C2": (17.5, 13.6, 0),
    "U2": (24, 15, 0), "L1": (25.475, 9.4, 0), "D3": (29, 15.65, 180),
    "C3": (20.9, 8.45, 90), "C4": (24.2, 12.75, 180), "C5": (28, 18.65, 180),
    "C6": (31.6, 20.5, 90), "D6": (29.9, 26.1, 180),
    "R4": (20.5, 11.25, 0), "R5": (20.85, 13.15, 0), "R6": (20.8, 15, 180),
    "C7": (18.6, 17.5, 90), "C8": (21.7, 17.55, 0),
    "U3": (19.9, 23, 0), "C9": (23.05, 22.8, 90), "R7": (17.1, 20.3, 0),
    "R8": (14.55, 20.05, 90), "R9": (17.75, 26.1, 0), "R10": (21.4, 26.1, 180),
    "R11": (24, 26.05, 90),
    "U4": (35.7, 13, 0), "C10": (32.05, 11.5, 90),
    "R12": (34.1, 19.1, 90), "R13": (36.1, 19.6, 90),
    "R14": (38.3, 19.6, 90), "R15": (40.1, 21.45, 90),
    "R16": (36.4, 8.6, 0), "R17": (42.75, 22.5, 0), "R18": (42.65, 20.55, 0),
    "C11": (37.05, 6.75, 0), "F2": (41.8, 6, 0),
    "D7": (49.2, 4.9, 0), "C15": (47.3, 21.6, 0), "R19": (51.7, 8.15, 0),
    "D9": (44.4, 24.25, 0), "R26": (44.4, 26.1, 0),
    "D10": (36.2, 24, 0), "R27": (36.2, 26.1, 0),
    "R20": (34.0, 5.75, 90), "TP5": (36.25, 3.15, 0),
    "TP1": (32, 8.1, 0), "TP2": (50.8, 22, 0),
    "TP3": (26.8, 23.1, 0), "TP4": (13.0, 2.0, 0),
}


def load_fp(name):
    p = toolchain.PROJECT / "Pedal.pretty"
    entry = footprints.name(name)
    fp = pcbnew.FootprintLoad(str(p), entry)
    if fp is None:
        raise SystemExit(f"cannot load footprint {name} from {p}")
    fp.SetFPID(pcbnew.LIB_ID("Pedal", entry))
    return fp


def check_place():
    refs = {p["ref"] for p in D.PARTS}
    missing = sorted(refs - set(PLACE))
    extra = sorted(set(PLACE) - refs)
    if missing or extra:
        raise SystemExit(f"PLACE mismatch: missing {missing} extra {extra}")


def build_board():
    board = pcbnew.CreateEmptyBoard()
    board.SetCopperLayerCount(2)
    ds = board.GetDesignSettings()
    ds.m_MinClearance = pcbnew.FromMM(0.15)
    ds.m_TrackMinWidth = pcbnew.FromMM(0.15)

    nets = {}
    nc_names = check_netlist.no_connect_names(toolchain.NETLIST)
    for name in D.POWER_NETS + sorted({n for p in D.PARTS for n in p["pins"].values()} - set(D.POWER_NETS)):
        ni = pcbnew.NETINFO_ITEM(board, name)
        board.Add(ni)
        nets[name] = ni

    # 按引用号合并多个单元（U4/U6 的 A/B/电源共用同一封装）
    merged = {}
    order = []
    for p in D.PARTS:
        r = p["ref"]
        if r not in merged:
            merged[r] = dict(p, pins=dict(p["pins"]))
            order.append(r)
        else:
            for pin, net in p["pins"].items():
                if pin in merged[r]["pins"] and merged[r]["pins"][pin] != net:
                    raise SystemExit(f"{r}.{pin}: conflicting nets")
                merged[r]["pins"][pin] = net

    for ref in order:
        p = merged[ref]
        x, y, rot = PLACE[ref]
        fp = load_fp(p["unit"])
        fp.SetReference(ref)
        fp.SetValue(p["value"])
        fp.SetField("LCSC", p["lcsc"])
        fp.GetField("LCSC").SetVisible(False)
        fp.SetPosition(pcbnew.VECTOR2I(MM(x), MM(y)))
        fp.SetOrientationDegrees(rot)
        board.Add(fp)          # 先加入板子，FindPadByNumber 才会作用于本实例
        seen = set()
        for pad in fp.Pads():
            num = pad.GetNumber()
            if num in p["pins"]:
                pad.SetNet(nets[p["pins"][num]])
                seen.add(num)
            elif (ref, num) in nc_names:
                # KiCad 为带 no_connect 的引脚分配唯一名称，供原理图/PCB 对比。
                nc = pcbnew.NETINFO_ITEM(board, nc_names[(ref, num)])
                board.Add(nc)
                pad.SetNet(nc)
            elif num:
                raise SystemExit(f"{ref}.{num}: unassigned pad")
        missing = p["pins"].keys() - seen
        if missing:
            raise SystemExit(f"{ref}: missing pads {sorted(missing)}")
    def route(ref, pin, other, terminal, width, corners=()):
        start = board.FindFootprintByReference(ref).FindPadByNumber(pin)
        end = board.FindFootprintByReference(other).FindPadByNumber(terminal)
        if start.GetNetCode() != end.GetNetCode():
            raise ValueError(f"预布线网络不符 {ref}.{pin} -> {other}.{terminal}")
        points = [start.GetPosition(), *(pcbnew.VECTOR2I(MM(x), MM(y)) for x, y in corners), end.GetPosition()]
        for a, b in zip(points, points[1:]):
            track = pcbnew.PCB_TRACK(board)
            track.SetLayer(pcbnew.F_Cu)
            track.SetStart(a)
            track.SetEnd(b)
            track.SetWidth(MM(width))
            track.SetNetCode(start.GetNetCode())
            track.SetLocked(True)
            board.Add(track)

    route("J1", "A5", "R1", "1", 0.20)
    route("J1", "B5", "R2", "1", 0.20)
    route("U2", "2", "R6", "1", 0.20)
    route("U2", "4", "D3", "2", 0.30)
    route("L1", "2", "D3", "2", 0.40)
    route("U1", "6", "C3", "1", 0.45, [(18.2375, 9.4)])
    route("C3", "1", "L1", "1", 0.45)
    route("L1", "1", "C4", "1", 0.35, [(23.95, 11.725)])
    route("C4", "1", "U2", "6", 0.30)
    route("D3", "1", "C5", "1", 0.45, [(31.0, 16.6)])
    route("U2", "3", "U2", "7", 0.25)
    route("U2", "3", "C5", "2", 0.35, [(22.97, 16.95), (24.67, 18.65)])
    # 显式向 DSN 传递安装孔及板边铜禁布范围。
    def keep_clear(points):
        zone = pcbnew.ZONE(board)
        zone.SetLayerSet(pcbnew.LSET.AllCuMask(2))
        zone.SetIsRuleArea(True)
        zone.SetDoNotAllowTracks(True)
        zone.SetDoNotAllowVias(True)
        zone.SetDoNotAllowZoneFills(True)
        zone.SetDoNotAllowFootprints(False)
        zone.SetDoNotAllowPads(False)
        poly = zone.Outline()
        poly.NewOutline()
        for x, y in points:
            poly.Append(MM(x), MM(y))
        board.Add(zone)

    for ref in ("H1", "H2"):
        x, y, _ = PLACE[ref]
        keep_clear([(x + 3 * math.cos(i * math.tau / 32), y + 3 * math.sin(i * math.tau / 32))
                    for i in range(32)])
    margin = 0.42
    for x0, y0, x1, y1 in ((0, 0, WIDTH, margin), (0, HEIGHT-margin, WIDTH, HEIGHT),
                           (0, margin, margin, HEIGHT-margin), (WIDTH-margin, margin, WIDTH, HEIGHT-margin)):
        keep_clear([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
    # EP 到底面 RTN 铜岛。焊盘内 0.30 mm 过孔需要填孔盖铜。
    via_arrays = (("U4", "RTN", [(dx, dy) for dx in (-0.55, 0.55) for dy in (-0.75, 0.75)]),
                  ("U2", "GND", [(0, -0.38), (0, 0.38)]))
    for ref, net, offsets in via_arrays:
        x, y, _ = PLACE[ref]
        for dx, dy in offsets:
            via = pcbnew.PCB_VIA(board)
            via.SetPosition(pcbnew.VECTOR2I(MM(x + dx), MM(y + dy)))
            via.SetWidth(MM(0.60))
            via.SetDrill(MM(0.30))
            via.SetNetCode(nets[net].GetNetCode())
            via.SetLocked(True)
            board.Add(via)
    add_outline(board)
    return board


def add_outline(board):
    """口面距左右板边约 0.4 / 0.7 mm。"""
    x0, y0, x1, y1 = 0, 0, MM(WIDTH), MM(HEIGHT)
    pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    for i in range(4):
        seg = pcbnew.PCB_SHAPE(board)
        seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
        seg.SetStart(pcbnew.VECTOR2I(*pts[i]))
        seg.SetEnd(pcbnew.VECTOR2I(*pts[(i + 1) % 4]))
        seg.SetLayer(pcbnew.Edge_Cuts)
        seg.SetWidth(pcbnew.FromMM(0.1))
        board.Add(seg)
    print("outline mm:", [round(v / 1e6, 1) for v in (x0, y0, x1, y1)])


def main():
    if not toolchain.NETLIST.exists():
        import gen_sch
        gen_sch.main()
    toolchain.prepare_project()
    footprints.install()
    check_place()
    board = build_board()
    path = os.path.join(OUT, PROJ + ".kicad_pcb")
    pcbnew.SaveBoard(path, board)
    print("saved", path, "footprints", len(list(board.GetFootprints())),
          "nets", board.GetNetCount())
    print("ratsnest", board.GetConnectivity().GetUnconnectedCount(False))


if __name__ == "__main__":
    main()
