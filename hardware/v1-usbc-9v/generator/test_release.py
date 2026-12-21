"""使用 KiCad Python 验证审阅包的失败路径，不接触当前工程和已发布文件。"""
import csv
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import pcbnew

import gen_pcb
import gen_sch
import release
import toolchain


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_failed_export_preserves_last_review(self):
        previous = self.root / "release"
        previous.mkdir()
        (previous / "current.txt").write_bytes(b"last valid package")

        def fail(project, staged):
            self.assertEqual(project, self.root / release.PROJ)
            staged.mkdir()
            (staged / "partial.csv").write_bytes(b"incomplete")
            raise subprocess.CalledProcessError(5, "kicad-cli")

        with (patch.object(toolchain, "ROOT", self.root), patch.object(release, "export", fail),
              self.assertRaises(subprocess.CalledProcessError)):
            release.main()
        self.assertEqual(list(self.root.iterdir()), [previous])
        self.assertEqual([p.name for p in previous.iterdir()], ["current.txt"])
        self.assertEqual((previous / "current.txt").read_bytes(), b"last valid package")
        with self.assertRaisesRegex(ValueError, "必须为空"):
            release.export(self.root, previous)

    def test_cli_failure_stops_immediately(self):
        with (patch.object(subprocess, "run", side_effect=subprocess.CalledProcessError(5, "erc")) as run,
              self.assertRaises(subprocess.CalledProcessError)):
            release._reports("board", "schematic", self.root / "reports")
        run.assert_called_once()
        self.assertTrue(run.call_args.kwargs["check"])

    def test_real_release_rejects_stale_slots_and_inner_copper(self):
        """先正常出包，再分别篡改 J1、J2 与内层，每次失败均保留全部旧文件。"""
        project = self.root / toolchain.PROJ
        package = self.root / "release"
        pcb = project / f"{toolchain.PROJ}.kicad_pcb"
        gen_pcb.generate(project)
        gen_sch.generate(pcb.with_suffix(".kicad_sch"))

        def hashes():
            return {path.relative_to(package).as_posix(): sha256(path.read_bytes()).hexdigest()
                    for path in package.rglob("*") if path.is_file()}

        with patch.object(toolchain, "ROOT", self.root):
            release.main()
            full = (package / "gerber" / f"{toolchain.PROJ}-F_Paste.gtp").read_text()
            first = (package / "first-stencil" / "RevD-first-F_Paste.gtp").read_text()
            self.assertNotIn("%TO.C,R20*%", first)
            self.assertEqual(full.count("D03*") - first.count("D03*"), 2)
            board = pcbnew.LoadBoard(str(pcb))
            for damaged in (full.replace("R20*", "R21*"), full.replace("D03*", "D01*", 1),
                            full.replace("%MOMM", "%MOIN"), first):
                with self.assertRaisesRegex(ValueError, "钢网"):
                    release._first_paste(damaged, board)
            original = pcb.read_bytes()
            saved = hashes()
            lines = (package / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
            self.assertCountEqual(lines, [f"{digest}  {name}" for name, digest in saved.items()
                                          if name != "SHA256SUMS"])
            for fault in ("J1", "J2", "双层板"):
                with self.subTest(fault=fault):
                    pcb.write_bytes(original)
                    board = pcbnew.LoadBoard(str(pcb))
                    if fault in ("J1", "J2"):
                        fp = board.FindFootprintByReference(fault)
                        drill = gen_pcb.point(.6, 1.4) if fault == "J1" else gen_pcb.point(1.2, 3.7)
                        fp.FindPadByNumber("1").SetDrillSize(drill)
                    else:
                        # VBUS 两过孔之间的线移至内层后仍连通，双层导出会丢失该线。
                        board.SetCopperLayerCount(4)
                        tracks = [t for t in board.GetTracks() if type(t) is pcbnew.PCB_TRACK
                                  and t.GetNetname() == "VBUS" and t.GetLayer() == pcbnew.B_Cu]
                        self.assertTrue(tracks)
                        for track in tracks:
                            track.SetLayer(pcbnew.In1_Cu)
                    pcbnew.SaveBoard(str(pcb), board)
                    if fault == "双层板":
                        release.run("pcb", "drc", "--schematic-parity", "--severity-all",
                                    "--exit-code-violations", "-o", project / "inner.rpt", pcb)
                    with self.assertRaisesRegex(ValueError, fault):
                        release.main()
                    self.assertEqual(hashes(), saved)
                    self.assertFalse(list(self.root.glob(".review-*")))

    def test_drc_success_requires_three_explicit_empty_lists(self):
        path = self.root / "report.json"
        keys = ("unconnected_items", "schematic_parity", "violations")
        clean = dict.fromkeys(keys, [])
        path.write_text(json.dumps(clean), encoding="utf-8")
        release._check_report(path, "drc")
        for key in keys:
            report = {**clean, key: [{"severity": "warning"}]}
            path.write_text(json.dumps(report), encoding="utf-8")
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                release._check_report(path, "drc")
            del report[key]
            path.write_text(json.dumps(report), encoding="utf-8")
            with self.subTest(missing=key), self.assertRaises(KeyError):
                release._check_report(path, "drc")

    def test_erc_rejects_empty_or_failed_sheets(self):
        path = self.root / "report.json"
        for sheets in ([], [{"violations": []}, {"violations": [{"severity": "error"}]}]):
            path.write_text(json.dumps({"sheets": sheets}), encoding="utf-8")
            with self.assertRaises(ValueError):
                release._check_report(path, "erc")

    def test_suppressed_checks_and_altered_rules(self):
        project = self.root / "sample.kicad_pro"
        rules = self.root / "sample.kicad_dru"
        settings = {"drc_exclusions": [], "rule_severities": dict.fromkeys(
            ["clearance", "shorting_items", "unconnected_items", "footprint_symbol_mismatch",
             "track_width", "invalid_outline", "lib_footprint_mismatch"], "error")}

        def check():
            project.write_text(json.dumps({"board": {"design_settings": settings}}), encoding="utf-8")
            release._check_rules(project, rules)

        rules.write_text(gen_pcb.DRU, encoding="utf-8")
        check()
        with patch.dict(settings, drc_exclusions=["exclude"]), self.assertRaises(ValueError):
            check()
        with (patch.dict(settings["rule_severities"], unconnected_items="ignore"),
              self.assertRaisesRegex(ValueError, "unconnected_items")):
            check()
        rules.write_text(gen_pcb.DRU.replace("0.15mm", "0.10mm"), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "DRU"):
            check()

    def test_stale_missing_and_duplicate_slots(self):
        path = self.root / "PTH.drl"
        line = "X20Y-10G85X20Y-12.2\n"
        sample = "M48\nMETRIC\nT1C0.800\n%\nT1\n" + line + "M30\n"
        expected = [(20, -11.1, 0.8, 3.0)]
        path.write_text(sample, encoding="utf-8")
        release._verify_drill(path, expected)
        for bad in (sample.replace("0.800", "1.200"), sample.replace("-12.2", "-12.5"),
                    sample.replace(line, ""), sample.replace(line, line * 2), sample[:-4]):
            path.write_text(bad, encoding="utf-8")
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                release._verify_drill(path, expected)

    def test_wrong_position_package_side_or_rotation(self):
        board = gen_pcb.Board().board
        materials = {"J1": release._materials(board)["J1"]}
        fp, (value, package, _) = materials["J1"]
        x, y = pcbnew.ToMM(fp.GetPosition())
        path = self.root / "pos.csv"
        row = ["J1", value, package, x, -y, fp.GetOrientationDegrees(), "top"]
        for i, change in enumerate(("J9", "wrong", "other", x + 1, y, row[5] + 90, "bottom")):
            wrong = row.copy()
            wrong[i] = change
            with path.open("w", encoding="utf-8", newline="") as f:
                csv.writer(f).writerows([["Ref", "Val", "Package", "PosX", "PosY", "Rot", "Side"], wrong])
            with self.subTest(column=i), self.assertRaises(ValueError):
                release._read_positions(path, materials)

    def test_real_position_export_and_assembly_variants(self):
        board = gen_pcb.Board().board
        pcb = self.root / f"{release.PROJ}.kicad_pcb"
        pcbnew.SaveBoard(str(pcb), board)
        release._tables(pcb, board, self.root)
        full = {p["ref"] for p in release.design.PARTS if p["lcsc"]}
        self.assertTrue({"J1", "J2", "R20"} <= full)
        self.assertFalse(any(ref.startswith(("H", "TP")) for ref in full))
        for suffix, omit in (("", set()), ("-smt", {"J2"}), ("-first", {"J2", "R20"})):
            for ext in ("cpl", "bom"):
                path = self.root / f"{release.PROJ}{suffix}-{ext}.csv"
                with path.open(encoding="utf-8-sig", newline="") as f:
                    refs = [r for row in csv.DictReader(f) for r in row["Designator"].split(",")]
                with self.subTest(file=path.name):
                    self.assertCountEqual(refs, full - omit)


if __name__ == "__main__":
    unittest.main()
