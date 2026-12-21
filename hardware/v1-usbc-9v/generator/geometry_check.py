"""在 KiCad DRC 之外，检查实际板子的层叠、机械尺寸、焊盘、走线和地铜。"""
from collections import Counter
import math
from pathlib import Path
import sys

import pcbnew as pcb

import design
import gen_pcb
from toolchain import PROJ, ROOT

MM = pcb.FromMM


def xy(point):
    return point.x, point.y


def _pads(fp):
    return Counter(
        (pad.GetNumber(), pad.GetNetname(), pad.GetAttribute(), pad.GetShape(),
         pad.GetLayerSet().FmtHex(), xy(pad.GetPosition()), xy(pad.GetSize()),
         pad.GetOrientationDegrees() % 360, pad.GetDrillShape(), xy(pad.GetDrillSize()))
        for pad in fp.Pads()
    )


def _footprints(board, reference):
    actual = {fp.GetReference(): fp for fp in board.GetFootprints()}
    expected = {fp.GetReference(): fp for fp in reference.GetFootprints()}
    if actual.keys() != expected.keys() or len(actual) != len(board.GetFootprints()):
        raise ValueError(f"PCB 位号重复或不全 {actual.keys() ^ expected.keys()}")
    for part in design.PARTS:
        ref = part["ref"]
        fp, template = actual[ref], expected[ref]
        if (fp.GetLayer() != pcb.F_Cu or fp.GetFPIDAsString() != design.footprint_id(part)
                or fp.GetValue() != part["value"] or fp.GetPosition() != template.GetPosition()
                or (fp.GetOrientationDegrees() - template.GetOrientationDegrees()) % 360):
            raise ValueError(f"{ref} 封装、面别、位置、角度或元件值异常")
        if part["lcsc"] and (fp.GetFieldText("LCSC") != part["lcsc"]):
            raise ValueError(f"{ref} PCB 料号异常")
        if _pads(fp) != _pads(template):
            raise ValueError(f"{ref} 焊盘、引脚网络或钻孔与源封装不符")
    # 即使误把旧版同名连接器放回库中，也不能放行。
    for ref, sizes in {
        "J1": {"1": (.6, 1.7), "4": (.6, 1.7), "2": (.6, 1.4), "3": (.6, 1.4)},
        "J2": {"1": (.8, 3), "2": (3, .8), "3": (.8, 3)},
    }.items():
        for n, (w, h) in sizes.items():
            pad = actual[ref].FindPadByNumber(n)
            if (pad.GetAttribute() != pcb.PAD_ATTRIB_PTH or pad.GetDrillShape() != pcb.PAD_DRILL_SHAPE_OBLONG
                    or xy(pad.GetDrillSize()) != (MM(w), MM(h))):
                raise ValueError(f"{ref}.{n} 镀槽应为 {w} × {h} mm")
            ring = .25 if ref == "J1" else .40
            if xy(pad.GetSize()) != (MM(w + 2 * ring), MM(h + 2 * ring)):
                raise ValueError(f"{ref}.{n} 焊环应为 {ring} mm")


def _mechanical(board):
    """单独检查同网过孔与开窗的距离，DRC 允许同网重叠。"""
    def distance(point, box):
        x, y = xy(point)
        a, b = xy(box.GetPosition())
        w, h = xy(box.GetSize())
        return math.hypot(max(0, a - x, x - a - w), max(0, b - y, y - b - h))

    parts = [fp for fp in board.GetFootprints() if not fp.GetReference().startswith("H")]
    for ref in ("H1", "H2", "H3", "H4"):
        center = board.FindFootprintByReference(ref).GetPosition()
        for fp in parts:
            if distance(center, fp.GetBoundingBox(False, False)) < MM(3):
                raise ValueError(f"{fp.GetReference()} 侵入 {ref} 上盖立柱预留区")
    openings = [(fp.GetReference(), pad) for fp in parts for pad in fp.Pads()
                if pad.IsOnLayer(pcb.F_Mask)]
    thermal = Counter()
    for via in board.GetTracks():
        if not isinstance(via, pcb.PCB_VIA):
            continue
        for ref, pad in openings:
            gap = distance(via.GetPosition(), pad.GetBoundingBox()) - via.GetDrillValue() / 2
            if gap < MM(.10):
                pin = f"{ref}.{pad.GetNumber()}"
                if (pin not in ("U2.7", "U4.25") or via.GetDrillValue() != MM(.2)
                        or via.GetNetname() != "GND" or gap >= 0):
                    raise ValueError(f"过孔靠近或进入 {pin} 阻焊开窗")
                thermal[pin] += 1
    if thermal != {"U2.7": 2, "U4.25": 4}:
        raise ValueError(f"裸焊盘散热过孔数量错误 {thermal}")


