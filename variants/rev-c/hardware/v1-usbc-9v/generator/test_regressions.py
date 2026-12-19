"""覆盖网表相互一致时 ERC/DRC 仍可能漏掉的极性、采购和发布回归。"""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout
from io import StringIO

import pcbnew

import build_all
import check_netlist
import design
import electrical_checks
import prepare_ngspice
import release


class CircuitTests(unittest.TestCase):
    def test_unused_pin_requires_explicit_no_connect(self):
        part = dict(ref="R1", lib="SELF:R", pins={"1": "VIN"})
        vin = '(net (name "VIN") (node (ref "R1") (pin "1") (pintype "passive")))'
        with tempfile.TemporaryDirectory() as tmp, patch.object(design, "PARTS", [part]):
            path = Path(tmp) / "actual.net"
            for pintype, expected_rc in (("passive+no_connect", 0), ("passive", 1), (None, 1)):
                with self.subTest(pintype=pintype):
                    nc = (f'(net (name "unconnected-(R1-Pad2)") (node (ref "R1") '
                          f'(pin "2") (pintype "{pintype}")))' if pintype else "")
                    path.write_text(f"(export\n (nets\n {vin}\n {nc}\n ))", encoding="utf-8")
                    with redirect_stdout(StringIO()):
                        self.assertEqual(check_netlist.check(path), expected_rc)

    def test_input_fuse_is_in_series(self):
        nets = check_netlist.expected_nets()
        self.assertEqual(nets["VBUS"], {("F1", "1"), ("J1", "A4B9"), ("J1", "B4A9")})
        self.assertEqual(nets["FUSED_IN"], {("F1", "2"), ("D11", "2")})
        self.assertIn(("D11", "1"), nets["PRE"])
        self.assertEqual(nets["CT_IN"], {("C2", "1"), ("U1", "4")})
        self.assertIn(("U1", "6"), nets["VIN"])

    def test_boost_feedback_and_output_polarity(self):
        nets = check_netlist.expected_nets()
        self.assertIn(("D3", "2"), nets["SW"])
        self.assertIn(("D3", "1"), nets["VBST"])
        self.assertEqual(nets["FB"], {("R4", "1"), ("R5", "1"), ("U2", "1")})
        self.assertEqual(nets["COMP_RC"], {("R6", "2"), ("C7", "1")})
        self.assertIn(("J2", "3"), nets["GND"])
        self.assertIn(("J2", "1"), nets["PEDAL_OUT"])

    def test_verified_order_codes(self):
        parts = {p["ref"]: p for p in design.PARTS}
        for ref, number in {"R4": "C705827", "R5": "C705805", "R16": "C25819", "D7": "C7473312",
                            "C7": "C1589", "C8": "C1634", "L1": "C503307",
                            "U1": "C131941", "U3": "C33002", "U4": "C1849471"}.items():
            with self.subTest(ref=ref):
                self.assertEqual(parts[ref]["lcsc"], number)

    def test_cc_qualification_on_both_orientations(self):
        nets = check_netlist.expected_nets()
        self.assertEqual(nets["CC_OK_N"], {("U5", "1"), ("U6", "1"), ("R35", "2"), ("Q1", "1")})
        self.assertEqual(nets["IN_ON"], {("Q1", "3"), ("R36", "1"), ("U1", "3")})
        for ref, cc, rd, pin in (("U5", "CC1", "R1", "A5"), ("U6", "CC2", "R2", "B5")):
            self.assertEqual(nets[cc], {(ref, "4"), (rd, "1"), ("J1", pin)})
        bounds = electrical_checks.quantities()
        self.assertLess(bounds["Output OVP rising (V)"][1], 10.5)
        self.assertGreater(bounds["CCM model phase margin (deg)"][0], 45)

    def test_fault_switch_and_boost_inhibit(self):
        nets = check_netlist.expected_nets()
        self.assertEqual(nets["PROTECTED"], {("U4", "23"), ("U4", "24"), ("F2", "1")})
        self.assertEqual(nets["BOOST_EN"], {("U2", "5"), ("R7", "2"), ("U3", "1"), ("U3", "6")})
        self.assertEqual(nets["OVP"], {("R14", "2"), ("R15", "1"), ("U4", "12")})
        self.assertEqual(nets["UVLO"], {("R12", "2"), ("R13", "1"), ("U4", "10")})
        self.assertEqual(nets["ILIM"], {("R16", "1"), ("U4", "19")})
        self.assertIn(("U4", "25"), nets["RTN"])
        self.assertIn(("U4", "15"), nets["RTN"])
        self.assertIn(("U4", "17"), nets["GND"])
        self.assertNotIn(("U4", "13"), set().union(*nets.values()))  # MODE 开路锁断


