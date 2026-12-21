"""Rev D 的 USB 输入保护、升压与独立监控。由 design.py 组合进整板。"""

PIN_NAMES = {
    "U1": {"1": "IN", "2": "GND", "3": "EN_N", "4": "FAULT", "5": "ILIM", "6": "OUT"},
    "U2": {"1": "FB", "2": "COMP", "3": "GND", "4": "SW", "5": "CTRL", "6": "VIN", "7": "EP"},
    "U3": {"1": "OUTA", "2": "GND", "3": "INA+", "4": "INB-", "5": "VDD", "6": "OUTB"},
}
NC_PINS = {("U1", "4")}


def add_boost(P):
    """按电流方向排列，二极管统一 1=K、2=A。"""
    def resistor(ref, value, lcsc, top, bottom):
        P(ref, value, "SELF:R", "R_0603_1608Metric", lcsc, **{"1": top, "2": bottom})

    def cap(ref, value, lcsc, node, unit="C_0603_1608Metric"):
        P(ref, value, "SELF:C", unit, lcsc, **{"1": node, "2": "GND"})

    # D1 隔离反向电流。U1 必须为锁断型 -1，单靠它的反向检测有毫秒级延时。
    P("F1", "1206L110/12SLYR", "SELF:F", "Fuse_1206_3216Metric", "C2153837",
      **{"1": "VBUS", "2": "FUSE_OUT"})
    P("D1", "SS34", "SELF:D", "D_SMA", "C8678", **{"1": "FUSED", "2": "FUSE_OUT"})
    cap("C1", "1uF 50V", "C90540", "FUSED")
    P("U1", "TPS2552DBVR-1", "SELF:TPS2552", "SOT-23-6", "C140331",
      **{"1": "FUSED", "2": "GND", "3": "CC_OK_N", "5": "IN_ILIM", "6": "VIN"})
    resistor("R3", "27k", "C22967", "IN_ILIM", "GND")

    P("U2", "TPS61170DRVR", "SELF:TPS61170", "WSON-6-1EP_2x2mm_P0.65mm_EP1x1.6mm", "C15163",
      **{"1": "FB", "2": "COMP", "3": "GND", "4": "SW", "5": "CTRL", "6": "VIN", "7": "GND"})
    cap("C3", "4.7uF 50V", "C51205", "VIN", "C_1206_3216Metric")
    cap("C4", "100nF 50V", "C14663", "VIN")
    P("L1", "15uH", "SELF:L", "L_Sunlord_SWPA6045S", "C83374", **{"1": "VIN", "2": "SW"})
    P("D3", "SS34", "SELF:D", "D_SMA", "C8678", **{"1": "VBST", "2": "SW"})
    cap("C5", "4.7uF 50V", "C51205", "VBST", "C_1206_3216Metric")
    cap("C6", "2.2uF 50V", "C50254", "VBST", "C_1206_3216Metric")
    resistor("R4", "10k 0.1%", "C95204", "FB", "GND")
    resistor("R5", "63.4k 0.1%", "C326723", "VBST", "FB")
    resistor("R6", "3.3k", "C22978", "COMP", "COMP_RC")
    cap("C7", "10nF 50V", "C1589", "COMP_RC")

    # 两路开漏共用 CTRL。R31 仅为输入欠压支路增加滞回，关断不能代替输出隔离。
    P("U3", "TPS3700DDCR", "SELF:TPS3700", "SOT-23-6", "C33002",
      **{"1": "CTRL", "2": "GND", "3": "IN_UV", "4": "BST_OV", "5": "VIN", "6": "CTRL"})
    cap("C2", "100nF 50V", "C14663", "VIN")
    resistor("R7", "10k", "C25804", "VIN", "CTRL")
    resistor("R8", "88.7k 0.1%", "C728599", "VIN", "IN_UV")
    resistor("R9", "10k 0.1%", "C95204", "IN_UV", "GND")
    resistor("R31", "1M", "C22935", "CTRL", "IN_UV")
    resistor("R10", "232k 0.1%", "C861240", "VBST", "BST_OV")
    resistor("R30", "10k 0.1%", "C95204", "BST_OV", "GND")


