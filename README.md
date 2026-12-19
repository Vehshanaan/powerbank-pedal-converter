# 充电宝给单块效果器供电

一端接 5 V USB-C 充电宝，另一端接一块 **9 V 直流、中心负极**的效果器。目标是插电自动启动，单口连续负载最高 200 mA，无内置电池。整板 76 × 32 mm。

> [!WARNING]
> **Rev C-76 仅供工程审阅，暂停投板、上电和接入效果器。** 尚未打样或实测。首件计划不装 R20，先在受控台架上分别用假负载验证升压和输出保护。不能依据绿灯或 DRC 报告判断设备安全。
>
> 请认准板面 `REV C-76` 和同一提交的成套资料。与 [PR #3 的 Rev C](https://github.com/Vehshanaan/powerbank-pedal-converter/pull/3) 是[两个独立方案](PROGRESS.md)，不可混用。

[原理图 PDF](hardware/v1-usbc-9v/release/schematic.pdf) · [位号及测试点](hardware/v1-usbc-9v/release/assembly.svg) · [外壳模型](hardware/v1-usbc-9v/enclosure/) · [验收计划](docs/06-测试与验收/20261219%20测试与验收步骤.md) · [设计文档](docs/README.md)

![Rev C-76 裸板顶视图，左侧 USB-C 输入，右侧 DC 输出](hardware/v1-usbc-9v/release/preview.png)

## 适用边界

| 项目 | 本版设计条件 |
| --- | --- |
| 输入 | 限已确认可持续提供 5 V、宣告至少 1.5 A 的 USB-C 充电宝。板上有两路 Rd，不识别电流广告或协商 PD，不能接固定高压或诱骗线 |
| 输出 | 目标 9 V，5.5 × 2.1 mm 直通线。J2 的 3 脚接地、1 脚为正，2 脚留空。仍须实测插座与线缆远端的极性和机械配合 |
| 设备 | 输入输出共地，限单块。排除中心正、12/18 V、需要交流或启动电流未知的设备。低负载下充电宝可能自动关机 |
| 保护 | 输入串联保险、反向隔离二极管与限流开关，独立监视升压和输入欠压，输出 eFuse 分开切断。200 mA 是负载设计目标，过流锁断点待测 |

## 查看工程

- [KiCad 工程](hardware/v1-usbc-9v/V1_USBC_9V/) 包含原理图、双层板、规则和项目库。[设计源](hardware/v1-usbc-9v/generator/) 定义电路、封装与手工走线。
- [审阅包](hardware/v1-usbc-9v/release/) 包含 Gerber、分孔钻孔、三套配对的 BOM/CPL、预览、检查报告和校验清单。请先读[板厂与装配复核](docs/05-PCB与下单/20261219%20制造与装配复核.md)。
- [进度和阻断项](PROGRESS.md) 区分了静态检查、资料冲突和待实测项。

## 从源码重建

实测环境为 Debian 13、KiCad 9.0.2 及同版官方封装库，使用能导入 `pcbnew` 的 Python 3。构建无需 Java、Freerouting、pip 或联网。KiCad 10 和 Windows 的兼容路径尚未实机验证。

```bash
cd hardware/v1-usbc-9v/generator
/usr/bin/python3 toolchain.py
/usr/bin/python3 electrical_checks.py
/usr/bin/python3 -m unittest discover -v
/usr/bin/python3 build_all.py
```

Windows 安装带 Python 和官方封装库的 KiCad 后，从仓库根目录执行以下命令。默认只检查依赖和运行测试，`-Build` 追加整板重建。

```powershell
.\setup.ps1
.\setup.ps1 -Build
# 非标准安装路径示例
.\setup.ps1 -KiCadBin 'D:\KiCad\9.0\bin' -Build
```

如需指定 CLI 或封装库，可设置 `KICAD_CLI`、`KICAD_FOOTPRINT_DIR`。单独执行 `release.py` 可复核现有工程并更新审阅包。构建和出包都先写入临时目录，通过后整目录替换生成物。**本地笔记、手改工程和实测记录请保存在这两个生成目录之外。** 每次生成的 UUID、时间戳和报告摘要会变化。

可选外壳检查需要 OpenSCAD，运行 `python3 hardware/v1-usbc-9v/enclosure/check_fit.py`。模型尚未打印，图中只示意端口、灯位和装配方向。

<img src="hardware/v1-usbc-9v/enclosure/exploded.jpg" width="500" alt="绝缘外壳、板卡及上盖的分解示意图">
