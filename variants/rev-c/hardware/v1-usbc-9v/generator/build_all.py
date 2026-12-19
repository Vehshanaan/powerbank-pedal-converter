"""端到端构建（必须用 KiCad 自带 Python 运行）：python build_all.py

  1. gen_pcb.py              由 design.py 生成未布线 PCB（含板框、网络）
  2. ExportSpecctraDSN       导出 DSN
  3. Freerouting 2.1.0 jar   -Djava.awt.headless=true 严格无界面自动布线 -> SES
  4. ImportSpecctraSES       回注走线
  5. 后处理                  细线加宽、隐藏位号、功能丝印、GND 铺铜、NPTH
  6. DRC                     必须 0 违规 / 0 未连接
  7. 出包                    Gerber / 钻孔 / 坐标 / BOM
"""
import argparse
import hashlib
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile

import pcbnew
import toolchain
import design
import footprints

MM = pcbnew.FromMM


def step(msg):
    print("\n=== " + msg, flush=True)


def post_process(b, pcb):
    fixed = 0
    for t in b.GetTracks():
        if isinstance(t, pcbnew.PCB_TRACK) and not isinstance(t, pcbnew.PCB_VIA) and t.GetWidth() < MM(0.15):
            t.SetWidth(MM(0.25))
            fixed += 1
    for fp in b.GetFootprints():
        if fp.Reference().IsVisible() or fp.Value().IsVisible():
            fp.Reference().SetVisible(False)
            fp.Value().SetVisible(False)

    def text(txt, x, y, size=1.2):
        t = next((d for d in b.GetDrawings() if isinstance(d, pcbnew.PCB_TEXT) and d.GetText() == txt), None)
        if t is None:
            t = pcbnew.PCB_TEXT(b)
            b.Add(t)
        t.SetText(txt)
        t.SetLayer(pcbnew.F_SilkS)
        t.SetPosition(pcbnew.VECTOR2I(MM(x), MM(y)))
        size = max(size, 1.0)
        t.SetTextSize(pcbnew.VECTOR2I(MM(size), MM(size)))
        t.SetTextThickness(MM(0.16))

    text("5V IN", 9.7, 24.3, 1.0)
    text("9V 200mA", 48.2, 28.2, 0.8)
    text("CENTER NEG", 48.8, 2.0, 0.85)
    text("OUT", 48.1, 24.4, 0.85)
    text("FAULT", 36.2, 22.25, 0.85)
    text("REV C", 15.0, 28.4, 0.9)
    text("BST", 30.0, 7.7, 0.8)
    text("EF IN", 36.2, 1.65, 0.8)
    text("GND", 25.9, 21.5, 0.8)
    text("VIN", 15.5, 1.6, 0.8)

    if not any(not z.GetIsRuleArea() for z in b.Zones()):
        gnd = b.FindNet("GND")
        xs, ys = [], []
        for d in b.GetDrawings():
            if d.GetLayer() == pcbnew.Edge_Cuts:
                for p in (d.GetStart(), d.GetEnd()):
                    xs.append(p.x)
                    ys.append(p.y)
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        m = MM(0.3)
        for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
            z = pcbnew.ZONE(b)
            z.SetIsRuleArea(False)
            z.SetLayer(layer)
            z.SetNet(gnd)
            z.SetLocalClearance(MM(0.2))
            z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
            z.SetMinThickness(MM(0.2))
            z.SetIsFilled(False)
            outline = z.Outline()
            outline.NewOutline()
            for x, y in ((x0 + m, y0 + m), (x1 - m, y0 + m), (x1 - m, y1 - m), (x0 + m, y1 - m)):
                outline.Append(int(x), int(y))
            b.Add(z)
        island = pcbnew.ZONE(b)
        island.SetLayer(pcbnew.B_Cu)
        island.SetNet(b.FindNet("RTN"))
        island.SetAssignedPriority(1)
        island.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
        island.SetLocalClearance(MM(0.25))
        poly = island.Outline()
        poly.NewOutline()
        for x, y in ((32.7, 8), (39.5, 8), (39.5, 19), (32.7, 19)):
            poly.Append(MM(x), MM(y))
        b.Add(island)
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())
    # 按 KiCad 的同层连通性删除 SES 遗留的悬空短头，保留锁定的扇出线。
    while True:
        b.BuildConnectivity()
        ci = b.GetConnectivity()
        dangling = [track for track in b.GetTracks() if not track.IsLocked()
                    and ci.TestTrackEndpointDangling(track, False)]
        if not dangling:
            break
        for track in dangling:
            b.Delete(track)
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())
    pcbnew.SaveBoard(str(pcb), b)
    print("post-process: widened", fixed, "tracks; zones", len(list(b.Zones())))


