# Rev C · 56 × 30 mm 电源板

本目录对应丝印 `REV C`，使用独立的 KiCad 10 工程。丝印为 `REV C-76` 时请返回[仓库首页](../../README.md)，两版图纸、物料、外壳及验收步骤不能混用。

**Rev C 工程候选，暂停生产投板和真实效果器联调。** 设计目标为给一块中心负极、9 V DC、连续电流 ≤200 mA 的效果器供电，无内置电池。工程已实现输入受控启动、独立过压/欠压隔离、过载锁断和可独立测试的输出级。型号兼容性和保护动作仍需样板实测。

## 使用条件

选择明确支持 5 V Type-C 1.5 A / 3 A 广播的充电宝和 C–C 线。普通 USB-A 转接线、默认电流广播不放行。输出需要适配的 5.5 × 2.1 mm 双公头直通线，首件须核实远端中心负极。输出与输入共地。

通过首件验收后，断电接好效果器再插入充电宝。绿灯 OUT 取自输出端，红灯 FAULT 来自保护器，可在启动或故障时亮起。持续红灯或输出异常时断开 USB，移除负载并查明原因，待电容放电后再试。两灯均灭时，检查供电广播、线缆和充电宝小电流模式。当前请仅按台架计划使用假负载。

## 交付与验证

- 解压[工程候选包](hardware/v1-usbc-9v/RevC-engineering.zip)，打开 `KiCad/V1_USBC_9V.kicad_pro`。同包的 `manufacturing/` 包含原理图、顶面位号图、制造和 SMT 文件。源码树中的 `V1_USBC_9V/` 仅存构建所需的工程配置和设计规则模板。
- [电路与阈值](docs/03-原理设计/20261211%20Rev%20C%20设计与阈值.md) · [打样与外壳](docs/05-PCB与下单/20261211%20Rev%20C%20打样与外壳.md) · [首件验收](docs/06-测试与验收/20261211%20Rev%20C%20首件验收.md) · [进度](PROGRESS.md)
- [外壳 CAD](hardware/v1-usbc-9v/enclosure/rev-c.scad)、[装配预览](hardware/v1-usbc-9v/enclosure/rev-c-assembly.png)及两个可打印 STL 对应 56 × 30 mm 板。两枚螺钉固定 PCB，另两枚从侧面锁盖，四枚均为 M2.5 × 8 mm。旧 `release/` 和旧 KiCad 板不对应 Rev C。

## 在 Windows x64 复现

从仓库根目录启动 PowerShell，先切换到本目录。首次运行需要 7-Zip、网络和本地磁盘空间。脚本从官方发布下载约 1.1 GB，验证 SHA-256，解包到本目录的 `.tools/`，以 KiCad 自带 Python 创建 `.venv/`。可用 `-SevenZip` 指定已有的 `7z.exe`。

```powershell
Set-Location .\variants\rev-c
.\setup.ps1
.\.venv\Scripts\python.exe hardware/v1-usbc-9v/generator/build_all.py
```

设计和封装与已复核版本匹配时会回注该版 Freerouting 2.1.0 的参考会话，并重新执行所有校验。加 `--reroute` 可强制重新布线；`--record-route` 只在新走线通过完整检查后保存参考会话。每次构建都会在 `hardware/v1-usbc-9v/build/run-*/` 创建独立工程。打开其中的 `V1_USBC_9V/V1_USBC_9V.kicad_pro` 可查看原理图、PCB 和工程库。该目录还有 ERC、DRC 报告；`route/fr.log` 记录本次布线。网表、ERC、含原理图对比的 DRC 和文件导出都通过后，才会生成 `review-*/`，内含审阅用 Gerber、钻孔、BOM 与坐标。测试点属于裸铜焊盘，BOM 和坐标只收录实际器件。

已有工具链可用 `KICAD_CLI`、`KICAD10_FOOTPRINT_DIR`、`FREEROUTING_JAVA` 和 `FREEROUTING_JAR` 指定路径。运行构建的 Python 必须能导入 KiCad 10 的 `pcbnew`。本项目验证过的版本为 KiCad 10.0.8、Temurin JRE 21 和 Freerouting 2.1.0。依赖检查命令如下。

```powershell
.\.venv\Scripts\python.exe hardware/v1-usbc-9v/generator/toolchain.py
.\.venv\Scripts\python.exe hardware/v1-usbc-9v/generator/electrical_checks.py
.\.venv\Scripts\python.exe hardware/v1-usbc-9v/generator/test_regressions.py -v
```

对某次构建单独运行 `check_netlist.py`、`geometry_check.py` 或 `release.py` 时，将 `PEDAL_BUILD_DIR` 设为该次 `run-*` 的完整路径。切换项目时请清除该环境变量。本目录的 `hardware/v1-usbc-9v/release/` 只保留停用说明，旧电路文件可在 Git 历史中追溯。
