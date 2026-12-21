"""仅为通过独立复核的 Rev D 工程生成审阅资料。任何失败都不得替换上一份包。"""
import csv
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile

import pcbnew

import assembly
import check_netlist
import design
import electrical_checks
import gen_pcb
import geometry_check
import toolchain

PROJ = toolchain.PROJ
LAYERS = {
    "F.Cu": "Copper,L1,Top", "B.Cu": "Copper,L2,Bot",
    "F.Mask": "SolderMask,Top", "B.Mask": "SolderMask,Bot",
    "F.Silkscreen": "Legend,Top", "B.Silkscreen": "Legend,Bot",
    "F.Paste": "SolderPaste,Top", "Edge.Cuts": "Profile",
}
VARIANTS = {"": set(), "-smt": {"J2"}, "-first": {"J2", "R20"}}
BOM_HEADER = ["Comment", "Designator", "Footprint", "LCSC Part #"]
CPL_HEADER = ["Designator", "Mid X", "Mid Y", "Layer", "Rotation"]


def run(*args):
    subprocess.run([toolchain.KCLI, *args], check=True, timeout=300)


def _json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _check_rules(project, rules):
    if rules.read_text(encoding="utf-8-sig") != gen_pcb.DRU:
        raise ValueError("项目自定义规则与 gen_pcb.DRU 不一致")
    data = _json(project)
    drc = data["board"]["design_settings"]
    erc = data.get("erc", {})
    if drc["drc_exclusions"] != [] or erc.get("erc_exclusions", []) != []:
        raise ValueError("工程存在 DRC 或 ERC 排除项")
    # KiCad 的 --severity-all 不会重新启用已在工程内设为 ignore 的规则。
    defaults = {"footprint_filters_mismatch", "footprint_type_mismatch", "missing_courtyard",
                "npth_inside_courtyard", "pth_inside_courtyard", "track_not_centered_on_via"}
    required = {"clearance", "shorting_items", "unconnected_items", "footprint_symbol_mismatch",
                "track_width", "invalid_outline", "lib_footprint_mismatch"}
    levels = drc["rule_severities"]
    if not required <= levels.keys():
        raise ValueError(f"缺少 DRC 检查配置 {sorted(required - levels.keys())}")
    for entries, allowed in ((levels, defaults), (erc.get("rule_severities", {}), set())):
        for key, value in entries.items():
            if value not in ("warning", "error") and not (value == "ignore" and key in allowed):
                raise ValueError(f"工程修改了检查级别 {key}={value}")


def _require(path, start, end):
    data = path.read_bytes().strip()
    if not data.startswith(start) or not data.endswith(end):
        raise ValueError(f"导出文件不完整或格式错误 {path.name}")


def _check_report(path, kind):
    data = _json(path)
    if kind == "erc":
        if not data["sheets"] or any(s["violations"] != [] for s in data["sheets"]):
            raise ValueError(f"ERC 未通过 {path}")
    else:
        for key in ("violations", "unconnected_items", "schematic_parity"):
            if data[key] != []:
                raise ValueError(f"DRC {key} 未通过 {path}")


def _reports(pcb, sch, reports):
    reports.mkdir()
    for kind, src, opts in (("erc", sch, []), ("drc", pcb, ["--schematic-parity"])):
        path = reports / f"{kind}.json"
        try:
            run("sch" if kind == "erc" else "pcb", kind, *opts, "--severity-all",
                "--exit-code-violations", "--format", "json", "-o", path, src)
            _check_report(path, kind)
        except (ValueError, subprocess.CalledProcessError):
            if path.exists():  # 临时目录会被清理，把诊断留在构建日志中
                print(path.read_text(encoding="utf-8-sig")[:6000])
            raise

    netlist = reports / f"{PROJ}_netlist.net"
    run("sch", "export", "netlist", "--format", "kicadsexpr", "-o", netlist, sch)
    # 仅去掉本机工作目录，不把用户名、随机暂存路径写入资料。
    text = netlist.read_text(encoding="utf-8-sig")
    text = re.sub(r'\(source "[^"\n]*"\)', f'(source "{sch.name}")', text, count=1)
    text = re.sub(r'\(uri "[^"\n]*[/\\]RevD\.kicad_sym"\)', '(uri "RevD.kicad_sym")', text)
    netlist.write_text(text, encoding="utf-8")
    check_netlist.check(netlist)


