# Repository Guidelines

本文件适用于丝印 REV C 的 56 × 30 mm 板。请以 `variants/rev-c/` 为工作目录，勿引用根目录 Rev C-76 的生成器、配置或制造文件。

## 项目目标

设计一款"充电宝 USB-C → 效果器 9V（中心负）"的小型电源板，交付物是**可以直接投嘉立创的成套制造文件**（Gerber、钻孔、坐标、BOM、下单说明、测试步骤），而不只是文档。

- `../../docs/01-需求/`：用户原始需求。
- `docs/02-方案/`：架构与安全设计（早期稿，最终以 PCB 与 `generator/design.py` 为准）。
- `docs/03-原理设计/`：电气指标、器件、保护行为。
- 当前 BOM 随每次构建写入 `build/run-*/review-*/`。
- `docs/05-PCB与下单/`：嘉立创下单参数、组装与上电检查。
- `docs/06-测试与验收/`：测试步骤与记录模板。
- `../../docs/07-评审/`：独立评审的原始意见与处理结论。
- `hardware/v1-usbc-9v/generator/`：**设计源与构建脚本**（唯一真相）。
- `hardware/v1-usbc-9v/V1_USBC_9V/`：现用的项目配置和设计规则模板。
- `hardware/v1-usbc-9v/RevC-engineering.zip`：本板型工程审阅包。
- `hardware/v1-usbc-9v/build/run-*/`：当前 KiCad 工程、布线日志和审阅文件。

## 构建命令

必须用 KiCad 自带 Python（有 pcbnew）：

```powershell
.\setup.ps1
.\.venv\Scripts\python.exe hardware/v1-usbc-9v/generator/build_all.py
```

当前 Rev C 的工程、使用边界和台架条件见本目录的 README 与 PROGRESS。参考 SES 仅在设计源、封装内容、规则和 KiCad 版本匹配时复用。`--reroute` 强制运行 Freerouting。每次构建在独立的 `hardware/v1-usbc-9v/build/run-*/` 生成工程，执行网表核对、布线、ERC 和含原理图一致性检查的 DRC。通过后在本次运行目录内导出工程审阅文件。当前暂停投板。

单独步骤在 `hardware/v1-usbc-9v/` 下使用同一虚拟环境运行。检查某次完整构建时，将 `PEDAL_BUILD_DIR` 指向对应的 `run-*`。

```bash
python generator/gen_sch.py      # 原理图（仅供阅读，不作为网表来源）
python generator/gen_pcb.py      # 只生成 PCB
python generator/check_netlist.py
python generator/geometry_check.py
```

## 关键约束

- **功能网络的唯一设计源是 `generator/design.py`**。构建逐脚对比实际导出的原理图网表、PCB 和设计源，未接脚由 KiCad 独立命名。
- 自动布线只允许 `Freerouting 2.1.0` + `-Djava.awt.headless=true`；2.5 版会弹窗，禁止使用。
- 设计规则：间距 0.1 mm、线宽 ≥ 0.15 mm（嘉立创经济型能力），见 `V1_USBC_9V.kicad_dru`。
- 本机有 ESAFENET 透明加密驱动：**不要用内联 python 打补丁修改脚本**，改文件用 Write/Edit 整段替换，改完立即 `ast.parse` 校验。

## 文档与提交

- 中文正文，保留英文型号与命令；文件名沿用"日期 + 主题"。
- 提交使用简短中文说明，每次围绕一个目的；提交前 `git status --short` 确认范围，不要 `git add -A`。
