"""V1 USB-C -> 9V 转换器：电路定义（唯一设计源）。

原理图生成器、PCB 生成器、检查器都只读本文件。
每颗器件：ref / value / 符号库 lib / 封装 unit / 立创料号 lcsc / 引脚网络 pins。

Rev C 工程样稿：5 V 输入，单路中心负 9 V / 200 mA。硬件性能须用假负载验证。
"""

STATE = dict(vin_nom=5.0, vout=9.03, iout_max=0.20)
POWER_NETS = ["GND", "VBUS", "FUSED_IN", "PRE", "VIN", "VBST", "EF_IN", "RTN", "PROTECTED", "PEDAL_OUT"]
NON_ASSEMBLED = {"SELF:TP", "SELF:MOUNT"}
PARTS = []


def P(ref, value, lib, unit, lcsc, **pins):
    PARTS.append(dict(ref=ref, value=value, lib=lib, unit=unit, lcsc=lcsc, pins=pins))


def resistor(ref, value, lcsc, a, b):
    P(ref, value, "SELF:R", "R_0603_1608Metric", lcsc, **{"1": a, "2": b})


def capacitor(ref, value, size, lcsc, a, b="GND"):
    P(ref, value, "SELF:C", size, lcsc, **{"1": a, "2": b})


C0603 = "C_0603_1608Metric"
C0805 = "C_0805_2012Metric"
C1206 = "C_1206_3216Metric"
QFN24 = "Texas_RHF0024A_VQFN-24-1EP_4x5mm_P0.5mm_EP2.65x3.65mm"

# CC 电阻仅声明受电端。F1 串联于所有输入通路，D11 阻断输出向充电宝的直流回灌。
P("J1", "TYPE-C-31-M-12", "EASY:TYPE-C-31-M-12", "TYPE-C-31-M-12", "C165948",
  A1B12="GND", B1A12="GND", A4B9="VBUS", B4A9="VBUS", A5="CC1", B5="CC2",
  **{"1": "GND", "2": "GND", "3": "GND", "4": "GND"})
resistor("R1", "5.1k", "C23186", "CC1", "GND")
resistor("R2", "5.1k", "C23186", "CC2", "GND")
P("F1", "750mA", "SELF:F", "Fuse_1812_4532Metric", "C84140", **{"1": "VBUS", "2": "FUSED_IN"})
P("D11", "SS34", "SELF:D", "D_SMA", "C8678", **{"1": "PRE", "2": "FUSED_IN"})
P("D1", "SMBJ5.0A", "SELF:TVS", "D_SMB", "C61069", **{"1": "PRE", "2": "GND"})
capacitor("C1", "4.7uF", C0805, "C354262", "PRE")
# 两个方向分别检测 CC。开漏低有效；仅增强电流广播打开 Q1，默认 U1.ON 拉低。
for ic, cc, reference, threshold, upper, lower, bypass in (
    ("U5", "CC1", "REF_CC1", "TH_CC1", "R31", "R32", "C12"),
    ("U6", "CC2", "REF_CC2", "TH_CC2", "R33", "R34", "C13"),
):
    P(ic, "TLV3011BIDBVR", "SELF:TLV3011B", "SOT-23-6", "C20345920",
      **{"1": "CC_OK_N", "2": "GND", "3": threshold, "4": cc, "5": reference, "6": "PRE"})
    resistor(upper, "100k", "C326758", reference, threshold)
    resistor(lower, "113k", "C861633", threshold, "GND")
    capacitor(bypass, "100nF", C0603, "C14663", "PRE")
P("Q1", "AO3401A", "EASY:AO3401A", "SOT-23", "C15127", **{"1": "CC_OK_N", "2": "PRE", "3": "IN_ON"})
resistor("R35", "100k", "C25803", "PRE", "CC_OK_N")
resistor("R36", "10k", "C25804", "IN_ON", "GND")
P("U1", "TPS22918DBVR", "SELF:TPS22918", "SOT-23-6", "C131941",
  **{"1": "PRE", "2": "GND", "3": "IN_ON", "4": "CT_IN", "5": "VIN", "6": "VIN"})
capacitor("C2", "10nF", C0603, "C1589", "CT_IN")

# 升压器；VBST 与效果器之间由 U4 隔离。COMP 串联零点，C8 抑制高频噪声。
P("U2", "TPS61170DRVR", "EASY:TPS61170DRVR", "WSON-6-1EP_2x2mm_P0.65mm", "C15163",
  **{"6": "VIN", "3": "GND", "4": "SW", "1": "FB", "2": "COMP", "5": "BOOST_EN", "7": "GND"})
