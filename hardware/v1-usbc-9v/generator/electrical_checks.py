"""Rev C 静态筛查。阈值按硅片数据表极值计算，环路和负载瞬态需台架实测。"""
import cmath
import math
import argparse
from pathlib import Path

import design


def quantities():
    parts = {p["ref"]: p for p in design.PARTS}

    def value(ref, suffix, scale):
        text = parts[ref]["value"]
        if not text.endswith(suffix):
            raise ValueError(f"{ref} 的预期单位为 {suffix}")
        return float(text.removesuffix(suffix)) * scale

    def resistance(ref):
        return value(ref, "k", 1e3)

    def threshold(top, bottom, vlo, vhi, tol, leakage):
        hi, lo = resistance(top), resistance(bottom)
        return (vlo * (1 + hi * (1 - tol) / (lo * (1 + tol))) - leakage * hi * (1 + tol),
                vhi * (1 + hi * (1 + tol) / (lo * (1 - tol))) + leakage * hi * (1 + tol))

    # 包含参考、电阻初始精度和偏流界限，尚未包含布线、温漂、动态响应。
    result = {
        "VBST steady (V)": threshold("R5", "R4", 1.204, 1.254, 0.001, 200e-9),
        "VIN enable rising (V)": threshold("R8", "R9", .396, .404, .01, 25e-9),
        "VIN inhibit falling (V)": threshold("R8", "R9", .387, .400, .01, 25e-9),
        "Boost OVP rising (V)": threshold("R10", "R11", .396, .404, .01, 15e-9),
        "Output enable rising (V)": threshold("R12", "R13", 1.175, 1.225, .01, 100e-9),
        "Output UVLO falling (V)": threshold("R12", "R13", 1.080, 1.125, .01, 100e-9),
        "Output OVP rising (V)": threshold("R14", "R15", 1.170, 1.225, .01, 100e-9),
        "Output OVP release (V)": threshold("R14", "R15", 1.085, 1.125, .01, 100e-9),
    }
    if not (result["Output enable rising (V)"][1] < result["VBST steady (V)"][0]
            and result["VBST steady (V)"][1] < result["Output OVP rising (V)"][0]
            and result["Output OVP rising (V)"][1] < min(10.5, result["Boost OVP rising (V)"][0])):
        raise ValueError("输出工作窗口与保护阈值重叠")

    # 每路独立基准，±23 mV 预算含失调 9 mV、全宽迟滞 8 mV 和 6 mV 的共模/电源影响。
    # 25°C 参考极值，再按 100 ppm/°C 对 0–40°C 范围保守外扩；非 USB-IF 一致性认证。
    for top, bottom in (("R31", "R32"), ("R33", "R34")):
        a, b = resistance(top), resistance(bottom)
        lo = 1.223 * .9975 * (.9975*b) / (1.0025*a + .9975*b) - .023
        hi = 1.260 * 1.0025 * (1.0025*b) / (.9975*a + 1.0025*b) + .023
        if not (.61 < lo < hi < .70):
            raise ValueError("CC 判别门限越过默认/1.5 A 广播边界")
        result[f"CC threshold {top}/{bottom} (V)"] = lo, hi

    # TI TPS61170 §9.2.2.6 的 CCM 小信号模型。C8 增加高频极点。
    vout = 1.229 * (1 + resistance("R5") / resistance("R4"))
    load = vout / .2
    rc = resistance("R6")
    cc = value("C7", "nF", 1e-9)
    chf = value("C8", "pF", 1e-12)
    inductor = value("L1", "uH", 1e-6)
    margins = []
    crosses = []
    for vin in (3.65, 4.5, 5.25):
        for cout in (10e-6, 26.7e-6, 131.4e-6):
            for gm in (240e-6, 400e-6):
                gain = (1.229 / vout) * gm * 6e6 * (vin / vout) * load / .2
                def loop(f):
                    w = 2j * math.pi * f
                    return (gain * (1 + w * rc * cc) * (1 - w * inductor / (load * (vin / vout)**2))
                            / ((1 + w * 6e6 * cc) * (1 + w * load * cout / 2) * (1 + w * rc * chf)))
                a, b = 1., 500e3
                for _ in range(40):
                    f = math.sqrt(a * b)
                    if abs(loop(f)) > 1:
                        a = f
                    else:
                        b = f
                crosses.append(f / 1e3)
                margins.append(180 + math.degrees(cmath.phase(loop(f))))
    result["CCM model crossover (kHz)"] = min(crosses), max(crosses)
    result["CCM model phase margin (deg)"] = min(margins), max(margins)
    result["ICB nominal only, Eq.4 (A)"] = (12e3 / resistance("R16") + .03,)
    return result


def boost_step_bench():
    """供原厂模型交叉核验的 U2 单级测试输入；不含保护器及充电宝模型。"""
    values = {p["ref"]: p["value"] for p in design.PARTS}
    cout = sum(float(values[ref].removesuffix("uF")) for ref in ("C5", "C6"))
    return f"""Rev C isolated boost stage, normal vendor model, 5-200-5 mA
* TI SLVM100A; supply TPS61170_TRANS.lib separately. No hardware acceptance implied.
.include TPS61170_TRANS.lib
Vvin vin 0 4.5
Vctrl ctrl 0 PWL(0 0 5u 0 6u 4.5)
Rcoil vin lx 0.18
L1 lx sw {values["L1"].removesuffix("H")}
D3 sw vbst schottky
.model schottky d(is=8u n=1.12 rs=0.042 cjo=250p)
Rcap vbst cout 0.01
Cout cout 0 {cout:g}u
R5 vbst fb {values["R5"]}
R4 fb 0 {values["R4"]}
R6 comp comp_rc {values["R6"]}
C7 comp_rc 0 {values["C7"].removesuffix("F")}
C8 comp 0 {values["C8"].removesuffix("F")}
Rlight vbst 0 1.8k
Istep vbst 0 PWL(0 0 8.5m 0 8.51m .195 10m .195 10.01m 0)
XU2 vin ctrl comp 0 fb sw 0 TPS61170_TRANS PARAMS: FAST_MODE=0
.options reltol=0.001 abstol=10n vntol=10u itl1=1500 itl4=100 method=trap
.save time v(vbst) v(fb) v(comp) i(l1) v(sw)
.tran 20n 12m 0 20n
.end
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-boost-bench", type=Path, metavar="FILE", help="导出 U2 瞬态试验网表")
    args = parser.parse_args()
    if args.write_boost_bench:
        args.write_boost_bench.write_text(boost_step_bench(), encoding="ascii")
    else:
        for label, numbers in quantities().items():
            print(label, " / ".join(f"{n:.3f}" for n in numbers))