def _verify_gerbers(folder):
    job = _json(folder / f"{PROJ}-job.gbrjob")
    specs = job["GeneralSpecs"]
    if specs["ProjectId"]["Revision"] != "D":
        raise ValueError("Gerber job 缺少 Rev D 版本标记")
    if specs["LayerNumber"] != 2 or specs["BoardThickness"] != 1.6:
        raise ValueError("Gerber job 应为 1.6 mm 双层板")
    entries = job["FilesAttributes"]
    if sorted(e["FileFunction"] for e in entries) != sorted(LAYERS.values()):
        raise ValueError("Gerber job 图层不全或重复")
    for entry in entries:
        function = entry["FileFunction"]
        path = folder / entry["Path"]
        if path.parent != folder:
            raise ValueError(f"Gerber 路径异常 {path}")
        _require(path, b"%TF.", b"M02*")
        text = path.read_text(encoding="utf-8")
        # Gerber X2 的 Soldermask / Paste 与 job 用词略有区别。
        expected = function.replace("SolderPaste", "Paste").replace("SolderMask", "Soldermask")
        if f"%TF.FileFunction,{expected}*" not in text and not (
                function == "Profile" and "%TF.FileFunction,Profile,NP*" in text):
            raise ValueError(f"{path.name} 图层标识与 job 不一致")
        if function != "Legend,Bot" and not re.search(r"D0[13]\*", text):
            raise ValueError(f"{path.name} 图层无有效图形")


def _board_holes(board, plated):
    """按绝对坐标列出每个圆孔和轴向槽孔的中心与长宽，单位 mm。"""
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            attr = pcbnew.PAD_ATTRIB_PTH if plated else pcbnew.PAD_ATTRIB_NPTH
            if pad.GetAttribute() != attr:
                continue
            x, y = pcbnew.ToMM(pad.GetPosition())
            w, h = pcbnew.ToMM(pad.GetDrillSize())
            if w != h and pad.GetOrientationDegrees() % 90:
                raise ValueError(f"{fp.GetReference()} 存在非轴向槽孔")
            if pad.GetOrientationDegrees() % 180:
                w, h = h, w
            yield x, -y, w, h
    if plated:
        for item in board.GetTracks():
            if isinstance(item, pcbnew.PCB_VIA):
                x, y = pcbnew.ToMM(item.GetPosition())
                d = pcbnew.ToMM(item.GetDrillValue())
                yield x, -y, d, d


def _verify_drill(path, holes):
    """检查 KiCad 公制 Excellon/G85 的孔型、数量、刀径、位置、槽长和方向。"""
    _require(path, b"M48", b"M30")
    text = path.read_text(encoding="utf-8")
    if "\nMETRIC\n" not in text:
        raise ValueError(f"{path.name} 钻孔单位错误")
    tools = dict(re.findall(r"^(T\d+)C([\d.]+)$", text, re.M))
    expected = list(holes)
    diameter = None
    for line in text.splitlines():
        if line in tools:
            diameter = float(tools[line])
        elif line.startswith("X"):
            match = re.fullmatch(r"X([-\d.]+)Y([-\d.]+)(?:G85X([-\d.]+)Y([-\d.]+))?", line)
            if not match or diameter is None:
                raise ValueError(f"{path.name} 无法识别孔 {line}")
            x, y, u, v = match.groups()
            x, y, u, v = map(float, (x, y, u or x, v or y))
            actual = ((x + u) / 2, (y + v) / 2, diameter + abs(u - x), diameter + abs(v - y))
            for i, hole in enumerate(expected):
                # Excellon 保留三位小数，长槽两端分别取整。
                if all(abs(a - b) <= 0.0015 for a, b in zip(hole, actual)):
                    expected.pop(i)
                    break
            else:
                raise ValueError(f"{path.name} 多余或错误孔 {actual}")
    if expected:
        raise ValueError(f"{path.name} 钻孔缺失 {expected}")


