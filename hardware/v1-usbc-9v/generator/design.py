"""V1 Rev D 电路入口。原理图、PCB 和物料表共用这份器件定义。"""
import uuid

import boost
import protection

ROOT_UUID = "914a413f-c4cd-4b9d-92ad-e47bb71bb2ff"


def symbol_uuid(ref):
    return str(uuid.uuid5(uuid.UUID(ROOT_UUID), ref))


PARTS = []


def P(ref, value, lib, unit, lcsc, **pins):
    if any(part["ref"] == ref for part in PARTS):
        raise ValueError(f"重复位号 {ref}")
    PARTS.append(dict(ref=ref, value=value, lib=lib, unit=unit, lcsc=lcsc, pins=pins))


# 5 V 专用输入，不协商 PD。CC1/CC2 下拉不共用。
P("J1", "TYPE-C-31-M-12", "SELF:USB", "USB-C_SMD-TYPE-C-31-M-12_1", "C165948",
  A1B12="GND", B1A12="GND", A4B9="VBUS", B4A9="VBUS", A5="CC1", B5="CC2",
  **{"1": "GND", "2": "GND", "3": "GND", "4": "GND"})
R = "R_0603_1608Metric"
for index in ("1", "2"):
    P("R" + index, "5.1k", "SELF:R", R, "C23186", **{"1": "CC" + index, "2": "GND"})

# 由 56 mm Rev C 的两路独立 CC 检测改接低有效 U1。开漏线与，复位时高阻。
# Rd 留在插座端，串阻只在取样支路。FUSED 取电在 U1 之前，避免启动死锁。
for ic, channel, upper, lower, series, bypass in (
    ("U5", "1", "R40", "R41", "R45", "C14"),
    ("U6", "2", "R42", "R43", "R46", "C15"),
):
    ref, th, sense = "REF" + channel, "TH" + channel, "SENSE" + channel
    P(ic, "TLV3011BIDBVR", "SELF:TLV3011B", "SOT-23-6", "C20345920",
      **{"1": "CC_OK_N", "2": "GND", "3": th, "4": sense, "5": ref, "6": "FUSED"})
    P(upper, "113k 0.1%", "SELF:R", R, "C861633", **{"1": ref, "2": th})
    P(lower, "127k 0.1%", "SELF:R", R, "C705805", **{"1": th, "2": "GND"})
    P(series, "10k", "SELF:R", R, "C25804", **{"1": "CC" + channel, "2": sense})
    P(bypass, "100nF 50V", "SELF:C", "C_0603_1608Metric", "C14663",
      **{"1": "FUSED", "2": "GND"})
P("R44", "10k", "SELF:R", R, "C25804", **{"1": "FUSED", "2": "CC_OK_N"})

boost.add_boost(P)

# 首件在 R20 隔离两个电源域，分别验证成功后再装。
P("R20", "0R", "SELF:R", R, "C21189", **{"1": "VBST", "2": "EF_IN"})
protection.add_protection(P)
P("D4", "SS34", "SELF:D", "D_SMA", "C8678", **{"1": "PEDAL_OUT", "2": "GND"})
P("R21", "10k", "SELF:R", R, "C25804", **{"1": "PEDAL_OUT", "2": "GND"})
P("J2", "DC005", "SELF:DC", "DC-IN-TH_DC005", "C431533",
  **{"1": "PEDAL_OUT", "3": "GND"})

# 绿灯取自开关下游，红灯取自开漏 FLT。1=K，2=A。
P("D9", "Green", "SELF:LED", "LED_0603_1608Metric", "C12624", **{"1": "GND", "2": "LED_OUT"})
P("R26", "4.7k", "SELF:R", R, "C23162", **{"1": "PEDAL_OUT", "2": "LED_OUT"})
P("D10", "Red", "SELF:LED", "LED_0603_1608Metric", "C2286", **{"1": "EF_FLT", "2": "LED_FLT"})
P("R27", "4.7k", "SELF:R", R, "C23162", **{"1": "EF_IN", "2": "LED_FLT"})

for i, net in enumerate(("VBST", "PEDAL_OUT", "GND", "VIN", "EF_IN", "EF_FLT", "CC_OK_N"), 1):
    P(f"TP{i}", net, "SELF:TP", "TestPoint_Pad_D1.5mm", "", **{"1": net})
for i in range(1, 5):
    P(f"H{i}", "M2.5", "SELF:HOLE", "MountingHole_2.7mm_M2.5", "")

NC_PINS = ({("J1", n) for n in ("A6", "A7", "B6", "B7", "A8", "B8")}
           | {("J2", "2")} | boost.NC_PINS | protection.NC_PINS)
PIN_NAMES = {
    "J1": {"A1B12": "GND", "B1A12": "GND", "A4B9": "VBUS", "B4A9": "VBUS",
           "A5": "CC1", "B5": "CC2", "A6": "DP1", "B6": "DP2", "A7": "DM1",
           "B7": "DM2", "A8": "SBU1", "B8": "SBU2", **{str(i): "SH" for i in range(1, 5)}},
    "J2": {"1": "SLEEVE", "2": "SW", "3": "CENTER"},
    **{ic: {"1": "OUT", "2": "GND", "3": "IN+", "4": "IN-", "5": "REF", "6": "V+"}
       for ic in ("U5", "U6")},
    **boost.PIN_NAMES, **protection.PIN_NAMES,
}


def nc_net(ref, pin):
    if (ref, pin) not in NC_PINS:
        raise ValueError(f"未定义引脚 {ref}.{pin}")
    return f"unconnected-({ref}-{PIN_NAMES[ref][pin]}-Pad{pin})"


# 连接器为按厂图复核的本地封装。其余使用 KiCad 正式库。
LIBRARIES = {
    "USB-C_": "RevD", "DC-IN-": "RevD", "R_": "Resistor_SMD", "C_": "Capacitor_SMD",
    "Fuse_": "Fuse", "D_": "Diode_SMD", "L_": "Inductor_SMD", "LED_": "LED_SMD",
    "WSON-": "Package_SON", "Texas_RHF": "Package_DFN_QFN", "SOT-": "Package_TO_SOT_SMD",
    "TestPoint_": "TestPoint", "MountingHole_": "MountingHole",
}


def footprint_id(part):
    unit = part["unit"]
    for prefix, library in LIBRARIES.items():
        if unit.startswith(prefix):
            return f"{library}:{unit}"
    raise ValueError(f"未指定封装库 {unit}")
