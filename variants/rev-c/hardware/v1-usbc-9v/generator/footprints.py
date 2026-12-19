"""工程使用的标准封装和仓库自带封装。"""
import shutil

import design
import toolchain as tc

# 封装 -> 库目录
FP_DIR = {
    "R_0603_1608Metric": "Resistor_SMD.pretty",
    "R_0805_2012Metric": "Resistor_SMD.pretty",
    "R_2512_6332Metric": "Resistor_SMD.pretty",
    "C_0603_1608Metric": "Capacitor_SMD.pretty",
    "C_0805_2012Metric": "Capacitor_SMD.pretty",
    "C_1206_3216Metric": "Capacitor_SMD.pretty",
    "Fuse_1812_4532Metric": "Fuse.pretty",
    "D_SMA": "Diode_SMD.pretty",
    "D_SMB": "Diode_SMD.pretty",
    "D_SOD-123": "Diode_SMD.pretty",
    design.QFN24: "Package_DFN_QFN.pretty",
    "MountingHole_2.7mm_M2.5": "MountingHole.pretty",
    "SOT-23-6": "Package_TO_SOT_SMD.pretty",
    "SOT-23": "Package_TO_SOT_SMD.pretty",
    "SOIC-8_3.9x4.9mm_P1.27mm": "Package_SO.pretty",
    "L_Bourns-SRN4018": "Inductor_SMD.pretty",
    "LED_0603_1608Metric": "LED_SMD.pretty",
    "TestPoint_Pad_D1.0mm": "TestPoint.pretty",
}
EASY_FP = {
    "TYPE-C-31-M-12": "USB-C_SMD-TYPE-C-31-M-12_1",
    "DC-005-TH": "DC-IN-TH_DC005",
    "WSON-6-1EP_2x2mm_P0.65mm": "QFN-6_L2.0-W2.0-P0.65-TL-EP",
}


def name(unit):
    return EASY_FP.get(unit, unit)


def source(unit):
    if unit in EASY_FP:
        directory = tc.GENERATOR / "libs/easyeda_lcsc.pretty"
    else:
        directory = tc.footprints() / FP_DIR[unit]
    return directory / (name(unit) + ".kicad_mod")


def install():
    library = tc.PROJECT / "Pedal.pretty"
    library.mkdir(exist_ok=True)
    for unit in sorted({p["unit"] for p in design.PARTS}):
        path = source(unit)
        shutil.copyfile(path, library / path.name)
    (tc.PROJECT / "fp-lib-table").write_text(
        '(fp_lib_table (version 7) (lib (name "Pedal")(type "KiCad")'
        '(uri "${KIPRJMOD}/Pedal.pretty")(options "")(descr "")))\n', encoding="utf-8")
