# Repository Guidelines

以下路径和构建命令适用于 76 × 32 mm 的 Rev D。56 × 30 mm 的 Rev C 位于 [variants/rev-c/](variants/rev-c/AGENTS.md)，在该目录下按其独立说明构建。两套工程的源文件、走线、外壳、制造数据和测试记录不得混用。

## 项目目标

设计一款"充电宝 USB-C → 效果器 9V（中心负）"的小型电源板，交付物是**可以直接投嘉立创的成套制造文件**（Gerber、钻孔、坐标、BOM、下单说明、测试步骤），而不只是文档。

- `docs/01-需求/`：用户原始需求。
- `docs/02-方案/`：架构与安全设计（早期稿，最终以 PCB 与 `generator/design.py` 为准）。
- `docs/03-原理设计/`：电气指标、器件、保护行为。
- `docs/04-元件与BOM/`：BOM 相关说明（实际 BOM 在 release）。
- `docs/05-PCB与下单/`：嘉立创下单参数、组装与上电检查。
- `docs/06-测试与验收/`：测试步骤与记录模板。
- `docs/07-评审/`：独立评审的原始意见与处理结论。
- `hardware/v1-usbc-9v/generator/`：**设计源与构建脚本**（唯一真相）。
- `hardware/v1-usbc-9v/V1_USBC_9V/`：生成的 KiCad 工程和工程级符号、封装库。
- `hardware/v1-usbc-9v/release/`：审阅包，含制造资料、首件专用钢网 first-stencil/ 和 reports/。Rev D 暂停投板。
- `hardware/v1-usbc-9v/enclosure/`：绝缘外壳参数模型及干涉检查。

## 构建命令

已验证 KiCad 10.0.8。必须用 KiCad 自带 Python（有 pcbnew）：

```bash
cd hardware/v1-usbc-9v/generator
/usr/bin/python3 -m unittest discover -v
/usr/bin/python3 build_all.py
```

在 Windows 上从仓库根目录运行 `.\setup.ps1 -Build`。Rev D 使用 layout.py 中逐段指定的走线，不再运行自动布线。按设计源重新生成图板，ERC、DRC、原理图一致性必须 0 异常，网表、孔位、图层、物料及坐标均需核对后才能更新审阅包。

单独步骤：

```bash
python electrical_checks.py
python check_netlist.py
python geometry_check.py
python release.py
```

## 关键约束

- **网表唯一来源是 `generator/design.py`**，含它调用的 boost.py 和 protection.py。须将 KiCad 导出的网表与源逐脚核对，不能单凭标签判断连接。
- 自动布线只允许 `Freerouting 2.1.0` + `-Djava.awt.headless=true`；2.5 版会弹窗，禁止使用。
- 设计规则：间距 0.1 mm、线宽 ≥ 0.15 mm（嘉立创经济型能力），见 `V1_USBC_9V.kicad_dru`。
- 本机有 ESAFENET 透明加密驱动：**不要用内联 python 打补丁修改脚本**，改文件用 Write/Edit 整段替换，改完立即 `ast.parse` 校验。

## 文档与提交

- 中文正文，保留英文型号与命令；文件名沿用"日期 + 主题"。
- 提交使用简短中文说明，每次围绕一个目的；提交前 `git status --short` 确认范围，不要 `git add -A`。
