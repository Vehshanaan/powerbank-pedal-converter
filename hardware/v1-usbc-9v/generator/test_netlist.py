"""网表负例不依赖 KiCad。安装 kicad-cli 时再验证完整原理图导出。"""
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import check_netlist
import design
import gen_sch
from toolchain import KCLI, PROJ


# 缩小到带开关的输出座，保留真实位号、脚号、封装、标记和成对括号。
NC = '''(net (code "3") (name "unconnected-(J2-SW-Pad2)")
         (node (ref "J2") (pin "2") (pinfunction "SW") (pintype "passive+no_connect")))'''
CENTER = '(node (ref "J2") (pin "3") (pinfunction "CENTER") (pintype "passive"))'
SAMPLE = f'''(export (version "E")
  (components
    (comp (ref "J2") (value "DC005") (footprint "RevC:DC-IN-TH_DC005")
      (property (name "LCSC") (value "C431533"))
      (tstamps "{design.symbol_uuid("J2")}")))
  (nets
    (net (code "1") (name "GND") {CENTER})
    (net (code "2") (name "PEDAL_OUT")
      (node (ref "J2") (pin "1") (pinfunction "SLEEVE") (pintype "passive")))
    {NC}))'''


class NetlistTests(unittest.TestCase):
    def check(self, text):
        jack = next(p for p in design.PARTS if p["ref"] == "J2")
        with TemporaryDirectory() as folder, patch.multiple(
            design, PARTS=[jack], NC_PINS={("J2", "2")}
        ):
            path = Path(folder) / "jack.net"
            path.write_text(text, encoding="utf-8")
            return check_netlist.check(path)

    def test_jack(self):
        self.assertEqual(self.check(SAMPLE)["GND"], {("J2", "3")})

    def test_lost_no_connect(self):
        with self.assertRaisesRegex(ValueError, r"J2\.2.*no_connect"):
            self.check(SAMPLE.replace("+no_connect", ""))

    def test_missing_nc_net(self):
        with self.assertRaisesRegex(ValueError, r"缺少引脚 J2\.2"):
            self.check(SAMPLE.replace(NC, ""))

    def test_bad_netlist(self):
        for old, new in (
            ("PEDAL_OUT", "VBST"),
            (CENTER, CENTER + CENTER),
            (CENTER, CENTER.replace("passive", "passive+no_connect")),
            ("CENTER", "SLEEVE"),
            ("C431533", "C0"),
            ("RevC:", "Other:"),
            (NC, NC + NC),
            (NC, NC + '(net (code "4") (name "EXTRA"))'),
            (NC, NC + ")"),
        ):
            with self.subTest(change=new), self.assertRaises(ValueError):
                self.check(SAMPLE.replace(old, new))

    @unittest.skipUnless(shutil.which(KCLI), "无 kicad-cli，仅执行样本检查")
    def test_kicad_round_trip(self):
        with TemporaryDirectory() as folder:
            schematic = Path(folder) / f"{PROJ}.kicad_sch"
            netlist = schematic.with_suffix(".net")
            gen_sch.generate(schematic)
            subprocess.run([KCLI, "sch", "export", "netlist", "--format", "kicadsexpr",
                            "-o", netlist, schematic], check=True)
            nets = check_netlist.check(netlist)
            self.assertIn(("D3", "1"), nets["VBST"])
            self.assertIn(("D3", "2"), nets["SW"])
            self.assertEqual(nets[design.nc_net("J2", "2")], {("J2", "2")})


if __name__ == "__main__":
    unittest.main()
