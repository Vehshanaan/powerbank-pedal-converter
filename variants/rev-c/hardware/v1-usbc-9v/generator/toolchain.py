"""KiCad 10 工具定位与工程目录。所有新产物位于 build/。"""
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

GENERATOR = Path(__file__).resolve().parent
ROOT = GENERATOR.parent
TOOLS = ROOT.parents[1] / ".tools"
NAME = "V1_USBC_9V"
BUILD = Path(os.environ.get("PEDAL_BUILD_DIR", ROOT / "build")).resolve()
PROJECT = BUILD / NAME
PCB = PROJECT / (NAME + ".kicad_pcb")
NETLIST = PROJECT / (NAME + "_netlist.net")


def executable(variable, name, candidates):
    override = os.environ.get(variable)
    for candidate in ([override] if override else [*candidates, name]):
        found = shutil.which(str(candidate))
        if found:
            return Path(found).resolve()
    raise SystemExit(f"找不到 {name}，请设置 {variable}")


def kicad_cli():
    name = "kicad-cli.exe" if os.name == "nt" else "kicad-cli"
    return executable("KICAD_CLI", name, [
        Path(sys.executable).parent / name,
        TOOLS / "kicad/bin" / name,
        Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "KiCad/10.0/bin" / name,
    ])


def footprints():
    override = os.environ.get("KICAD10_FOOTPRINT_DIR")
    candidates = [Path(override)] if override else [
        kicad_cli().parents[1] / "share/kicad/footprints", Path("/usr/share/kicad/footprints"),
    ]
    for path in candidates:
        if (path / "Resistor_SMD.pretty").is_dir():
            return path
    raise SystemExit("缺少 KiCad 标准封装库，请设置 KICAD10_FOOTPRINT_DIR")


def router():
    name = "java.exe" if os.name == "nt" else "java"
    candidates = sorted(TOOLS.glob(f"jdk-*-jre/bin/{name}"))
    if os.environ.get("JAVA_HOME"):
        candidates.append(Path(os.environ["JAVA_HOME"]) / "bin" / name)
    java = executable("FREEROUTING_JAVA", name, candidates)
    version = subprocess.check_output([java, "-version"], stderr=subprocess.STDOUT, text=True)
    major = re.search(r'version "(\d+)', version)
    if not major or int(major[1]) < 21:
        raise SystemExit(f"Freerouting 需要 Java 21 或更高版本，当前为 {version.splitlines()[0]}")
    jar = Path(os.environ.get("FREEROUTING_JAR", TOOLS / "freerouting-2.1.0.jar")).resolve()
    if not jar.is_file() or hashlib.sha256(jar.read_bytes()).hexdigest() != (
        "2c07d58f75dac03782664081e7a58b41c25400d871a9fcf166a2ea6fe60d5def"
    ):
        raise SystemExit(f"需要官方 Freerouting 2.1.0 JAR，请检查 {jar}")
    return java, jar


def prepare_project():
    PROJECT.mkdir(parents=True, exist_ok=True)
    for suffix in (".kicad_pro", ".kicad_dru"):
        shutil.copyfile(ROOT / NAME / (NAME + suffix), PROJECT / (NAME + suffix))


if __name__ == "__main__":
    import pcbnew
    cli = kicad_cli()
    version = subprocess.check_output([cli, "version"], text=True).strip()
    if not version.startswith("10.") or not pcbnew.Version().startswith("10."):
        raise SystemExit("需要 KiCad 10 的 CLI 和 pcbnew")
    java, jar = router()
    print(f"KiCad CLI {version}: {cli}\npcbnew {pcbnew.Version()}\n封装: {footprints()}")
    print(f"Java: {java}\nFreerouting 2.1.0: {jar}")
