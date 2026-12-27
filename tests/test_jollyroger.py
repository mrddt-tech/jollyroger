import io
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import jollyroger


ROOT = Path(__file__).resolve().parents[1]


class JollyRogerTests(unittest.TestCase):
    def setUp(self):
        temp = ROOT / "temp"
        temp.mkdir(exist_ok=True)
        workspace = self.enterContext(TemporaryDirectory(dir=temp))
        self.base = Path(workspace) / "tool"
        self.project = Path(workspace) / "project"
        self.project.mkdir()
        self.target = self.project / "text.txt"
        self.target.write_bytes(b"first\r\nsecond\r\nthird\n")

    def write(self, name, text):
        path = self.base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
        return path

    def jol(self, name, find, replace, target="text.txt"):
        return self.write(name, (
            f'---\ntarget = "{target}"\ndescription = "Test patch"\n---\n'
            f"[find]{find}[/find]\n[replace]{replace}[/replace]\n"
        ))

    def run_patches(self):
        with redirect_stdout(io.StringIO()) as output:
            status = jollyroger.run(self.base, self.project)
        return status, output.getvalue()

    def test_cli_nested_patch_matches_crlf_and_preserves_untouched_bytes(self):
        script = self.base / "jollyroger.py"
        script.parent.mkdir()
        script.write_bytes((ROOT / script.name).read_bytes())
        self.jol("shared/a/b/c/edit.jol", "\r\nfirst\r\nsecond\r\n", "\n  new\nline\n")
        self.jol("ignored/extra.jol", "third", "WRONG")
        self.jol("other.jol", "third", "WRONG")
        args = [sys.executable, str(script)]
        first = subprocess.run(args, cwd=self.project, capture_output=True, text=True, check=True)
        self.assertIn("shared/a/b/c/edit.jol: patched", first.stdout)
        self.assertEqual(self.target.read_bytes(), b"  new\r\nline\r\nthird\n")
        again = subprocess.run(args, cwd=self.project, capture_output=True, text=True, check=True)
        self.assertIn("already patched", again.stdout)

    def test_non_atomic_failure_does_not_stop_later_patch(self):
        self.jol("shared/a.jol", "absent", "no")
        self.jol("private/b.jol", "second", "")
        status, output = self.run_patches()
        self.assertEqual(status, 1)
        self.assertIn("text not found", output)
        self.assertIn("private/b.jol: patched", output)
        self.assertEqual(self.target.read_bytes(), b"first\r\n\r\nthird\n")

    def test_empty_marker_aborts_group_but_does_not_apply_to_subfolder(self):
        self.write("shared/.atomic", "")
        self.jol("shared/a.jol", "first", "changed")
        self.write("shared/b.jol", "malformed")
        self.jol("shared/sub/a.jol", "third", "last")
        status, output = self.run_patches()
        self.assertEqual(status, 1)
        self.assertIn("group skipped; no files written", output)
        self.assertEqual(self.target.read_bytes(), b"first\r\nsecond\r\nlast\n")

    def test_selective_group_stages_in_order_before_unlisted_patch(self):
        self.write("shared/.atomic", "a.jol\nc.jol\n")
        self.jol("shared/a.jol", "first", "step")
        self.jol("shared/b.jol", "third", "done")
        self.jol("shared/c.jol", "step", "final")
        status, output = self.run_patches()
        self.assertEqual(status, 0)
        self.assertLess(output.index("c.jol"), output.index("b.jol"))
        self.assertEqual(self.target.read_bytes(), b"final\r\nsecond\r\ndone\n")

    def test_invalid_marker_leaves_local_patches_untouched(self):
        self.write("private/.atomic", "nested/extra.jol\n")
        self.jol("private/local.jol", "first", "changed")
        self.jol("private/nested/extra.jol", "third", "last")
        status, output = self.run_patches()
        self.assertEqual(status, 1)
        self.assertIn("folder skipped", output)
        self.assertEqual(self.target.read_bytes(), b"first\r\nsecond\r\nlast\n")

    def test_write_failure_restores_all_attempted_targets(self):
        other = self.project / "other.txt"
        other.write_bytes(b"before\n")
        self.write("shared/.atomic", "")
        self.jol("shared/a.jol", "first", "changed")
        self.jol("shared/b.jol", "before", "after", "other.txt")
        original_write = Path.write_bytes

        def fail_partial_write(path, data):
            if path == other and data == b"after\n":
                original_write(path, b"af")
                raise OSError("simulated partial write")
            return original_write(path, data)

        with patch.object(Path, "write_bytes", fail_partial_write):
            status, output = self.run_patches()
        self.assertEqual(status, 1)
        self.assertIn("write failed", output)
        self.assertNotIn("✅", output)
        self.assertEqual(self.target.read_bytes(), b"first\r\nsecond\r\nthird\n")
        self.assertEqual(other.read_bytes(), b"before\n")

    def test_first_literal_match_and_idempotent_expansion(self):
        self.target.write_bytes(b"x.\rx.\r")
        self.jol("shared/a.jol", "x.", "x.\nextra")
        self.assertEqual(self.run_patches()[0], 0)
        self.assertEqual(self.target.read_bytes(), b"x.\rextra\rx.\r")
        self.assertIn("already patched", self.run_patches()[1])
        self.assertEqual(self.target.read_bytes(), b"x.\rextra\rx.\r")

    def test_allow_blank_lines_inside_patch(self):
        self.target.write_bytes(b"\nitem\n")
        self.jol("shared/a.jol", "\n\nitem\n\n", "\n\nresult\n\n")
        self.assertEqual(self.run_patches()[0], 0)
        self.assertEqual(self.target.read_bytes(), b"\nresult\n")


if __name__ == "__main__":
    unittest.main()