def reference_route():
    """任何设计源、封装内容或工具版本变动都使已验证走线失效。"""
    files = [toolchain.GENERATOR / name for name in
             ("design.py", "gen_pcb.py", "klib.py", "footprints.py", "libs/easyeda_lcsc.kicad_sym")]
    files.extend(toolchain.ROOT / toolchain.NAME / (toolchain.NAME + ext) for ext in (".kicad_pro", ".kicad_dru"))
    files.extend(footprints.source(unit) for unit in sorted({p["unit"] for p in design.PARTS}))
    fingerprint = hashlib.sha256(("Freerouting 2.1.0 / " + pcbnew.Version()).encode())
    for path in files:
        fingerprint.update(path.name.encode() + b"\0")
        fingerprint.update(hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).digest())
    return toolchain.GENERATOR / "routes" / (fingerprint.hexdigest() + ".ses")


def autoroute(pcb, route_dir, java, jar, reference=None):
    """仅导入本轮成功生成的 SES；最终连通性由铺铜后的 KiCad DRC 判断。"""
    route_dir.mkdir()
    dsn = route_dir / (toolchain.NAME + ".dsn")
    ses = dsn.with_suffix(".ses")
    log = route_dir / "fr.log"
    board = pcbnew.LoadBoard(str(pcb))
    if not pcbnew.ExportSpecctraDSN(board, str(dsn)):
        raise SystemExit(f"DSN 导出失败 {dsn}")
    if reference is not None and reference.is_file():
        shutil.copyfile(reference, ses)
        log.write_text(f"使用已验证的 Freerouting 2.1.0 会话 {reference.name}\n", encoding="utf-8")
    else:
        with log.open("w", encoding="utf-8") as output:
            result = subprocess.run(
                [java, "-Xmx2g", "-Djava.awt.headless=true", "-jar", jar, "-de", dsn.name,
                 "-do", ses.name, "--gui.enabled=false", "--router.optimizer.enabled=true",
                 "-oit", "100", "-mt", "1"],
                cwd=route_dir, stdout=output, stderr=subprocess.STDOUT, timeout=1800,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        if result.returncode or not ses.is_file() or not ses.stat().st_size:
            raise SystemExit(f"Freerouting 未生成有效 SES，退出码 {result.returncode}，见 {log}")
    if not pcbnew.ImportSpecctraSES(board, str(ses)):
        raise SystemExit(f"SES 导入失败 {ses}")
    return board


def generate(script, env):
    result = subprocess.run([sys.executable, toolchain.GENERATOR / script], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace",
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    print(result.stdout, end="", flush=True)
    if result.returncode:
        raise SystemExit(f"{script} 失败，退出码 {result.returncode}")


def main():
    parser = argparse.ArgumentParser(description="生成 Rev C 审阅包，每次均执行实体焊盘与 ERC/DRC 校验")
    parser.add_argument("--reroute", action="store_true", help="重新运行 Freerouting")
    parser.add_argument("--record-route", action="store_true", help="重新布线，校验全部通过后保存会话")
    args = parser.parse_args()
    java, jar = toolchain.router()
    toolchain.footprints()
    toolchain.BUILD.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="run-", dir=toolchain.BUILD))
    env = dict(os.environ, PEDAL_BUILD_DIR=str(run), PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    pcb = run / toolchain.NAME / toolchain.PCB.name
    print("本次工程目录", run, flush=True)
    for script in ("gen_sch.py", "gen_pcb.py"):
        step(script)
        generate(script, env)
    step("Freerouting 2.1.0")
    reference = reference_route()
    board = autoroute(pcb, run / "route", java, jar, None if args.reroute or args.record_route else reference)
    step("铺铜和板面标记")
    post_process(board, pcb)
    step("复核并导出工程审阅包")
    generate("release.py", env)
    if args.record_route:
        reference.parent.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=reference.parent, delete=False) as scratch:
            scratch.write((run / "route" / (toolchain.NAME + ".ses")).read_bytes())
        os.replace(scratch.name, reference)


if __name__ == "__main__":
    main()
