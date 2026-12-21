# 充电宝给单块效果器供电 · Rev D

一端接 5 V USB-C 充电宝，另一端接一块 **9 V 直流、中心负极**的效果器。目标是插电自动启动，单口连续负载最高 200 mA，无内置电池。

> [!WARNING]
> **工程审阅版，暂停投板、上电和连接效果器。** 尚无首件或实物波形。首件计划留空 R20，分开验证升压和输出保护。不要依据绿灯或 DRC 报告判断设备安全。

[原理图 PDF](hardware/v1-usbc-9v/release/schematic.pdf) · [位号和测试点](hardware/v1-usbc-9v/release/assembly.svg) · [KiCad 工程](hardware/v1-usbc-9v/V1_USBC_9V/) · [审阅包](hardware/v1-usbc-9v/release/) · [合并取舍与风险](PROGRESS.md) · [验收计划](docs/06-测试与验收/20261221%20测试与验收步骤.md)

**首板到手后**先看[断电复查和待测项](PROGRESS.md#首板到手后)，另见[本地仿真与结果](hardware/v1-usbc-9v/simulation/)。首件 R20 留空时，USB-C 输入与 J2 之间的供电路径断开。

![Rev D 裸板，左侧 USB-C 输入，右侧中心负极 DC 输出](hardware/v1-usbc-9v/release/preview.png)

## 两个 Rev C 合到哪里了

根目录统一构建丝印 **REV D** 的 76 × 32 mm 双层板。沿用 C-76 的手工布线、输入限流、升压补偿及独立输出保护。移植 56 mm 版的正反插电流广告检测、加宽的 USB-C 固定槽焊环、环路估算和负载阶跃仿真输入。新增 TP7 观察使能请求，D4 用于抑制输出负向尖峰。

- **输入**限已知合规的 5 V C–C 供电链，源端须宣告 1.5 A 或 3 A。默认电流时设计为不启动。板上只比较门限，不协商 PD，无输入高压切断。禁止固定高压口及诱骗线。
- **输出**用 5.5 × 2.1 mm 双公头直通线。J2 的 3 脚接地、1 脚为正、2 脚留空。必须先确认实际来料和线缆远端极性。输入输出共地，限单块使用。低负载可能触发充电宝自动关机。
- **兼容性**须核对启动电流、负载电容与允许峰值。中心正、12/18 V、交流或规格未知的设备不在范围内。200 mA 是连续负载目标，过载锁断电流待测。
- **历史版本**可按丝印从 [REV C-76 原提交](https://github.com/Vehshanaan/powerbank-pedal-converter/tree/f22dad41d3567f19b713e6201459fc483f4d495c) 或 [REV C 56 mm 目录](variants/rev-c/README.md) 回溯。两者都暂停投板。即使板框相同，也不能跨版混用物料、坐标、钢网或验收记录。

## 工程复核

[设计文档](docs/README.md) · [电路与布线源](hardware/v1-usbc-9v/generator/) · [制造与装配复核](docs/05-PCB与下单/20261221%20制造与装配复核.md) · [外壳](hardware/v1-usbc-9v/enclosure/)

审阅包含 Gerber、PTH/NPTH、三套 BOM/CPL、首件专用锡膏、预览、检查报告和校验清单。首件使用文件名含 `-first-` 的配对表和 [首件钢网](hardware/v1-usbc-9v/release/first-stencil/RevD-first-F_Paste.gtp)。常规 Gerber 中的顶层锡膏包含 R20。请勿叠加或混用。

## 从源码重建

已验证 Debian 13、KiCad 10.0.8 和官方封装库，使用能导入 `pcbnew` 的 Python 3。构建无需 Java、自动布线器或联网。Windows 和 KiCad 9 未验证。

```bash
cd hardware/v1-usbc-9v/generator
/usr/bin/python3 toolchain.py
/usr/bin/python3 electrical_checks.py
/usr/bin/python3 -m unittest discover -v
/usr/bin/python3 build_all.py
/usr/bin/python3 check_netlist.py
/usr/bin/python3 geometry_check.py
(cd ../release && sha256sum -c SHA256SUMS)
(cd ../V1_USBC_9V && sha256sum -c ../release/reports/inputs.sha256)
```

Windows 安装带 Python 和官方封装库的 KiCad 后，在仓库根目录运行 `.\setup.ps1`，加 `-Build` 重建。可用 `-KiCadBin 'D:\KiCad\10.0\bin'`、`KICAD_CLI` 或 `KICAD_FOOTPRINT_DIR` 指定非标准安装位置。

单独执行 `release.py` 会检查现有工程并更新审阅包。构建先写入临时目录，通过后整目录替换生成物。手工笔记、改板和实测记录请保存在生成目录外。UUID、时间戳及摘要会随重建变化。

外壳用 OpenSCAD，在仓库根目录运行 `python3 hardware/v1-usbc-9v/enclosure/check_fit.py`。模型尚未打印，端口、灯位与装配方向见[断电试装说明](hardware/v1-usbc-9v/enclosure/README.md)。