P("L1", "10uH", "SELF:L", "L_Bourns-SRN4018", "C503307", **{"1": "VIN", "2": "SW"})
P("D3", "SS34", "SELF:D", "D_SMA", "C8678", **{"1": "VBST", "2": "SW"})
capacitor("C3", "4.7uF", C0805, "C354262", "VIN")
capacitor("C4", "100nF", C0603, "C14663", "VIN")
capacitor("C5", "4.7uF", C0805, "C354262", "VBST")
capacitor("C6", "22uF", C1206, "C2178233", "VBST")
resistor("R4", "20k", "C705827", "FB", "GND")
resistor("R5", "127k", "C705805", "FB", "VBST")
resistor("R6", "10k", "C25804", "COMP", "COMP_RC")
capacitor("C7", "10nF", C0603, "C1589", "COMP_RC")
capacitor("C8", "10pF", C0603, "C1634", "COMP")
P("D6", "SMAJ12A", "SELF:TVS", "D_SMA", "C113957", **{"1": "VBST", "2": "GND"})

# 独立于 FB 的输入欠压和升压侧过压抑制。OUTA/B 均为开漏，任一低有效。
P("U3", "TPS3700DDCR", "SELF:TPS3700", "SOT-23-6", "C33002",
  **{"1": "BOOST_EN", "2": "GND", "3": "IN_SENSE", "4": "BOOST_SENSE", "5": "VIN", "6": "BOOST_EN"})
capacitor("C9", "100nF", C0603, "C14663", "VIN")
resistor("R7", "10k", "C25804", "VIN", "BOOST_EN")
resistor("R8", "82k", "C23254", "VIN", "IN_SENSE")
resistor("R9", "10k", "C25804", "IN_SENSE", "GND")
resistor("R10", "270k", "C22965", "VBST", "BOOST_SENSE")
resistor("R11", "10k", "C25804", "BOOST_SENSE", "GND")

# RHF0024A：8/9 输入，23/24 输出；13 MODE 开路选择过载超时锁断。
# 模拟设定、散热焊盘接 RTN；17 独立接系统地。SHDN 分压使掉电可复位。
P("R20", "0R", "SELF:R", "R_0805_2012Metric", "C17477", **{"1": "VBST", "2": "EF_IN"})
P("U4", "TPS26601RHFR", "SELF:TPS26601", QFN24, "C1849471",
  **{"8": "EF_IN", "9": "EF_IN", "10": "UVLO", "12": "OVP", "14": "SHDN",
     "15": "RTN", "17": "GND", "19": "ILIM", "20": "DVDT", "22": "FAULT_N",
     "23": "PROTECTED", "24": "PROTECTED", "25": "RTN"})
capacitor("C10", "100nF", C0603, "C14663", "EF_IN")
resistor("R12", "68k", "C23231", "EF_IN", "UVLO")
resistor("R13", "12k", "C22790", "UVLO", "RTN")
resistor("R14", "110k", "C25805", "EF_IN", "OVP")
resistor("R15", "15k", "C22809", "OVP", "RTN")
resistor("R16", "47k", "C25819", "ILIM", "RTN")
resistor("R17", "47k", "C25819", "VIN", "SHDN")
resistor("R18", "47k", "C25819", "SHDN", "RTN")
capacitor("C11", "470nF", C0603, "C86019", "DVDT", "RTN")
P("F2", "500mA", "SELF:F", "Fuse_1812_4532Metric", "C17313", **{"1": "PROTECTED", "2": "PEDAL_OUT"})
P("J2", "DC005", "SELF:DC005", "DC-005-TH", "C431533", **{"3": "GND", "1": "PEDAL_OUT"})
P("D7", "SMBJ12A", "SELF:TVS", "D_SMB", "C7473312", **{"1": "PEDAL_OUT", "2": "GND"})
capacitor("C15", "4.7uF", C0805, "C354262", "PEDAL_OUT")
resistor("R19", "10k", "C25804", "PEDAL_OUT", "GND")
P("D9", "LED_GREEN", "SELF:LED", "LED_0603_1608Metric", "C965804", **{"1": "LEDG", "2": "PEDAL_OUT"})
resistor("R26", "4.7k", "C23162", "LEDG", "GND")
P("D10", "LED_RED", "SELF:LED", "LED_0603_1608Metric", "C965799", **{"1": "LEDR", "2": "EF_IN"})
resistor("R27", "10k", "C25804", "LEDR", "FAULT_N")

for ref, net in (("TP1", "VBST"), ("TP2", "PEDAL_OUT"), ("TP3", "GND"), ("TP4", "VIN"), ("TP5", "EF_IN")):
    P(ref, "TEST_" + net, "SELF:TP", "TestPoint_Pad_D1.0mm", "", **{"1": net})
for ref in ("H1", "H2"):
    P(ref, "M2.5", "SELF:MOUNT", "MountingHole_2.7mm_M2.5", "")