def _edges(board):
    edges = []
    for item in board.GetDrawings():
        if item.GetLayer() == pcb.Edge_Cuts:
            if not isinstance(item, pcb.PCB_SHAPE) or item.GetShape() != pcb.SHAPE_T_SEGMENT:
                raise ValueError("板框含不支持的图形")
            edges.append((xy(item.GetStart()), xy(item.GetEnd()), item.GetWidth()))
    return Counter(edges)


def _tracks(board):
    entries = []
    for item in board.GetTracks():
        name = item.GetNetname()
        if isinstance(item, pcb.PCB_VIA):
            entries.append((name, "via", xy(item.GetPosition()), item.GetDrillValue(),
                            item.GetWidth(pcb.F_Cu), item.TopLayer(), item.BottomLayer()))
        elif type(item) is pcb.PCB_TRACK and item.GetLayer() in (pcb.F_Cu, pcb.B_Cu):
            entries.append((name, "line", xy(item.GetStart()), xy(item.GetEnd()),
                            item.GetLayer(), item.GetWidth()))
        else:
            raise ValueError(f"{name} 有非预期的铜层或线段")
    return Counter(entries)


def _zones(board):
    zones = list(board.Zones())
    if len(zones) != 2 or {z.GetLayer() for z in zones} != {pcb.F_Cu, pcb.B_Cu}:
        raise ValueError("必须保留正反两面的 GND 铜区")
    for z in zones:
        if z.GetIsRuleArea() or z.GetNetname() != "GND" or not z.HasFilledPolysForLayer(z.GetLayer()):
            raise ValueError("GND 铜区未填充或网络错误")
        if z.GetLayer() == pcb.B_Cu and z.GetFilledArea() < .9 * MM(76) * MM(32):
            raise ValueError("底面地铜覆盖不足板面积的 90%")
    # KiCad 9 CLI 不会自动重新铺铜。只在内存中重填并对照，防止导出旧填充。
    def copper():
        return [z.GetFilledPolysList(z.GetLayer()).Format() for z in zones]

    saved = copper()
    pcb.ZONE_FILLER(board).Fill(board.Zones())
    if saved != copper():
        raise ValueError("保存的 GND 铺铜已过期，请完整重建")


def check(board):
    if board is None or board.GetCopperLayerCount() != 2:
        raise ValueError("只允许双层板，禁止丢弃内层铜")
    settings = board.GetDesignSettings()
    if settings.GetBoardThickness() != MM(1.6):
        raise ValueError("板厚必须为 1.6 mm")
    for name, value in gen_pcb.RULES.items():
        if getattr(settings, name) != MM(value):
            raise ValueError(f"设计规则不符 {name} 应为 {value} mm")
    reference = gen_pcb.routed_board()
    def labels(source):
        return Counter((t.GetText(), t.GetLayer(), xy(t.GetPosition())) for t in source.GetDrawings()
                       if isinstance(t, pcb.PCB_TEXT))
    if board.GetTitleBlock().GetRevision() != "D" or labels(board) != labels(reference):
        raise ValueError("丝印与布局源不符，请核对版本、测试点及极性")
    if _edges(board) != _edges(reference):
        raise ValueError("板框与 Rev D 不一致")
    _footprints(board, reference)
    _mechanical(board)
    if _tracks(board) != _tracks(reference):
        raise ValueError("走线或过孔与布局源不一致，请核对 U2/U4 六处散热过孔")
    _zones(board)


if __name__ == "__main__":
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / PROJ / (PROJ + ".kicad_pcb")
    check(pcb.LoadBoard(str(path.resolve())))
    print("Rev D 几何复核通过。请另行运行 release.py 检查 DRC 和原理图一致性。")
