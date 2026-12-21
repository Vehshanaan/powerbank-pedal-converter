"""从 design 和 layout 生成双层 PCB。功率走线、过孔和测试点均在源码中定位。"""
from pathlib import Path
import re
import shutil
import tempfile

import pcbnew as pcb

import design as D
from toolchain import HERE, PROJ, footprints, version
import layout

MM = pcb.FromMM
OUTLINE = [(0, 0), (76, 0), (76, 32), (0, 32)]
RULES = {"m_MinClearance": 0.1, "m_TrackMinWidth": 0.15, "m_ViasMinSize": 0.5,
         "m_MinThroughDrill": 0.2, "m_ViasMinAnnularWidth": 0.1, "m_HoleClearance": 0.25,
         "m_HoleToHoleMin": 0.25, "m_CopperEdgeClearance": 0.3}
DRU = """(version 1)
(rule "Rev D 2-layer"
  (constraint track_width (min 0.15mm))
  (constraint clearance (min 0.1mm))
  (constraint hole_clearance (min 0.25mm))
  (constraint hole_to_hole (min 0.25mm))
  (constraint annular_width (min 0.1mm))
  (constraint edge_clearance (min 0.3mm))
)
(rule "Rev D component plated holes"
  (condition "A.Type == 'Pad'")
  (constraint annular_width (min 0.18mm))
)
"""


def point(x, y):
    return pcb.VECTOR2I(MM(x), MM(y))


def local_library():
    return HERE / "libs/easyeda_lcsc.pretty"


def project_files(path):
    """使用项目级库表，保证在没有个人库表的机器上也能交叉检查。"""
    # KiCad 10 的 SaveBoard 不再自动创建项目文件。
    shutil.copyfile(HERE / "template.kicad_pro", path / (PROJ + ".kicad_pro"))
    (path / (PROJ + ".kicad_dru")).write_text(DRU, encoding="utf-8")
    (path / "RevD.pretty").mkdir()
    for part in D.PARTS:
        if D.footprint_id(part).startswith("RevD:"):
            shutil.copyfile(local_library() / (part["unit"] + ".kicad_mod"),
                            path / "RevD.pretty" / (part["unit"] + ".kicad_mod"))
    table = ["(fp_lib_table", "  (version 7)"]
    for lib in sorted({D.footprint_id(p).split(":")[0] for p in D.PARTS}):
        uri = ("${KIPRJMOD}/RevD.pretty" if lib == "RevD" else
               f"${{KICAD{version()}_FOOTPRINT_DIR}}/{lib}.pretty")
        table.append(f'  (lib (name "{lib}")(type "KiCad")(uri "{uri}")(options "")(descr ""))')
    (path / "fp-lib-table").write_text("\n".join(table) + "\n)\n", encoding="utf-8")


def _read_footprint(directory, name):
    fp = pcb.FootprintLoad(str(directory), name)
    if fp is None:
        raise ValueError(f"无法载入 {directory / name}")
    return fp


def load(part):
    lib, name = D.footprint_id(part).split(":")
    directory = local_library() if lib == "RevD" else footprints() / (lib + ".pretty")
    fp = _read_footprint(directory, name)
    fp.SetFPID(pcb.LIB_ID(lib, name))
    ref = part["ref"]
    fp.SetReference(ref)
    fp.SetValue(part["value"])
    fp.SetPath(pcb.KIID_PATH(f"/{D.ROOT_UUID}/{D.symbol_uuid(ref)}"))
    fp.Reference().SetVisible(False)
    fp.Value().SetVisible(False)
    fp.SetField("LCSC", part["lcsc"])
    field = fp.GetField("LCSC") if version() == "10" else fp.GetFieldByName("LCSC")
    field.SetVisible(False)
    x, y, angle = layout.PLACE[ref]
    fp.SetPosition(point(x, y))
    fp.SetOrientationDegrees(angle)
    return fp


def pad_nets(part):
    ref = part["ref"]
    return {**part["pins"], **{num: D.nc_net(r, num) for r, num in D.NC_PINS if r == ref}}


