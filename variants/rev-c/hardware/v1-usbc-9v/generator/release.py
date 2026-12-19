"""检查同一份工程的网表、PCB 和 DRC 后导出仅供审阅的制造文件。"""
import csv
import math
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

import pcbnew

import assembly_map
import check_netlist
import design
import footprints
import electrical_checks
import gen_pcb
import toolchain as tc


def check_footprint(fp, unit):
    ref = fp.GetReference()
    if fp.GetLayer() != pcbnew.F_Cu:
        raise SystemExit(f"Rev C 仅支持顶面装配，检查 {ref} 的安装面")
    if fp.GetFPIDAsString() != "Pedal:" + footprints.name(unit):
        raise SystemExit(f"PCB 与 BOM 封装不一致 {ref}")
    source = footprints.source(unit)
    library_fp = pcbnew.FootprintLoad(str(source.parent), source.stem)
    if library_fp is None or fp.FootprintNeedsUpdate(library_fp):
        raise SystemExit(f"PCB 封装与当前源库不一致 {ref}: {source.name}")


def check_geometry(board):
    # 制造包只绘制外层铜，外壳按 1.6 mm 标称板厚定位。
    if board.GetCopperLayerCount() != 2 or set(board.GetEnabledLayers().CuStack()) != {pcbnew.F_Cu, pcbnew.B_Cu}:
        raise SystemExit("Rev C 制造包只支持双层板，检测到不匹配的铜层")
    if board.GetDesignSettings().GetBoardThickness() != pcbnew.FromMM(1.6):
        raise SystemExit("Rev C 外壳和制造说明要求标称板厚 1.6 mm")

    width, height = pcbnew.FromMM(gen_pcb.WIDTH), pcbnew.FromMM(gen_pcb.HEIGHT)
    points = [(0, 0), (width, 0), (width, height), (0, height)]
    wanted = {frozenset((a, b)) for a, b in zip(points, points[1:] + points[:1])}
    edges = [d for d in board.GetDrawings() if d.GetLayer() == pcbnew.Edge_Cuts]
    for edge in edges:
        if not isinstance(edge, pcbnew.PCB_SHAPE) or edge.GetShape() != pcbnew.SHAPE_T_SEGMENT:
            raise SystemExit("Rev C 板框须为四条直线")
        a, b = edge.GetStart(), edge.GetEnd()
        wanted.discard(frozenset(((a.x, a.y), (b.x, b.y))))
    if len(edges) != 4 or wanted:
        raise SystemExit("PCB 板框与外壳尺寸不符")


def check_thermal_vias(board):
    # 制造说明明确列出了填孔坐标。校验板文件时 Y 轴向下。
    specs = (
        ("U2", "7", "GND", [(24, 14.62), (24, 15.38)]),
        ("U4", "25", "RTN", [(35.15, 12.25), (35.15, 13.75), (36.25, 12.25), (36.25, 13.75)]),
    )
    vias = [track for track in board.GetTracks() if isinstance(track, pcbnew.PCB_VIA)]
    planes = [zone for zone in board.Zones()
              if not zone.GetIsRuleArea() and zone.GetLayerSet().Contains(pcbnew.B_Cu)]
    for ref, pin, net, coords in specs:
        pad = board.FindFootprintByReference(ref).FindPadByNumber(pin)
        expected = {(pcbnew.FromMM(x), pcbnew.FromMM(y)) for x, y in coords}
        for via in vias:
            pos = via.GetPosition()
            if not pad.HitTest(pos):
                continue
            if ((pos.x, pos.y) not in expected or via.GetNetname() != net
                    or via.GetViaType() != pcbnew.VIATYPE_THROUGH
                    or via.GetDrillValue() != pcbnew.FromMM(0.30)
                    or any(via.GetWidth(layer) != pcbnew.FromMM(0.60) for layer in (pcbnew.F_Cu, pcbnew.B_Cu))):
                raise SystemExit(f"{ref} 散热过孔与填孔清单不一致")
            if not any(zone.GetNetname() == net and zone.HitTestFilledArea(pcbnew.B_Cu, pos)
                       for zone in planes):
                raise SystemExit(f"{ref} 散热过孔未接到底层 {net} 铜区")
            expected.remove((pos.x, pos.y))
        if expected:
            raise SystemExit(f"{ref} 散热焊盘缺少指定的 {net} 过孔")