def _first_paste(text, board):
    """限定 KiCad X2、mm 4.6、纯闪光的顶层锡膏，保留光圈和所有非 R20 指令。"""
    if not all(marker in text for marker in ("%FSLAX46Y46*%", "%MOMM*%", "%TF.FileFunction,Paste,Top*%")):
        raise ValueError("钢网单位或图层异常")
    expected = Counter((fp.GetReference(), p.GetPosition().x, -p.GetPosition().y)
                       for fp in board.GetFootprints() for p in fp.Pads() if p.IsOnLayer(pcbnew.F_Paste))

    def flashes(source):
        found = Counter()
        ref = None
        for line in source.splitlines():
            if line.startswith("%TO.C,") and line.endswith("*%"):
                ref = line[6:-2]
            elif line == "%TD*%":
                ref = None
            elif line.startswith(("X", "Y", "G36", "G37")) or line.endswith(("D01*", "D02*", "D03*")):
                match = re.fullmatch(r"X(-?\d+)Y(-?\d+)D03\*", line)
                if not ref or not match:
                    raise ValueError(f"钢网出现非预期开口 {line}")
                found[ref, int(match[1]), int(match[2])] += 1
        return found

    if flashes(text) != expected:
        raise ValueError("常规钢网与 PCB 的锡膏焊盘不符")
    first, count = re.subn(r"(?m)^%TO.C,R20\*%\n(?:X-?\d+Y-?\d+D03\*\n){2}%TD\*%\n", "", text)
    wanted = Counter({key: n for key, n in expected.items() if key[0] != "R20"})
    if count != 1 or flashes(first) != wanted or sum(expected.values()) - sum(wanted.values()) != 2:
        raise ValueError("首件钢网必须且只能去掉 R20 的两个开口")
    return first


def _fabrication(pcb, board, destination):
    folder = destination / "gerber"
    folder.mkdir()
    output = str(folder) + os.sep
    run("pcb", "export", "gerbers", "-l", ",".join(LAYERS), "-o", output, pcb)
    _verify_gerbers(folder)
    stencil = destination / "first-stencil"
    stencil.mkdir()
    paste = (folder / f"{PROJ}-F_Paste.gtp").read_text(encoding="utf-8")
    (stencil / "RevD-first-F_Paste.gtp").write_bytes(_first_paste(paste, board).encode("utf-8"))
    run("pcb", "export", "drill", "--format", "excellon", "--excellon-units", "mm",
        "--excellon-separate-th", "--excellon-oval-format", "alternate",
        "--generate-map", "--map-format", "pdf", "-o", output, pcb)
    for kind in ("PTH", "NPTH"):
        _verify_drill(folder / f"{PROJ}-{kind}.drl", _board_holes(board, kind == "PTH"))
        drawing = folder / f"{PROJ}-{kind}-drl_map.pdf"
        _require(drawing, b"%PDF-", b"%%EOF")
        drawing.rename(destination / drawing.name)


def _ref_order(ref):
    prefix, number = re.fullmatch(r"([A-Z]+)(\d+)", ref).groups()
    return prefix, int(number)


def _materials(board):
    """仅孔位和裸测试点免装。其余位号不可因缺失料号或封装属性而静默漏贴。"""
    fps = {fp.GetReference(): fp for fp in board.GetFootprints()}
    if len(fps) != len(board.GetFootprints()) or len(fps) != len(design.PARTS):
        raise ValueError("PCB 位号重复或数量不一致")
    materials = {}
    for part in design.PARTS:
        ref = part["ref"]
        fp = fps.pop(ref)
        if re.fullmatch(r"(?:TP|H)\d+", ref):
            continue
        if not re.fullmatch(r"C[1-9]\d*", part["lcsc"]):
            raise ValueError(f"{ref} 缺少有效立创料号")
        if fp.IsDNP() or fp.IsExcludedFromBOM() or fp.IsExcludedFromPosFiles() or fp.IsFlipped():
            raise ValueError(f"{ref} 必须为正面装配且可导出")
        if fp.GetValue() != part["value"] or fp.GetFPIDAsString() != design.footprint_id(part):
            raise ValueError(f"{ref} PCB 与设计值或封装不一致")
        materials[ref] = fp, (part["value"], str(fp.GetFPID().GetLibItemName()), part["lcsc"])
    if not {"J1", "J2", "R20"} <= materials.keys():
        raise ValueError("缺少 J1/J2/R20，无法生成装配变体")
    return materials


def _check_position(fp, x, y, angle, side):
    px, py = pcbnew.ToMM(fp.GetPosition())
    if not (side.lower() == "top" and abs(float(x) - px) < 1e-5 and abs(float(y) + py) < 1e-5
            and abs(math.remainder(float(angle) - fp.GetOrientationDegrees(), 360)) < 1e-5):
        raise ValueError(f"{fp.GetReference()} 坐标、角度或面别与 PCB 不符")


