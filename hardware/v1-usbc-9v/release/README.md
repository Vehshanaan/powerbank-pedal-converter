# Rev D 设计审阅包 · 暂停投板

**请勿下单、上电或连接效果器。** 静态检查无法验证保护动作、实际极性、噪声、温升和器件选型。
目标为 USB-C 5 V 输入、非隔离、9 V 中心负单口输出，额定负载目标上限 200 mA。

- 完整装配表 V1_USBC_9V-bom.csv 与 V1_USBC_9V-cpl.csv 含 55 个位号，包含 J2 通孔件。
- 常规 SMT 表文件名含 -smt-，共 54 个位号，排除 J2。J1 信号脚贴片，外壳固定脚另需通孔焊接。
- 首件 SMT 表文件名含 -first-，共 53 个位号，同时排除 J2、R20。
  **首件须留空 R20**，以便分开测试升压级和保护级。对应钢网为 first-stencil/RevD-first-F_Paste.gtp，
  已去掉 R20 的两个开口。gerber/ 内为含 R20 的常规版，严禁叠加两份锡膏层，须由装配方复核。
- BOM 与 CPL 按同一变体配对。CPL 为 KiCad 绝对坐标，单位 mm，Y 轴向上，正面逆时针为正。
  尚需复核贴装库零度、取料中心、料号与极性，特别是 J1、J2、U2、U4、二极管及 LED。
- gerber/ 内含双层铜、阻焊、丝印、顶层锡膏、板框、job、分开的 PTH 和 NPTH 钻孔文件。
  板厚 1.6 mm。请板厂复核 G85 金属化槽孔与裸焊盘内散热过孔的树脂填孔、盖铜和磨平工艺。
- assembly.svg 为位号索引，preview.pdf、bottom.pdf 为顶、底层走线，均从顶面俯视。
  preview.png 为 KiCad 顶视图，3D 模型可能不全。
  schematic.pdf 和 reports/ 下的 ERC、DRC 与独立网表仅供设计复核。
- RevD-U2-load-step.cir 为 R20 留空的单级仿真输入，需另取 TI SLVM100A 模型。未运行整机仿真。
- SHA256SUMS 覆盖本目录内除自身外的所有文件。在本目录执行 sha256sum -c SHA256SUMS 检查完整性。
  reports/inputs.sha256 为对应 KiCad 源文件摘要，需在工程目录下比对。

放行前请按项目 docs/06-测试与验收/ 完成审核和受控假负载测试。不得用效果器直接试机。
