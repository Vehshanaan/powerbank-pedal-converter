"""Rev D 设计约束与静态预算。仅依赖 Python 标准库，不能验证瞬态和热行为。"""
import math

import boost
import design
import protection


def cc_window(upper, lower):
    """TLV3011B，0–40 °C 初筛。沿用 Rev C 误差预算，另给取样偏流留 1 mV。"""
    # 参考 ±100 ppm/K × 25 K，电阻按 ±0.25% 合计。失调、迟滞和共模等按 23 mV。
    def edge(reference, sign):
        a = upper * (1 - sign * .0025)
        b = lower * (1 + sign * .0025)
        return reference * (1 + sign * .0025) * b / (a + b) + sign * .024

    low, high = edge(1.223, -1), edge(1.260, 1)
    if not .610 < low < high < .700:
        raise ValueError("CC 门限越过默认/1.5 A 广告边界")
    return low, 1.242 * lower / (upper + lower), high


def compensation(parts, front):
    """按 TPS61170 式 (7)–(11) 复算文档三组 CCM 工况，返回 kHz、度。"""
    def number(ref, unit):
        return float(parts[ref]["value"].split()[0].removesuffix(unit))

    rc, cc = number("R6", "k") * 1e3, number("C7", "nF") * 1e-9
    typical_l = number("L1", "uH") * 1e-6
    nominal_c = sum(number(ref, "uF") for ref in ("C5", "C6", "C11")) * 1e-6
    beta = 1 / (1 + number("R5", "k") / number("R4", "k"))
    corner = front["uv_falling"][0], front["vbst"][2], typical_l * 1.2
    result = {}
    for name, vin, out, inductance, cout, gm in (
        ("nominal", 4.45, front["vbst"][1], typical_l, nominal_c, 320e-6),
        ("6u", *corner, 6e-6, 400e-6), ("4u", *corner, 4e-6, 400e-6),
    ):
        load = out / .210
        # 分别为补偿零点、右半平面零点、误差放大器极点、负载极点的时间常数。
        zero, rhp = rc * cc, inductance / (load * (vin / out)**2)
        pole1, pole2 = 6e6 * cc, load * cout / 2
        gain = beta * gm * 6e6 * (vin / out) * load / .2

        def magnitude(w):
            s = 1j * w
            return abs(gain * (1 + s * zero) * (1 - s * rhp)
                       / ((1 + s * pole1) * (1 + s * pole2)))

        a, b = 2 * math.pi, 2 * math.pi * 500e3
        if not magnitude(a) > 1 > magnitude(b):
            raise ValueError("CCM 交越频率超出搜索区间")
        for _ in range(50):
            w = math.sqrt(a * b)
            if magnitude(w) > 1:
                a = w
            else:
                b = w
        phase = math.atan(w * zero) - sum(math.atan(w * t) for t in (rhp, pole1, pole2))
        result[f"ccm_{name}_kHz_deg"] = w / (2000 * math.pi), 180 + math.degrees(phase)
    return result


def boost_step_bench():
    """R20 断开，仅 U2 的标称负载阶跃输入。需另取 TI SLVM100A 原厂模型。"""
    val = {p["ref"]: p["value"].split()[0] for p in design.PARTS}
    cout = sum(float(val[ref].removesuffix("uF")) for ref in ("C5", "C6"))
    return f"""Rev D U2 only, R20 open, 5-200-5 mA nominal
* Supply TI SLVM100A separately. Approximate D3 and ESR. No protection model.
.include TPS61170_TRANS.lib
Vvin vin 0 4.5
Vctrl ctrl 0 PWL(0 0 5u 0 6u 4.5)
Rcoil vin lx 0.088
L1 lx sw {val['L1'].removesuffix('H')}
D3 sw vbst schottky
.model schottky d(is=8u n=1.12 rs=0.042 cjo=250p)
Rcap vbst cout 0.01
Cout cout 0 {cout:g}u
R5 vbst fb {val['R5']}
R4 fb 0 {val['R4']}
R6 comp comp_rc {val['R6']}
C7 comp_rc 0 {val['C7'].removesuffix('F')}
Rlight vbst 0 1.8k
Istep vbst 0 PWL(0 0 8.5m 0 8.51m .195 10m .195 10.01m 0)
XU2 vin ctrl comp 0 fb sw 0 TPS61170_TRANS PARAMS: FAST_MODE=0
.options reltol=0.001 abstol=10n vntol=10u itl1=1500 itl4=100 method=trap
.save time v(vbst) v(fb) v(comp) i(l1) v(sw)
.tran 20n 12m 0 20n
.end
"""


