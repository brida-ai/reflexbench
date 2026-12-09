import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "build_release_manifest.py"
# release/v1-manifest.json describes the v1.0.0 tag and must never be regenerated.
FROZEN_V1_MANIFEST_SHA256 = "72a0c2880222307d8d76986387b73d18e315cc107097bac5e9ddbd5c663cd995"


def run(*args):
    return subprocess.run([sys.executable, "-I", str(TOOL), *args], capture_output=True, text=True)


class ReleaseManifestTest(unittest.TestCase):
    def test_frozen_v1_manifest_is_untouched(self):
        data = (ROOT / "release" / "v1-manifest.json").read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(), FROZEN_V1_MANIFEST_SHA256)

    def test_build_then_check_and_detect_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs").mkdir()
            (root / "docs" / "a.md").write_text("a\n")
            (root / "__pycache__").mkdir()
            (root / "__pycache__" / "x.pyc").write_bytes(b"ignored")
            manifest = "release/v9-manifest.json"
            built = run("--root", tmp, "--manifest", manifest, "--release-candidate", "9.0.0",
                        "--visibility-target", "public")
            self.assertEqual(built.returncode, 0, built.stderr)
            payload = json.loads((root / manifest).read_text())
            self.assertEqual([f["path"] for f in payload["files"]], ["docs/a.md"])
            self.assertEqual((payload["release_candidate"], payload["visibility_target"],
                              payload["benchmark_version"]), ("9.0.0", "public", "1.0.0"))
            self.assertEqual(run("--root", tmp, "--manifest", manifest, "--check").returncode, 0)
            (root / "docs" / "a.md").write_text("changed\n")
            drift = run("--root", tmp, "--manifest", manifest, "--check")
            self.assertEqual(drift.returncode, 1)
            self.assertIn("does not match", drift.stderr)

    def test_manifest_path_is_required(self):
        # A run without --manifest must not fall back to, and overwrite, the frozen v1 manifest.
        with tempfile.TemporaryDirectory() as tmp:
            result = run("--root", tmp)
            self.assertEqual(result.returncode, 2)
            self.assertIn("--manifest", result.stderr)
            self.assertFalse((Path(tmp) / "release").exists())

    def test_check_reports_missing_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = run("--root", tmp, "--manifest", "release/none.json", "--check")
            self.assertEqual(missing.returncode, 1)
            self.assertIn("missing", missing.stderr)


if __name__ == "__main__":
    unittest.main()