def _read_positions(path, materials):
    positions = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            ref = row["Ref"]
            if re.fullmatch(r"(?:TP|H)\d+", ref):
                continue
            if ref not in materials or ref in positions:
                raise ValueError(f"坐标表多余或重复位号 {ref}")
            fp, (value, package, _) = materials[ref]
            if row["Val"] != value or row["Package"] != package:
                raise ValueError(f"{ref} 坐标表元件值或封装与 PCB 不符")
            x, y, angle = row["PosX"], row["PosY"], row["Rot"]
            _check_position(fp, x, y, angle, row["Side"])
            positions[ref] = [ref, x, y, "Top", f"{float(angle) % 360:g}"]
    if materials.keys() != positions.keys():
        raise ValueError(f"坐标表缺少位号 {materials.keys() - positions.keys()}")
    return positions


def _verify_tables(bom, cpl, materials, refs):
    remaining = set(refs)
    with bom.open(encoding="utf-8-sig", newline="") as f:
        rows = csv.reader(f)
        if next(rows) != BOM_HEADER:
            raise ValueError("BOM 表头错误")
        for value, names, package, code in rows:
            for ref in names.split(","):
                if ref not in remaining or materials[ref][1] != (value, package, code):
                    raise ValueError(f"BOM 位号或物料错误 {ref}")
                remaining.remove(ref)
    if remaining:
        raise ValueError(f"BOM 缺少位号 {remaining}")
    remaining = set(refs)
    with cpl.open(encoding="utf-8-sig", newline="") as f:
        rows = csv.reader(f)
        if next(rows) != CPL_HEADER:
            raise ValueError("CPL 表头错误")
        for ref, x, y, side, rotation in rows:
            if ref not in remaining:
                raise ValueError(f"CPL 多余或重复位号 {ref}")
            _check_position(materials[ref][0], x, y, rotation, side)
            remaining.remove(ref)
    if remaining:
        raise ValueError(f"CPL 缺少位号 {remaining}")


def _tables(pcb, board, destination):
    materials = _materials(board)
    raw = destination / f"{PROJ}-pos.csv"
    run("pcb", "export", "pos", "--format", "csv", "--units", "mm", "--side", "both",
        "--exclude-dnp", "-o", raw, pcb)
    positions = _read_positions(raw, materials)
    raw.unlink()
    for suffix, omit in VARIANTS.items():
        refs = sorted(materials.keys() - omit, key=_ref_order)
        groups = {}
        for ref in refs:
            groups.setdefault(materials[ref][1], []).append(ref)
        bom = destination / f"{PROJ}{suffix}-bom.csv"
        cpl = destination / f"{PROJ}{suffix}-cpl.csv"
        with bom.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(BOM_HEADER)
            for (value, package, code), names in groups.items():
                writer.writerow([value, ",".join(names), package, code])
        with cpl.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(CPL_HEADER)
            writer.writerows(positions[ref] for ref in refs)
        _verify_tables(bom, cpl, materials, refs)
        print(f"{bom.name} 和 {cpl.name} 复核通过，共 {len(refs)} 个位号")
    return len(materials)