def check():
    parts = {p["ref"]: p for p in design.PARTS}
    if len(parts) != len(design.PARTS):
        raise ValueError("重复位号")
    for ref, pin in design.NC_PINS:
        if pin in parts[ref]["pins"]:
            raise ValueError(f"{ref}.{pin} 同时被定义为未接和已接")
    for ref, names in design.PIN_NAMES.items():
        present = set(parts[ref]["pins"]) | {n for r, n in design.NC_PINS if r == ref}
        if present != names.keys():
            raise ValueError(f"{ref} 引脚定义不完整 {present ^ names.keys()}")

    upstream = boost.check_boost(parts)
    # 直接约束输出级所有电源端点，包含分级测试的边界。
    for net, expected in {
        "CC1": "J1.A5 R1.1 R45.1", "CC2": "J1.B5 R2.1 R46.1",
        "SENSE1": "R45.2 U5.4", "SENSE2": "R46.2 U6.4",
        "REF1": "U5.5 R40.1", "REF2": "U6.5 R42.1",
        "TH1": "R40.2 R41.1 U5.3", "TH2": "R42.2 R43.1 U6.3",
        "CC_OK_N": "U5.1 U6.1 R44.2 U1.3 TP7.1",
        "EF_IN": "R20.2 U4.8 U4.9 R11.1 R13.1 C11.1 R27.1 TP5.1",
        "EF_UV": "R11.2 R12.1 U4.10", "EF_OV": "R13.2 R14.1 U4.12",
        "EF_ILIM": "R15.1 U4.19", "EF_DVDT": "C12.1 U4.20",
        "EF_FLT": "U4.22 D10.1 TP6.1", "LED_FLT": "D10.2 R27.2",
        "PEDAL_OUT": "U4.23 U4.24 C13.1 R21.1 R26.1 J2.1 TP2.1 D4.1",
        "LED_OUT": "D9.2 R26.2",
    }.items():
        actual = {f"{r}.{n}" for r, p in parts.items() for n, node in p["pins"].items() if node == net}
        if actual != set(expected.split()):
            raise ValueError(f"{net} 端点异常 {actual ^ set(expected.split())}")
    grounds = ("J1.A1B12 J1.B1A12 J1.1 J1.2 J1.3 J1.4 R1.2 R2.2 U4.15 U4.17 U4.25 "
               "U5.2 U6.2 C14.2 C15.2 R41.2 R43.2 D4.2 "
               "R12.2 R14.2 R15.2 C11.2 C12.2 C13.2 D9.1 R21.2 J2.3 TP3.1")
    for endpoint in grounds.split():
        ref, pin = endpoint.split(".")
        if parts[ref]["pins"].get(pin) != "GND":
            raise ValueError(f"{endpoint} 必须接地")
    if not {("U4", "13"), ("U4", "14"), ("J2", "2")} <= design.NC_PINS:
        raise ValueError("U4 MODE、SHDN 及 J2 开关脚应悬空")

    for refs, value, lcsc in (
        ("J1", "TYPE-C-31-M-12", "C165948"), ("J2", "DC005", "C431533"),
        ("R1 R2", "5.1k", "C23186"), ("R20", "0R", "C21189"),
        ("U5 U6", "TLV3011BIDBVR", "C20345920"), ("D4", "SS34", "C8678"),
        ("R40 R42", "113k 0.1%", "C861633"), ("R41 R43", "127k 0.1%", "C705805"),
        ("R44 R45 R46", "10k", "C25804"), ("C14 C15", "100nF 50V", "C14663"),
        ("U4", "TPS26601RHFR", "C1849471"), ("R11", "59k 0.1%", "C705787"),
        ("R12 R14", "10k 0.1%", "C95204"), ("R13", "72k 0.1%", "C2828635"),
        ("R15", "43k 0.1%", "C326726"), ("C12", "220nF 25V", "C21120"),
        ("C11 C13", "1uF 50V", "C90540"), ("R21", "10k", "C25804"),
        ("R26 R27", "4.7k", "C23162"), ("D9", "Green", "C12624"), ("D10", "Red", "C2286"),
    ):
        for ref in refs.split():
            if (parts[ref]["value"], parts[ref]["lcsc"]) != (value, lcsc):
                raise ValueError(f"{ref} 预期 {value} / {lcsc}，需重新核算")
    for i, pair in enumerate((("R40", "R41"), ("R42", "R43")), 1):
        upstream[f"cc{i}_v"] = cc_window(*(float(parts[r]["value"].split("k")[0]) for r in pair))
    efuse = protection.protection_metrics(design.PARTS)
    if not (efuse["uv_rising"][2] < upstream["vbst"][0] < upstream["vbst"][2]
            < efuse["ov_rising"][0] < efuse["ov_rising"][2] < 10.5):
        raise ValueError("稳压范围、U4 导通窗口或过压停测线之间的静态余量不足")
    upstream.update(compensation(parts, upstream))
    return upstream, efuse


if __name__ == "__main__":
    front, output = check()
    for device, info in (("输入与升压", front), ("U4", output)):
        for key, value in info.items():
            values = value if isinstance(value, tuple) else [value]
            print(device, key, "/".join(f"{v:.4f}" for v in values))
    print("静态复核通过。U4 断路器两种估算存在冲突，过流、瞬态峰值和温升均需实测。")