class SimulationTests(unittest.TestCase):
    def test_reject_unverified_model_and_changed_bench(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / prepare_ngspice.LIB_NAME
            source.write_bytes(b"unverified")
            out = Path(tmp) / "experiments"
            bench = electrical_checks.boost_step_bench()
            with self.assertRaisesRegex(ValueError, "模型内容"):
                prepare_ngspice.prepare(source, bench, out)
            for old, new in ((prepare_ngspice.LIB_NAME, "other.lib"), ("method=trap", "method=gear"),
                             ("FAST_MODE=0", "FAST_MODE=1")):
                with self.subTest(old=old), self.assertRaisesRegex(ValueError, "原始试验网表"):
                    prepare_ngspice.prepare(source, bench.replace(old, new), out)
            self.assertFalse(out.exists())


class ReleaseTests(unittest.TestCase):
    def test_reject_inner_copper_and_wrong_board_thickness(self):
        board = pcbnew.CreateEmptyBoard()
        board.SetCopperLayerCount(2)
        settings = board.GetDesignSettings()
        settings.SetBoardThickness(pcbnew.FromMM(1.6))
        with redirect_stdout(StringIO()):
            release.gen_pcb.add_outline(board)
        release.check_geometry(board)
        board.SetCopperLayerCount(4)
        with self.assertRaisesRegex(SystemExit, "双层板"):
            release.check_geometry(board)
        board.SetCopperLayerCount(2)
        settings.SetBoardThickness(pcbnew.FromMM(1.2))
        with self.assertRaisesRegex(SystemExit, "板厚"):
            release.check_geometry(board)

    def test_reject_wrong_assembly_side(self):
        fp = pcbnew.FOOTPRINT(None)
        fp.SetReference("D9")
        fp.SetLayer(pcbnew.B_Cu)
        with self.assertRaisesRegex(SystemExit, "顶面装配"):
            release.check_footprint(fp, "LED_0603_1608Metric")

    def test_reject_stale_assembly_coordinates(self):
        board = pcbnew.CreateEmptyBoard()
        fp = pcbnew.FOOTPRINT(board)
        fp.SetReference("R1")
        fp.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(10), pcbnew.FromMM(12)))
        board.Add(fp)
        part = next(p for p in design.PARTS if p["ref"] == "R1")
        with tempfile.TemporaryDirectory() as tmp, patch.object(design, "PARTS", [part]):
            path = Path(tmp) / (release.tc.NAME + "-pos.csv")
            for x, y, rot, side in ((10, 12, 0, "top"), (11, -12, 0, "top"),
                                    (10, -12, 90, "top"), (10, -12, 0, "bottom")):
                with self.subTest(x=x, y=y, rot=rot, side=side):
                    path.write_text("Ref,Val,Package,PosX,PosY,Rot,Side\n"
                                    f"R1,5.1k,R_0603_1608Metric,{x},{y},{rot},{side}\n", encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "坐标文件"):
                        release.assembly_files(Path(tmp), board)

    def test_stale_slot_with_correct_footprint_id(self):
        for ref, wrong in (("J1", (0.6, 1.4)), ("J2", (1.2, 3.7))):
            with self.subTest(ref=ref):
                part = next(p for p in design.PARTS if p["ref"] == ref)
                source = release.footprints.source(part["unit"])
                fp = pcbnew.FootprintLoad(str(source.parent), source.stem)
                fp.SetReference(ref)
                fp.SetFPIDAsString("Pedal:" + source.stem)
                fp.SetOrientationDegrees(release.gen_pcb.PLACE[ref][2])
                release.check_footprint(fp, part["unit"])
                fp.FindPadByNumber("1").SetDrillSize(pcbnew.VECTOR2I(*map(pcbnew.FromMM, wrong)))
                with self.assertRaisesRegex(SystemExit, f"源库不一致 {ref}"):
                    release.check_footprint(fp, part["unit"])

    def test_thermal_holes_match_fill_list_and_bottom_copper(self):
        # 只替代未接脚网名，实际使用 KiCad 封装、过孔和铺铜。
        libs = check_netlist.klib.Libraries()
        nc = {(p["ref"], n): f"nc-{p['ref']}-{n}" for p in design.PARTS
              for n, *_ in libs.pins(p["lib"]) if n not in p["pins"]}
        with (tempfile.TemporaryDirectory() as tmp, patch.object(release.tc, "PROJECT", Path(tmp)),
              patch.object(check_netlist, "no_connect_names", return_value=nc), redirect_stdout(StringIO())):
            release.footprints.install()
            board = release.gen_pcb.build_board()
            build_all.post_process(board, Path(tmp) / "test.kicad_pcb")
            release.check_thermal_vias(board)
            via = next(t for t in board.GetTracks() if isinstance(t, pcbnew.PCB_VIA) and t.GetNetname() == "GND")
            via.SetDrill(pcbnew.FromMM(0.35))
            with self.assertRaisesRegex(SystemExit, "U2 散热过孔"):
                release.check_thermal_vias(board)
            via.SetDrill(pcbnew.FromMM(0.30))
            board.Remove(next(z for z in board.Zones() if z.GetNetname() == "RTN"))
            with self.assertRaisesRegex(SystemExit, "U4 散热过孔未接到底层"):
                release.check_thermal_vias(board)

    def test_tool_failure_leaves_no_partial_package(self):
        for failed_command in ("drc", "drill", "pos"):
            with self.subTest(command=failed_command), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                pcb = root / (release.tc.NAME + ".kicad_pcb")
                pcb.touch()
                pcb.with_suffix(".kicad_sch").touch()
                previous = root / "review-previous"
                previous.mkdir()
                marker = previous / "README.txt"
                marker.write_text("previous", encoding="utf-8")
                commands = []

                def command(args, *, check):
                    self.assertTrue(check)
                    commands.append(list(args))
                    if failed_command in args:
                        raise subprocess.CalledProcessError(5, args)

                with (patch.multiple(release.tc, BUILD=root, PROJECT=root, PCB=pcb),
                      patch.object(release.tc, "kicad_cli", return_value="kicad-cli"),
                      patch.object(release.check_netlist, "check", return_value=0),
                      patch.object(release, "check_board"),
                      patch.object(release.pcbnew, "LoadBoard"),
                      patch.object(release, "check_thermal_vias"),
                      patch.object(release.subprocess, "run", side_effect=command)):
                    with self.assertRaises(subprocess.CalledProcessError):
                        release.main()

                self.assertIn(failed_command, commands[-1])
                self.assertEqual(list(root.glob("review-*")), [previous])
                self.assertFalse(list(root.glob(".export-*")))
                self.assertEqual(marker.read_text(encoding="utf-8"), "previous")


if __name__ == "__main__":
    unittest.main()
