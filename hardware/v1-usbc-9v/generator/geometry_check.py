"""使用 KiCad 的实际铜层、几何和工程规则检查 PCB，退出码沿用 kicad-cli。"""
from pathlib import Path
import subprocess
import sys

import toolchain


if __name__ == "__main__":
    pcb = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else toolchain.PCB
    sys.exit(subprocess.call([toolchain.kicad_cli(), "pcb", "drc", "--refill-zones",
                              "--exit-code-violations", "-o", pcb.with_suffix(".drc.rpt"), pcb]))
