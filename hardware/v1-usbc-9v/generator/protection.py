"""由 design.py 引入的输出保护级和静态计算。依据 TI TPS2660 SLVSDG2G。"""
from math import isfinite


PIN_NAMES = {
    "U4": {
        **{str(i): "NC" for i in (1, 2, 3, 4, 5, 6, 7, 11, 16, 21)},
        "8": "IN", "9": "IN", "10": "UVLO", "12": "OVP", "13": "MODE",
        "14": "SHDN", "15": "RTN", "17": "GND", "18": "IMON", "19": "ILIM",
        "20": "dVdT", "22": "FLT", "23": "OUT", "24": "OUT", "25": "EP",
    }
}
# MODE 开路选 TPS26601 超时锁断，SHDN 由芯片内部上拉，IMON 不使用。
NC_PINS = {("U4", pin) for pin, name in PIN_NAMES["U4"].items()
           if name in {"NC", "MODE", "SHDN", "IMON"}}


def add_protection(P):
    # RHF0024A 顶视，RTN 与地共用。不提供 EF_IN 负极性保护，见手册 §12.1。
    P("U4", "TPS26601RHFR", "SELF:TPS26601",
      "Texas_RHF0024A_VQFN-24-1EP_4x5mm_P0.5mm_EP2.65x3.65mm", "C1849471",
      **{"8": "EF_IN", "9": "EF_IN", "10": "EF_UV", "12": "EF_OV",
         "15": "GND", "17": "GND", "19": "EF_ILIM", "20": "EF_DVDT",
         "22": "EF_FLT", "23": "PEDAL_OUT", "24": "PEDAL_OUT", "25": "GND"})

    # R11–R15 使用 0.1%、±25 ppm/°C 薄膜电阻。分压器独立，不与 U2 的 FB 共用。
    r = "R_0603_1608Metric"
    P("R11", "59k 0.1%", "SELF:R", r, "C705787", **{"1": "EF_IN", "2": "EF_UV"})
    P("R12", "10k 0.1%", "SELF:R", r, "C95204", **{"1": "EF_UV", "2": "GND"})
    P("R13", "72k 0.1%", "SELF:R", r, "C2828635", **{"1": "EF_IN", "2": "EF_OV"})
    P("R14", "10k 0.1%", "SELF:R", r, "C95204", **{"1": "EF_OV", "2": "GND"})
    P("R15", "43k 0.1%", "SELF:R", r, "C326726", **{"1": "EF_ILIM", "2": "GND"})
    c = "C_0603_1608Metric"
    P("C11", "1uF 50V", "SELF:C", c, "C90540", **{"1": "EF_IN", "2": "GND"})
    P("C12", "220nF 25V", "SELF:C", c, "C21120", **{"1": "EF_DVDT", "2": "GND"})
    P("C13", "1uF 50V", "SELF:C", c, "C90540", **{"1": "PEDAL_OUT", "2": "GND"})


def protection_metrics(parts):
    """从设计值算 EF_IN 静态门限 (最小、典型、最大) V，电流和斜率仅为典型估计。"""
    values = {p["ref"]: p["value"] for p in parts}

    def read(ref, suffix):
        value, _, rating = values[ref].partition(" ")
        if suffix == "k" and rating != "0.1%":
            raise ValueError(f"{ref} 未注明 0.1% 精度，须重新核算保护门限")
        if not value.endswith(suffix):
            raise ValueError(f"{ref} 需要单位 {suffix}，实际为 {value}")
        number = float(value[:-len(suffix)])
        if not isfinite(number) or number <= 0:
            raise ValueError(f"{ref} 设计值无效 {value}")
        return number

    def window(upper, lower, thresholds):
        # 初始公差 0.1% 加上相对 25°C 最大温差 100°C 的温漂预算。
        delta = 0.001 + 100 * 25e-6
        top = read(upper, "k") * 1000
        bottom = read(lower, "k") * 1000
        # 漏电 ±100 nA，流入引脚时同一分压电压要求更高的 EF_IN。
        return tuple(
            v * (1 + top * (1 + s * delta) / (bottom * (1 - s * delta)))
            + s * 100e-9 * top * (1 + s * delta)
            for s, v in zip((-1, 0, 1), thresholds)
        )

    limit = 12 / read("R15", "k")  # 式 (3)，与断路器门限不同
    return {
        "uv_rising": window("R11", "R12", (1.175, 1.19, 1.225)),
        "uv_falling": window("R11", "R12", (1.08, 1.10, 1.125)),
        "ov_rising": window("R13", "R14", (1.17, 1.19, 1.225)),
        "ov_falling": window("R13", "R14", (1.085, 1.10, 1.125)),
        "limit_a": limit,
        # 式 (4) 印作加号，表 §7.5 的两个典型值更接近减号。
        # 两者均不能用作过载验收上下限，需 TI 澄清和样机验证。
        "breaker_a": limit + 0.030,
        "breaker_estimate_a": limit - 0.030,
        "fast_trip_a": 1.87 * limit + 0.015,
        "slew_v_per_ms": 4.7 * 24.6 / read("C12", "nF"),  # 式 (1)，µA × 增益 / nF
    }
