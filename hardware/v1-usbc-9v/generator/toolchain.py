"""KiCad Python / CLI / 封装库定位，构建成功后替换成套生成文件。"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PROJ = "V1_USBC_9V"
BIN = Path(sys.executable).parent
KCLI = os.environ.get("KICAD_CLI") or shutil.which("kicad-cli", path=str(BIN)) or "kicad-cli"


def version():
    import pcbnew
    major = pcbnew.GetBuildVersion().split(".")[0]
    if major not in ("9", "10"):
        raise RuntimeError("需要 KiCad 9 或 10 的 pcbnew")
    return major


def footprints():
    major = version()
    configured = os.environ.get("KICAD_FOOTPRINT_DIR") or os.environ.get(f"KICAD{major}_FOOTPRINT_DIR")
    candidates = ([Path(configured)] if configured else
                  [BIN.parent / "share/kicad/footprints", Path("/usr/share/kicad/footprints")])
    for directory in candidates:
        if (directory / "Resistor_SMD.pretty").is_dir():
            return directory.resolve()
    raise FileNotFoundError("找不到 KiCad 官方封装库，请设置 KICAD_FOOTPRINT_DIR")


def check():
    try:
        major = version()
    except ImportError as exc:
        raise SystemExit("请用带 pcbnew 的 KiCad Python 运行，Linux 通常为 /usr/bin/python3") from exc
    cli = subprocess.check_output([KCLI, "version"], text=True).strip()
    if cli.split(".")[0] != major:
        raise RuntimeError(f"pcbnew {major} 与 kicad-cli {cli} 不匹配，请设置 KICAD_CLI")
    directory = footprints()
    os.environ[f"KICAD{major}_FOOTPRINT_DIR"] = str(directory)
    print(f"KiCad {cli} · Python {sys.executable} · {directory}")
    import design
    for part in design.PARTS:
        lib, name = design.footprint_id(part).split(":")
        root = HERE / "libs/easyeda_lcsc.pretty" if lib == "RevC" else directory / (lib + ".pretty")
        if not (root / (name + ".kicad_mod")).is_file():
            raise FileNotFoundError(f"{part['ref']}: {root / name}.kicad_mod")


def publish(outputs):
    """同一文件系统内重命名。任一目录安装失败时按相反顺序恢复旧目录。"""
    originals = {}
    installed = {}
    for new, dest in outputs.items():
        if not new.is_dir() or new.is_symlink() or dest.is_symlink():
            raise ValueError(f"无效发布目录 {new} -> {dest}")
        if dest.exists() and not dest.is_dir():
            raise NotADirectoryError(dest)
    backup = Path(tempfile.mkdtemp(prefix=".previous-", dir=ROOT))
    try:
        for new, dest in outputs.items():
            if dest.exists():
                old = backup / dest.name
                dest.rename(old)
                originals[dest] = old
            new.rename(dest)
            installed[dest] = new
    except BaseException:
        for dest, new in reversed(list(installed.items())):
            dest.rename(new)
        for dest, old in reversed(list(originals.items())):
            old.rename(dest)
        backup.rmdir()
        raise
    # 工程备份、局部配置和人工笔记可能只存在于旧目录，不应随更新删除。
    for dest, old in originals.items():
        for previous in old.rglob("*"):
            if previous.is_file() and not (dest / previous.relative_to(old)).is_file():
                print(f"旧目录含额外文件，完整保留于 {backup}")
                return
    shutil.rmtree(backup)


if __name__ == "__main__":
    check()
