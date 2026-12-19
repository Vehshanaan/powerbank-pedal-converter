"""一次构建原理图、布线和审阅包。任一检查或导出失败都不发布。"""
from pathlib import Path
import tempfile

import toolchain


def build():
    toolchain.check()
    import electrical_checks
    import gen_pcb
    import gen_sch
    import release

    electrical_checks.check()
    root, name = toolchain.ROOT, toolchain.PROJ
    with tempfile.TemporaryDirectory(dir=root, prefix=".build-") as tmp:
        project, package = Path(tmp) / name, Path(tmp) / "release"
        print("从设计源生成 PCB 和原理图", flush=True)
        gen_pcb.generate(project)
        gen_sch.generate(project / (name + ".kicad_sch"))
        release.export(project, package)
        toolchain.publish({project: root / name, package: root / "release"})
    print("Rev C-76 审阅包生成完成。暂停投板、上电和接入效果器。")


if __name__ == "__main__":
    build()
