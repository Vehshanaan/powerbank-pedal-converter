"""Rev C-76 设计约束与静态预算。仅依赖 Python 标准库，不能验证瞬态和热行为。"""
import boost
import design
import protection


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
        "CC1": "J1.A5 R1.1", "CC2": "J1.B5 R2.1",
        "EF_IN": "R20.2 U4.8 U4.9 R11.1 R13.1 C11.1 R27.1 TP5.1",
        "EF_UV": "R11.2 R12.1 U4.10", "EF_OV": "R13.2 R14.1 U4.12",
        "EF_ILIM": "R15.1 U4.19", "EF_DVDT": "C12.1 U4.20",
        "EF_FLT": "U4.22 D10.1 TP6.1", "LED_FLT": "D10.2 R27.2",
        "PEDAL_OUT": "U4.23 U4.24 C13.1 R21.1 R26.1 J2.1 TP2.1",
        "LED_OUT": "D9.2 R26.2",
    }.items():
        actual = {f"{r}.{n}" for r, p in parts.items() for n, node in p["pins"].items() if node == net}
        if actual != set(expected.split()):
            raise ValueError(f"{net} 端点异常 {actual ^ set(expected.split())}")
    grounds = ("J1.A1B12 J1.B1A12 J1.1 J1.2 J1.3 J1.4 R1.2 R2.2 U4.15 U4.17 U4.25 "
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
        ("U4", "TPS26601RHFR", "C1849471"), ("R11", "59k 0.1%", "C705787"),
        ("R12 R14", "10k 0.1%", "C95204"), ("R13", "72k 0.1%", "C2828635"),
        ("R15", "43k 0.1%", "C326726"), ("C12", "220nF 25V", "C21120"),
        ("C11 C13", "1uF 50V", "C90540"), ("R21", "10k", "C25804"),
        ("R26 R27", "4.7k", "C23162"), ("D9", "Green", "C12624"), ("D10", "Red", "C2286"),
    ):
        for ref in refs.split():
            if (parts[ref]["value"], parts[ref]["lcsc"]) != (value, lcsc):
                raise ValueError(f"{ref} 预期 {value} / {lcsc}，需重新核算")
    efuse = protection.protection_metrics(design.PARTS)
    if not (efuse["uv_rising"][2] < upstream["vbst"][0] < upstream["vbst"][2]
            < efuse["ov_rising"][0] < efuse["ov_rising"][2] < 10.5):
        raise ValueError("稳压范围、U4 导通窗口或过压停测线之间的静态余量不足")
    return upstream, efuse


if __name__ == "__main__":
    front, output = check()
    for device, info in (("U1–U3", front), ("U4", output)):
        for key, value in info.items():
            values = value if isinstance(value, tuple) else [value]
            print(device, key, "/".join(f"{v:.4f}" for v in values))
    print("静态复核通过。U4 断路器两种估算存在冲突，过流、瞬态峰值和温升均需实测。")