def _previews(pcb, sch, board, destination):
    schematic = destination / "schematic.pdf"
    preview = destination / "preview.pdf"
    image = destination / "preview.png"
    run("sch", "export", "pdf", "-o", schematic, sch)
    run("pcb", "export", "pdf", "--mode-single", "-l", "F.Cu,F.Silkscreen,Edge.Cuts",
        "-o", preview, pcb)
    bottom = destination / "bottom.pdf"
    run("pcb", "export", "pdf", "--mode-single", "-l", "B.Cu,B.Silkscreen,Edge.Cuts",
        "-o", bottom, pcb)
    _require(bottom, b"%PDF-", b"%%EOF")
    run("pcb", "render", "--side", "top", "--width", "1800", "--height", "900",
        "--zoom", "1.75", "--quality", "basic", "--background", "transparent", "-o", image, pcb)
    _require(schematic, b"%PDF-", b"%%EOF")
    _require(preview, b"%PDF-", b"%%EOF")
    _require(image, b"\x89PNG\r\n\x1a\n", b"IEND\xaeB\x60\x82")
    assembly.draw(board, destination / "assembly.svg")


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _manifest(destination, count, inputs):
    (destination / "README.md").write_text(f"""# Rev D 设计审阅包 · 暂停投板

**请勿下单、上电或连接效果器。** 静态检查无法验证保护动作、实际极性、噪声、温升和器件选型。
目标为 USB-C 5 V 输入、非隔离、9 V 中心负单口输出，额定负载目标上限 200 mA。

- 完整装配表 {PROJ}-bom.csv 与 {PROJ}-cpl.csv 含 {count} 个位号，包含 J2 通孔件。
- 常规 SMT 表文件名含 -smt-，共 {count - 1} 个位号，排除 J2。J1 信号脚贴片，外壳固定脚另需通孔焊接。
- 首件 SMT 表文件名含 -first-，共 {count - 2} 个位号，同时排除 J2、R20。
  **首件须留空 R20**，以便分开测试升压级和保护级。对应钢网为 first-stencil/RevD-first-F_Paste.gtp，
  已去掉 R20 的两个开口。gerber/ 内为含 R20 的常规版，严禁叠加两份锡膏层，须由装配方复核。
- BOM 与 CPL 按同一变体配对。CPL 为 KiCad 绝对坐标，单位 mm，Y 轴向上，正面逆时针为正。
  尚需复核贴装库零度、取料中心、料号与极性，特别是 J1、J2、U2、U4、二极管及 LED。
- gerber/ 内含双层铜、阻焊、丝印、顶层锡膏、板框、job、分开的 PTH 和 NPTH 钻孔文件。
  板厚 1.6 mm。请板厂复核 G85 金属化槽孔与裸焊盘内散热过孔的树脂填孔、盖铜和磨平工艺。
- assembly.svg 为位号索引，preview.pdf、bottom.pdf 为顶、底层走线，均从顶面俯视。
  preview.png 为 KiCad 顶视图，3D 模型可能不全。
  schematic.pdf 和 reports/ 下的 ERC、DRC 与独立网表仅供设计复核。
- RevD-U2-load-step.cir 为 R20 留空的单级仿真输入，需另取 TI SLVM100A 模型。未运行整机仿真。
- SHA256SUMS 覆盖本目录内除自身外的所有文件。在本目录执行 sha256sum -c SHA256SUMS 检查完整性。
  reports/inputs.sha256 为对应 KiCad 源文件摘要，需在工程目录下比对。

放行前请按项目 docs/06-测试与验收/ 完成审核和受控假负载测试。不得用效果器直接试机。
""", encoding="utf-8")
    (destination / "reports" / "inputs.sha256").write_text(
        "".join(f"{digest}  {path.as_posix()}\n" for path, digest in inputs.items()), encoding="utf-8")
    files = sorted(p for p in destination.rglob("*") if p.is_file())
    (destination / "SHA256SUMS").write_text(
        "".join(f"{_digest(p)}  {p.relative_to(destination).as_posix()}\n" for p in files),
        encoding="utf-8")


def export(project_dir: Path, destination: Path):
    """仅写空暂存目录，调用方负责成功后事务式发布。绝不回注旧 SES 或复用旧报告。"""
    destination.mkdir(parents=True, exist_ok=True)
    if any(destination.iterdir()):
        raise ValueError(f"出包目录必须为空 {destination}")
    pcb, sch, pro, rules = (project_dir / f"{PROJ}.kicad_{ext}" for ext in ("pcb", "sch", "pro", "dru"))
    inputs = {path: _digest(path) for path in (
        pcb, sch, pro, rules, project_dir / "fp-lib-table", project_dir / "sym-lib-table",
        project_dir / "RevD.kicad_sym", *sorted((project_dir / "RevD.pretty").glob("*.kicad_mod")))}
    _check_rules(pro, rules)
    electrical_checks.check()
    board = pcbnew.LoadBoard(str(pcb))
    geometry_check.check(board)
    _reports(pcb, sch, destination / "reports")
    count = _tables(pcb, board, destination)
    _fabrication(pcb, board, destination)
    _previews(pcb, sch, board, destination)
    (destination / "RevD-U2-load-step.cir").write_text(electrical_checks.boost_step_bench(), encoding="ascii")
    if any(_digest(p) != digest for p, digest in inputs.items()):
        raise ValueError("出包期间工程已变更，拒绝混用不同版本")
    _manifest(destination, count, {p.relative_to(project_dir): d for p, d in inputs.items()})


def main():
    root = toolchain.ROOT
    with tempfile.TemporaryDirectory(dir=root, prefix=".review-") as temp:
        staged = Path(temp) / "release"
        export(root / PROJ, staged)
        toolchain.publish({staged: root / "release"})
    print("仅供设计审阅，暂停投板和连接效果器。")


if __name__ == "__main__":
    toolchain.check()
    main()
