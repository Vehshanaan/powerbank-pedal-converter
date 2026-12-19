"""设计失效、PCB 改动和成套发布回滚。与 test_netlist / test_release 一起运行。"""
import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import design
import electrical_checks
import toolchain


class Circuit(unittest.TestCase):
    def test_windows(self):
        front, efuse = electrical_checks.check()
        self.assertAlmostEqual(front["vbst"][1], 9.021, places=3)
        self.assertLess(front["peak_a"], front["ilim_a"][0])
        self.assertGreater(front["vbst"][0] - efuse["uv_rising"][2], 0.25)
        self.assertAlmostEqual(efuse["ov_rising"][2], 10.114, places=3)
        self.assertLess(efuse["breaker_estimate_a"], efuse["breaker_a"])

    def test_pin_faults(self):
        for ref, pin, wrong in (
            ("D3", "1", "SW"), ("D1", "2", "FUSED"), ("J2", "3", "PEDAL_OUT"),
            ("J2", "2", "GND"), ("J1", "A5", "CC2"), ("R6", "2", "GND"),
            ("U2", "7", "VIN"), ("U3", "6", "FB"), ("U4", "13", "GND"),
            ("U4", "14", "EF_IN"), ("U4", "19", "EF_UV"), ("D9", "1", "LED_OUT"),
            ("R20", "2", "PEDAL_OUT"), ("TP2", "1", "VBST"),
        ):
            with self.subTest(ref=ref, pin=pin), patch.object(design, "PARTS", copy.deepcopy(design.PARTS)):
                part = next(p for p in design.PARTS if p["ref"] == ref)
                part["pins"][pin] = wrong
                with self.assertRaises(ValueError):
                    electrical_checks.check()

    def test_bypassed_fuse(self):
        with patch.object(design, "PARTS", design.PARTS + [
            {"ref": "BRIDGE", "pins": {"1": "VBUS", "2": "VIN"}}
        ]), self.assertRaisesRegex(ValueError, "VBUS"):
            electrical_checks.check()

    def test_wrong_parts(self):
        for ref, field, value in (("R1", "value", "51k"), ("R5", "lcsc", "C23261"),
                                  ("R15", "value", "4.3k 0.1%"), ("U4", "value", "TPS26600RHFR"),
                                  ("U1", "value", "TPS2553DBVR"), ("C7", "value", "10pF")):
            part = next(p for p in design.PARTS if p["ref"] == ref)
            with self.subTest(ref=ref), patch.dict(part, {field: value}), self.assertRaises(ValueError):
                electrical_checks.check()


class Board(unittest.TestCase):
    def test_board_faults(self):
        import pcbnew as pcb
        import geometry_check
        import gen_pcb
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            gen_pcb.generate(project)
            filename = str(project / (toolchain.PROJ + ".kicad_pcb"))
            geometry_check.check(pcb.LoadBoard(filename))
            for fault, expected in (("thickness", "板厚"), ("outline", "板框"),
                                    ("ep", "过孔"), ("zone", "铜区"), ("part", "U2"),
                                    ("net", "D3"), ("revision", "丝印")):
                with self.subTest(fault=fault):
                    board = pcb.LoadBoard(filename)
                    if fault == "thickness":
                        board.GetDesignSettings().SetBoardThickness(pcb.FromMM(1.2))
                    elif fault == "outline":
                        board.Remove(next(x for x in board.GetDrawings() if x.GetLayer() == pcb.Edge_Cuts))
                    elif fault == "ep":
                        board.Remove(next(x for x in board.GetTracks()
                                          if isinstance(x, pcb.PCB_VIA) and x.GetDrillValue() == pcb.FromMM(.2)))
                    elif fault == "zone":
                        board.Remove(next(z for z in board.Zones() if z.GetLayer() == pcb.B_Cu))
                    elif fault == "part":
                        board.FindFootprintByReference("U2").SetField("LCSC", "C1")
                    elif fault == "net":
                        board.FindFootprintByReference("D3").FindPadByNumber("1").SetNet(board.FindNet("SW"))
                    elif fault == "revision":
                        next(t for t in board.GetDrawings() if isinstance(t, pcb.PCB_TEXT)
                             and "REV C-76" in t.GetText()).SetText("REV C")
                    with self.assertRaisesRegex(ValueError, expected):
                        geometry_check.check(board)


class Transaction(unittest.TestCase):
    def test_preserves_extra_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            staged, dest = root / "new", root / "project"
            staged.mkdir()
            dest.mkdir()
            (dest / "notes").write_bytes(b"user")
            (staged / "board").write_bytes(b"generated")
            with patch.object(toolchain, "ROOT", root):
                toolchain.publish({staged: dest})
            self.assertEqual((dest / "board").read_bytes(), b"generated")
            saved, = root.glob(".previous-*/project/notes")
            self.assertEqual(saved.read_bytes(), b"user")

    def test_rollback_second_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage = root / "temp"
            stage.mkdir()
            outputs = {stage / name: root / name for name in (toolchain.PROJ, "release")}
            for new, dest in outputs.items():
                for directory, content in ((new, b"new"), (dest, b"old")):
                    directory.mkdir()
                    (directory / "version").write_bytes(content)

            rename = Path.rename

            def fail_second(src, dst):
                if src == stage / "release":
                    raise PermissionError("locked")
                return rename(src, dst)

            with (patch.object(toolchain, "ROOT", root), patch.object(Path, "rename", fail_second),
                  self.assertRaises(PermissionError)):
                toolchain.publish(outputs)
            for new, dest in outputs.items():
                self.assertEqual((dest / "version").read_bytes(), b"old")
                self.assertEqual((new / "version").read_bytes(), b"new")
            self.assertFalse(list(root.glob(".previous-*")))


if __name__ == "__main__":
    unittest.main()
