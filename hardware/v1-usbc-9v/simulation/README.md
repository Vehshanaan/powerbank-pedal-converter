# Rev D 本地仿真

基于 [Rev D 设计](https://github.com/Vehshanaan/powerbank-pedal-converter/tree/2b822d6c12326564b85fe5bd501a090869266a28/hardware/v1-usbc-9v/generator) 手工提取了两个子电路。以下读数来自 Linux / ngspice 44.2，使用 psa 模式和 TI 原版模型，默认 27 °C。没有做整板仿真。

## 先看结论

| 测试 | 做法与结果 |
| --- | --- |
| USB-C 检测 | 将 FUSED 设为理想 5 V，先后在 CC1、CC2 施加斜坡。两路各自升到 0.6614 V 时 CC_OK_N 拉低，回到约 0.6537 V 时释放。0.4 V 和 0.9 V 输入对应的控制线分别为 5 V 和 0.031 V。这里只看比较器输出，未模拟线缆、充电宝或 U1。 |
| 输入欠压 | 在 VBST 被固定为 9 V 时缓慢扫描 VIN。上升约 3.987 V 时 CTRL 允许升压，下降约 3.609 V 时禁止。 |
| 升压过压 | VIN 固定 4.5 V，强制 VBST 由 9 V 上升至 10.2 V 再下降。U3 在约 9.682 V 拉低 CTRL，约 9.544 V 释放。这里 CTRL 没接 U2，读数是动作点，不能当成实际输出峰值或 U4 的切断电压。 |
| U1 和 U2 模型 | 向模型内部的同或门依次输入 00、01、10、11，正确输出为 1001。本次两者均得到 1110。请勿据此预测输入通断或 9 V 输出。U2 的异或门另测得到 0001，预期 0110。 |

所有动作点都包含给定扫描速度下的响应延迟。没有扫描元件和温度公差。USB-C 检测和 U3 分开测试，二者合起来也不能证明系统能启动。

## 本地复跑

1. 装好 Python 3.9 以上版本和含 XSPICE 的 [ngspice](https://ngspice.sourceforge.io/download.html)，在本目录打开命令行。无需 pip 安装依赖。
2. 运行 `python run.py`。Windows 也可运行 `py run.py "C:\Spice64\bin\ngspice_con.exe"`，请按实际安装路径修改。脚本从 TI 下载四个模型到临时目录，校验 SHA-256 并生成五份 .log。原厂模型未打包，使用时遵循 TI 条款。
3. 若网络受限，可以从下表下载并将指定文件解压到 run.py 旁再运行。若日志未显示 ps a 兼容模式，请检查主目录的 .spiceinit 是否覆盖了测试配置。脚本不会修改系统设置。更换仿真器后，即使逻辑检查通过，也要先对照原厂例程检查完整模型。

本次运行返回 **2**，表示三项门逻辑检查中至少一项失败。返回 0 仅表示已取得子电路读数且门逻辑符合预期。脚本不判断硬件合格与否。手工提取的 [CC 检测](cc.cir) 与 [U3 监控](monitor.cir) 不会随设计自动更新，改版后先核对 [design.py](../generator/design.py) 和 [boost.py](../generator/boost.py)。

| 位号 | 下载和文件名 |
| --- | --- |
| U5、U6 | [SBOMCE3](https://www.ti.com/lit/zip/sbomce3) · tlv3011b.lib |
| U3 | [SBVM552](https://www.ti.com/lit/zip/sbvm552) · TPS3700_TRANS.LIB |
| U1 | [SLVM422](https://www.ti.com/lit/zip/slvm422) · tps2552-1_trans.lib |
| U2 | [SLVM100](https://www.ti.com/lit/zip/slvm100) · TPS61170_TRANS.lib |

## 还缺什么

脚本只跑两张子电路和三项门逻辑自检。[仓库的 U2 负载阶跃](../release/RevD-U2-load-step.cir)在另行试跑时停在约 81 µs，尚未到 8.5 ms 的负载切换。后续可在 [PSpice for TI](https://www.ti.com/tool/PSPICE-FOR-TI) 中用对应原厂模型重建测试，先验证 U2 启动和 5 → 200 → 5 mA 阶跃，再单独验证 [U4](https://www.ti.com/lit/zip/slvmby3) 限流、过压和锁断。U4 的 PSpice 库加密，脚本没有调用。PSpice 路线尚未实跑。

首板仍要由具备条件的人按[验收文档](https://github.com/Vehshanaan/powerbank-pedal-converter/tree/main/docs/06-测试与验收)分阶段实测。R20 不装时输出级与升压级断开。用限流电源、示波器和假负载验证启动、卸载过冲与保护动作，确认最终插头中心负、外圈正后再考虑接真实效果器。以上结果不能作为放行依据。