class Board:
    def __init__(self):
        self.board = pcb.CreateEmptyBoard()
        self.board.SetCopperLayerCount(2)
        title = self.board.GetTitleBlock()
        title.SetTitle("USB-C 5 V to 9 V pedal supply - review only")
        title.SetRevision("D")
        self.board.SetTitleBlock(title)
        self.board.GetDesignSettings().SetBoardThickness(MM(1.6))
        refs = {p["ref"] for p in D.PARTS}
        if refs != layout.PLACE.keys():
            raise ValueError(f"布局位号不一致 {refs ^ layout.PLACE.keys()}")
        self.nets = {}
        self.pads = {}
        for part in D.PARTS:
            ref = part["ref"]
            fp = load(part)
            self.board.Add(fp)
            names = pad_nets(part)
            if set(names) != {pad.GetNumber() for pad in fp.Pads() if pad.GetNumber()}:
                raise ValueError(f"{ref} 封装焊盘与电路引脚不一致")
            for pad in fp.Pads():
                n = pad.GetNumber()
                if not n:
                    continue
                name = names[n]
                if name not in self.nets:
                    net = pcb.NETINFO_ITEM(self.board, name)
                    self.board.Add(net)
                    self.nets[name] = net
                pad.SetNet(self.nets[name])
                self.pads[f"{ref}.{n}"] = pad

        for start, end in zip(OUTLINE, OUTLINE[1:] + OUTLINE[:1]):
            seg = pcb.PCB_SHAPE(self.board)
            seg.SetShape(pcb.SHAPE_T_SEGMENT)
            seg.SetStart(point(*start))
            seg.SetEnd(point(*end))
            seg.SetLayer(pcb.Edge_Cuts)
            seg.SetWidth(MM(0.1))
            self.board.Add(seg)

    def wire(self, name, width, *waypoints, back=False):
        def position(item):
            if not isinstance(item, str):
                return point(*item)
            pad = self.pads[item]
            if pad.GetNetname() != name:
                raise ValueError(f"{item} 预期 {name} 实际 {pad.GetNetname()}")
            return pad.GetPosition()

        start = position(waypoints[0])
        for item in waypoints[1:]:
            end = position(item)
            if end != start:
                track = pcb.PCB_TRACK(self.board)
                track.SetNet(self.nets[name])
                track.SetLayer(pcb.B_Cu if back else pcb.F_Cu)
                track.SetWidth(MM(width))
                track.SetStart(start)
                track.SetEnd(end)
                self.board.Add(track)
            start = end

    def via(self, name, x, y, *, thermal=False):
        via = pcb.PCB_VIA(self.board)
        via.SetNet(self.nets[name])
        via.SetLayerPair(pcb.F_Cu, pcb.B_Cu)
        via.SetWidth(pcb.F_Cu, MM(0.5 if thermal else 0.6))
        via.SetDrill(MM(0.2 if thermal else 0.3))
        via.SetPosition(point(x, y))
        self.board.Add(via)
        return (x, y)

    def label(self, text, x, y, height=1):
        t = pcb.PCB_TEXT(self.board)
        t.SetText(text)
        t.SetLayer(pcb.F_SilkS)
        t.SetPosition(point(x, y))
        t.SetTextSize(point(height, height))
        t.SetTextThickness(MM(height * 0.155))
        self.board.Add(t)

    def zones(self):
        for layer in (pcb.F_Cu, pcb.B_Cu):
            zone = pcb.ZONE(self.board)
            zone.SetLayer(layer)
            zone.SetNet(self.nets["GND"])
            zone.SetPadConnection(pcb.ZONE_CONNECTION_FULL)
            zone.SetLocalClearance(MM(0.18))
            zone.SetMinThickness(MM(0.16))
            outline = zone.Outline()
            outline.NewOutline()
            for x, y in OUTLINE:
                outline.Append(MM(x), MM(y))
            self.board.Add(zone)


def routed_board():
    b = Board()
    layout.route(b)
    for pos in layout.THERMAL:
        b.via("GND", *pos, thermal=True)
    for pos in layout.STITCH:
        b.via("GND", *pos)
    for label in layout.LABELS:
        b.label(*label)
    b.zones()
    return b.board


def generate(path: Path):
    path.mkdir(parents=True, exist_ok=True)
    filename = str(path / (PROJ + ".kicad_pcb"))
    project_files(path)
    # 在临时路径保存裸板，避免 KiCad 10 对同名 .pro 缓存空项目的默认规则。
    # KiCad 9 的新 BOARD 没有关联工程，直接对它执行 Fill 会崩溃。
    with tempfile.TemporaryDirectory(dir=path) as scratch:
        raw = Path(scratch) / "unfilled.kicad_pcb"
        pcb.SaveBoard(str(raw), routed_board())
        raw.replace(filename)
    board = pcb.LoadBoard(filename)
    for name, limit in RULES.items():
        if getattr(board.GetDesignSettings(), name) != MM(limit):
            raise ValueError(f"项目模板规则错误 {name}")
    pcb.ZONE_FILLER(board).Fill(board.Zones())
    pcb.SaveBoard(filename, board)
    # 释放 KiCad 10 已加载的项目，避免同进程重读后的二次铺铜崩溃。
    if version() == "10":
        board.ClearProject()
    # 9.0 的 SWIG 未绑定 PAGE_INFO。用与板框相同的自定义纸张，
    # 让顶底层 1:1 走线图在 PDF 阅读器中自动适合窗口。
    source = Path(filename)
    text = source.read_text(encoding="utf-8")
    text, replaced = re.subn(r'(?m)^(\s*)\(paper "[^"]+"[^()]*\)$',
                             r'\1(paper "User" 76 32)', text)
    if replaced != 1:
        raise ValueError("KiCad 默认图纸格式已变化，请复核 PDF 预览范围")
    source.write_text(text, encoding="utf-8")
    (path / (PROJ + ".kicad_prl")).unlink(missing_ok=True)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="仅生成 PCB 到新目录")
    parser.add_argument("directory", type=Path)
    directory = parser.parse_args().directory
    directory.mkdir(parents=True)
    generate(directory)
