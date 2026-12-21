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
    def test_cc_thresholds_both_orientations(self):
        front, _ = electrical_checks.check()
        for net in ("cc1_v", "cc2_v"):
            lo, typ, hi = front[net]
            self.assertAlmostEqual(typ, .657225)
            self.assertGreater(lo, .61)
            self.assertLess(hi, .70)
        for pair in ((113, 113), (100, 130)):
            with self.assertRaisesRegex(ValueError, "CC"):
                electrical_checks.cc_window(*pair)

    def test_cc_enable_and_clamp_faults(self):
        parts = {p["ref"]: p for p in design.PARTS}
        for ref, pin, wrong in (
            ("U1", "3", "GND"), ("R44", "1", "VIN"), ("U5", "4", "TH1"),
            ("U6", "6", "VIN"), ("U6", "1", "SENSE1"), ("R45", "1", "CC2"),
            ("R43", "2", "REF2"), ("TP7", "1", "EF_FLT"), ("D4", "1", "GND"),
        ):
            with self.subTest(ref=ref), patch.dict(parts[ref]["pins"], {pin: wrong}):
                with self.assertRaises(ValueError):
                    electrical_checks.check()
        for ref, wrong in (("U1", "TPS2553DBVR-1"), ("U1", "TPS2552DBVR"),
                           ("U5", "TLV3012BIDBVR"), ("U6", "TLV3011IDBVR")):
            with self.subTest(wrong=wrong), patch.dict(parts[ref], value=wrong):
                with self.assertRaises(ValueError):
                    electrical_checks.check()

    def test_rev_d_boost_model(self):
        front, _ = electrical_checks.check()
        self.assertAlmostEqual(front["ccm_nominal_kHz_deg"][0], 15.12, places=2)
        self.assertAlmostEqual(front["ccm_4u_kHz_deg"][1], 55.29, places=2)
        bench = electrical_checks.boost_step_bench().splitlines()
        for line in ("L1 lx sw 15u", "Cout cout 0 6.9u", "R5 vbst fb 63.4k",
                     "R6 comp comp_rc 3.3k", "C7 comp_rc 0 10n"):
            self.assertIn(line, bench)
        self.assertFalse(any(line.startswith(("C8 ", "XU4 ")) for line in bench))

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
    def test_same_net_via_in_mask_opening(self):
        import gen_pcb
        import geometry_check
        board = gen_pcb.routed_board()
        geometry_check._mechanical(board)
        via = next(t for t in board.GetTracks()
                   if isinstance(t, gen_pcb.pcb.PCB_VIA) and t.GetPosition() == gen_pcb.point(6.29, 10.55))
        via.SetPosition(gen_pcb.point(7.25, 11.75))
        with self.assertRaisesRegex(ValueError, "J1.4"):
            geometry_check._mechanical(board)

    def test_reject_narrow_usb_annulus_even_if_library_regresses(self):
        import gen_pcb
        import geometry_check
        board = gen_pcb.Board().board
        board.FindFootprintByReference("J1").FindPadByNumber("1").SetSize(gen_pcb.point(.9, 2))
        with self.assertRaisesRegex(ValueError, "焊环"):
            geometry_check._footprints(board, board)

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
                             and "REV D" in t.GetText()).SetText("REV C")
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
