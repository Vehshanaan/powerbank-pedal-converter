# 封装来源

Rev D 的 `design.footprint_id()` 只从本目录的 `easyeda_lcsc.pretty/` 读取 [USB-C](easyeda_lcsc.pretty/USB-C_SMD-TYPE-C-31-M-12_1.kicad_mod) 和 [DC005](easyeda_lcsc.pretty/DC-IN-TH_DC005.kicad_mod) 两个连接器。它们已按[厂图](../../../../docs/04-元件与BOM/20261221%20连接器复核.md)修改。其余器件用 KiCad 官方封装。

旧 `easyeda_lcsc.kicad_sym` 和其他未引用的封装仅供历史追溯。**旧 DC005 符号的针脚定义不适用于 Rev D，禁止直接替换。** 当前项目库由 `klib.py`、`gen_sch.py` 生成，名称为 `RevD.kicad_sym`。