def check_board(netlist):
    board = pcbnew.LoadBoard(str(tc.PCB))
    check_geometry(board)
    expected = {p["ref"]: p for p in design.PARTS}
    found = set()
    nc_names = check_netlist.no_connect_names(netlist)
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        if ref not in expected or ref in found:
            raise SystemExit(f"PCB 位号异常 {ref}")
        part = expected[ref]
        check_footprint(fp, part["unit"])
        if fp.GetValue() != part["value"]:
            raise SystemExit(f"PCB 与设计值不一致 {ref}")
        if fp.GetFieldText("LCSC") != part["lcsc"]:
            raise SystemExit(f"PCB 与采购料号不一致 {ref}")
        found.add(ref)
        seen = set()
        for pad in fp.Pads():
            number = pad.GetNumber()
            if number:
                seen.add(number)
            expected_net = part["pins"].get(number, nc_names.get((ref, number), ""))
            if pad.GetNetname() != expected_net:
                raise SystemExit(f"PCB 焊盘网络不一致 {ref}.{number}")
        if part["pins"].keys() - seen:
            raise SystemExit(f"PCB 缺少焊盘 {ref}")
    if found != expected.keys():
        raise SystemExit(f"PCB 缺少器件 {sorted(expected.keys() - found)}")
    for ref in ("H1", "H2", "J1", "J2", "D9", "D10"):
        fp = board.FindFootprintByReference(ref)
        x, y, angle = gen_pcb.PLACE[ref]
        if (fp is None or fp.GetPosition() != pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))
                or abs((fp.GetOrientationDegrees() - angle + 180) % 360 - 180) > 0.001):
            raise SystemExit(f"PCB 与外壳基准不符 {ref}")
    return board


def export(directory):
    cli = tc.kicad_cli()
    gerber = directory / "gerber"
    gerber.mkdir()
    layers = "F.Cu,B.Cu,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,F.Mask,B.Mask,F.Fab,B.Fab,Edge.Cuts"
    for args in (
        ["gerbers", "-l", layers, "-o", gerber],
        ["drill", "--format", "excellon", "--excellon-units", "mm", "--excellon-separate-th", "--generate-map",
         "--map-format", "gerberx2", "-o", gerber],
        ["pos", "--format", "csv", "--units", "mm", "--side", "both", "--exclude-dnp",
         "-o", directory / (tc.NAME + "-pos.csv")],
    ):
        subprocess.run([cli, "pcb", "export", *args, tc.PCB], check=True)
    for suffix in ("F_Cu.gtl", "B_Cu.gbl", "F_Mask.gts", "B_Mask.gbs", "F_Paste.gtp", "B_Paste.gbp",
                   "F_Silkscreen.gto", "B_Silkscreen.gbo", "F_Fab.gbr", "B_Fab.gbr", "Edge_Cuts.gm1"):
        if not (gerber / f"{tc.NAME}-{suffix}").stat().st_size:
            raise ValueError(f"空 Gerber 层 {suffix}")
    for pattern in ("*-PTH.drl", "*-NPTH.drl", "*drl_map.gbr", "*.gbrjob"):
        if not any(p.stat().st_size for p in gerber.glob(pattern)):
            raise ValueError(f"缺少导出文件 {pattern}")

    fab_suffixes = {".gtl", ".gbl", ".gts", ".gbs", ".gtp", ".gbp", ".gto", ".gbo", ".gm1", ".drl"}
    with ZipFile(directory / "RevC-PCB.zip", "w", ZIP_DEFLATED) as archive:
        for path in sorted(gerber.iterdir()):
            if path.suffix in fab_suffixes:
                archive.write(path, path.name)


def assembly_files(directory, board):
    parts = {p["ref"]: p for p in design.PARTS if p["lib"] not in design.NON_ASSEMBLED}
    pos = directory / (tc.NAME + "-pos.csv")
    with pos.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    if len(rows) != len(parts) or {row["Ref"] for row in rows} != parts.keys():
        raise ValueError("坐标与 BOM 位号不一致")
    for row in rows:
        ref = row["Ref"]
        fp = board.FindFootprintByReference(ref)
        point = fp.GetPosition()
        # KiCad CSV 的 +Y 向上，PCB 内部坐标的 +Y 向下。
        if (row["Side"] != "top" or row["Val"] != parts[ref]["value"]
                or row["Package"] != footprints.name(parts[ref]["unit"])
                or not math.isclose(float(row["PosX"]), pcbnew.ToMM(point.x), abs_tol=1e-6)
                or not math.isclose(float(row["PosY"]), -pcbnew.ToMM(point.y), abs_tol=1e-6)
                or not math.isclose(math.remainder(float(row["Rot"]) - fp.GetOrientationDegrees(), 360),
                                    0, abs_tol=1e-6)):
            raise ValueError(f"坐标文件与实际 PCB 不一致 {ref}")
    groups = {}
    for p in parts.values():
        if not p["lcsc"]:
            raise ValueError(f"缺少料号 {p['ref']}")
        groups.setdefault((p["value"], footprints.name(p["unit"]), p["lcsc"]), []).append(p["ref"])
    # 首件使用 R20 不贴装的配套 BOM/CPL；独立保护级通过后再手焊连接。
    for label, omitted in (("SMT", {"J2"}), ("FIRST-SMT", {"J2", "R20"})):
        with (directory / f"RevC-{label}-CPL.csv").open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
            for row in rows:
                if row["Ref"] not in omitted:
                    writer.writerow([row["Ref"], row["PosX"], row["PosY"], row["Side"].title(), row["Rot"]])
        with (directory / f"RevC-{label}-BOM.csv").open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
            for (value, fp, lcsc), refs in groups.items():
                smt = [ref for ref in refs if ref not in omitted]
                if smt:
                    writer.writerow([value, ",".join(smt), fp, lcsc])
    with (directory / (tc.NAME + "-bom.csv")).open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["Comment", "Designator", "Footprint", "LCSC"])
        for (value, fp, lcsc), refs in groups.items():
            writer.writerow([value, ",".join(refs), fp, lcsc])