def check_boost(parts):
    """核对整板 ref -> part 中的保护路径，返回静态范围和满载预算。"""
    # 独立列出关键网络的全部端点，防止新元件悄悄旁路保护或加载反馈。
    for net, expected in {
        "VBUS": "J1.A4B9 J1.B4A9 F1.1",
        "FUSE_OUT": "F1.2 D1.2",
        "FUSED": "D1.1 C1.1 U1.1 U5.6 U6.6 C14.1 C15.1 R44.1",
        "IN_ILIM": "U1.5 R3.1",
        "VIN": "U1.6 U2.6 U3.5 C2.1 C3.1 C4.1 L1.1 R7.1 R8.1 TP4.1",
        "SW": "U2.4 L1.2 D3.2",
        "VBST": "D3.1 C5.1 C6.1 R5.1 R10.1 TP1.1 R20.1",
        "FB": "U2.1 R4.1 R5.2",
        "COMP": "U2.2 R6.1",
        "COMP_RC": "R6.2 C7.1",
        "IN_UV": "U3.3 R8.2 R9.1 R31.2",
        "BST_OV": "U3.4 R10.2 R30.1",
        "CTRL": "U3.1 U3.6 U2.5 R7.2 R31.1",
    }.items():
        actual = {f"{ref}.{pin}" for ref, part in parts.items()
                  for pin, node in part["pins"].items() if node == net}
        diff = sorted(actual ^ set(expected.split()))
        if diff:
            raise ValueError(f"{net} 端点异常 {diff}")
    grounds = ("U1.2 U2.3 U2.7 U3.2 R3.2 R4.2 R9.2 R30.2 "
               "C1.2 C2.2 C3.2 C4.2 C5.2 C6.2 C7.2")
    for endpoint in grounds.split():
        ref, pin = endpoint.split(".")
        if parts[ref]["pins"].get(pin) != "GND":
            raise ValueError(f"{endpoint} 未接地")
    if "4" in parts["U1"]["pins"]:
        raise ValueError("U1.4 FAULT 必须保持未接")

    # 电流与温漂预算只适用于核对过的物料。不同型号需重算。
    for refs, value, code in (
        ("F1", "1206L110/12SLYR", "C2153837"), ("D1 D3", "SS34", "C8678"),
        ("U1", "TPS2552DBVR-1", "C140331"), ("U2", "TPS61170DRVR", "C15163"),
        ("U3", "TPS3700DDCR", "C33002"), ("L1", "15uH", "C83374"),
        ("R3", "27k", "C22967"), ("R4 R9 R30", "10k 0.1%", "C95204"),
        ("R5", "63.4k 0.1%", "C326723"), ("R6", "3.3k", "C22978"),
        ("R7", "10k", "C25804"), ("R8", "88.7k 0.1%", "C728599"),
        ("R10", "232k 0.1%", "C861240"), ("R31", "1M", "C22935"),
        ("C1", "1uF 50V", "C90540"), ("C2 C4", "100nF 50V", "C14663"),
        ("C3 C5", "4.7uF 50V", "C51205"), ("C6", "2.2uF 50V", "C50254"),
        ("C7", "10nF 50V", "C1589"),
    ):
        for ref in refs.split():
            if (parts[ref]["value"], parts[ref]["lcsc"]) != (value, code):
                raise ValueError(f"{ref} 的计算只适用于 {value} / {code}")

    # 薄膜、厚膜分别按 25、100 ppm/°C，给温升和低温留 100°C 变化预算。
    def resistance(ref, sign=0):
        label = parts[ref]["value"]
        value = label.split()[0]
        tol = 0.0035 if "0.1%" in label else 0.02
        return float(value[:-1]) * {"k": 1e3, "M": 1e6}[value[-1]] * (1 + sign * tol)

    def divider(top, bottom, thresholds, bias):
        return tuple(v * (1 + resistance(top, s) / resistance(bottom, -s))
                     + s * bias * resistance(top, s)
                     for s, v in zip((-1, 0, 1), thresholds))

    vbst = divider("R5", "R4", (1.204, 1.229, 1.254), 200e-9)
    ov = divider("R10", "R30", (0.396, 0.400, 0.404), 15e-9)
    # INA+ 节点 KCL。上电时 CTRL 低，下降沿按 CTRL/VIN 在 0.96 到 1 之间估算。
    rise, fall = [], []
    for s, up, down, low, ratio in zip(
            (-1, 0, 1), (.396, .400, .404), (.387, .3945, .400), (.25, 0, 0), (1, .98, .96)):
        top, bottom = resistance("R8", s), resistance("R9", -s)
        bias = s * 25e-9 * top
        rise.append(up * (1 + top / bottom) + (up - low) * top / resistance("R31", -s) + bias)
        feedback = top / resistance("R31", s)
        fall.append((down * (1 + top / bottom + feedback) + bias) / (1 + ratio * feedback))

    # TPS2552-1 手册式 (1)–(3)。满载按 210 mA、80% 升压效率、1 MHz、有效 10 µH。
    ilim = tuple(k / (resistance("R3", s) / 1000) ** power
                 for s, k, power in ((1, 25.230, 1.016), (0, 23.950, .977), (-1, 22.980, .94)))
    current = vbst[2] * .210 / (.80 * fall[0])
    # 理想 Boost 电感纹波最大值在 VIN = (VBST + Vf)/2。
    peak = current + (vbst[2] + .55) / (8 * 1e6 * 10e-6)
    if not (3 < fall[0] < fall[2] < rise[0] < rise[2] < 4.15
            and 8.55 < vbst[0] < vbst[2] < ov[0] < ov[2] < 10.5
            and peak < min(ilim[0], .96)):
        raise ValueError("输入、反馈、过压或峰值电流预算不足")
    return {"vbst": vbst, "uv_rising": tuple(rise), "uv_falling": tuple(fall),
            "ov_rising": ov, "ilim_a": ilim, "input_a": current, "peak_a": peak}