def engineering_archive(review):
    repo = tc.ROOT.parents[1]
    documents = (
        "docs/03-原理设计/20261211 Rev C 设计与阈值.md",
        "docs/05-PCB与下单/20261211 Rev C 打样与外壳.md",
        "docs/06-测试与验收/20261211 Rev C 首件验收.md",
    )
    # 在本轮临时区组包；失败时不替换任何已交付的候选。
    with ZipFile(review.parent / "RevC-engineering.zip", "w", ZIP_DEFLATED) as package:
        for file in sorted(review.iterdir()):
            if file.is_file():
                package.write(file, "manufacturing/" + file.name)
        for name in (tc.NAME+".kicad_pro", tc.NAME+".kicad_dru", tc.PCB.name, tc.NAME+".kicad_sch",
                     "Pedal.kicad_sym", "fp-lib-table", "sym-lib-table", "erc.rpt", "drc.rpt"):
            package.write(tc.PROJECT / name, "KiCad/" + name)
        for file in sorted((tc.PROJECT / "Pedal.pretty").glob("*.kicad_mod")):
            package.write(file, "KiCad/Pedal.pretty/" + file.name)
        for name in ("rev-c.scad", "rev-c-base.stl", "rev-c-lid.stl", "rev-c-assembly.png"):
            file = tc.ROOT / "enclosure" / name
            package.write(file, file.relative_to(repo).as_posix())
        for name in documents:
            package.write(repo / name, name)
        package.writestr("simulation/RevC-U2-load-step.cir", electrical_checks.boost_step_bench())
        package.write(tc.GENERATOR / "prepare_ngspice.py", "simulation/prepare_ngspice.py")
        package.writestr("READ-ME.txt",
                         "Rev C 工程候选。尚无硬件实测，暂停下单与连接效果器。\n"
                         "KiCad/ 是可直接打开的工程和 ERC/DRC 报告。manufacturing/ 内的 RevC-PCB.zip 供板厂 DFM 复核。\n"
                         "首件请配对使用 RevC-FIRST-SMT-BOM.csv 和 RevC-FIRST-SMT-CPL.csv，R20 不贴、J2 手焊。普通 SMT 配对文件含 R20。\n"
                         "docs/ 包含电路边界、安装说明、假负载验收表。hardware/ 下有绝缘外壳 CAD 和 STL。\n"
                         "simulation/ 提供 U2 试验网表与本地转换脚本，使用前请读设计与阈值文档。\n")
    (review.parent / "RevC-engineering.zip").rename(review / "RevC-engineering.zip")


def main():
    # 对本次生成的工程重新导出网表，将同一份铺铜结果用于 DRC 和 Gerber。
    cli = tc.kicad_cli()
    sch = tc.PROJECT / (tc.NAME + ".kicad_sch")
    if not sch.is_file() or not tc.PCB.is_file():
        raise SystemExit(f"当前构建缺少原理图或 PCB：{tc.PROJECT}")
    with tempfile.TemporaryDirectory(prefix=".export-", dir=tc.BUILD) as temp:
        stage = Path(temp)
        netlist = stage / "actual.net"
        subprocess.run([cli, "sch", "export", "netlist", "--format", "kicadsexpr",
                        "-o", netlist, sch], check=True)
        if check_netlist.check(netlist):
            raise SystemExit("原理图与设计不一致")
        subprocess.run([cli, "sch", "erc", "--exit-code-violations",
                        "-o", tc.PROJECT / "erc.rpt", sch], check=True)
        electrical_checks.quantities()
        board = check_board(netlist)
        subprocess.run([cli, "pcb", "drc", "--refill-zones", "--save-board", "--schematic-parity", "--exit-code-violations",
                        "-o", tc.PROJECT / "drc.rpt", tc.PCB], check=True)
        # 读取 CLI 最终保存的铺铜结果，避免用旧的填充缓存判断热连接。
        board = pcbnew.LoadBoard(str(tc.PCB))
        check_thermal_vias(board)
        review = stage / "review"
        review.mkdir()
        export(review)
        assembly_files(review, board)
        assembly_map.write_map(board, review / "RevC-placement.svg")
        subprocess.run([cli, "sch", "export", "pdf", "-o", review / "RevC-schematic.pdf", sch], check=True)
        (review / "README.txt").write_text("Rev C 工程审阅稿，尚无样板验收。仅用于设计/制造评审，不可连接效果器。\n", encoding="utf-8")
        engineering_archive(review)
        target = tc.BUILD / ("review-" + stage.name.removeprefix(".export-"))
        review.rename(target)
        print("审阅文件", target)


if __name__ == "__main__":
    main()
