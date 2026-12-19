"""Shared strict JSON and artifact-path behavior used by the sole metadata contract."""

from pathlib import Path
import tempfile
import unittest

from src.contracts.io import loads_json, read_json, resolve_path, write_json


class MetadataIOTests(unittest.TestCase):
    def test_json_round_trip_preserves_vietnamese_and_formula_text(self):
        value = {"text": "Phương trình bậc hai", "formula": r"x^2 + 2x + 1 = 0"}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "metadata.json"
            write_json(path, value)
            self.assertEqual(read_json(path), value)

    def test_json_rejects_duplicate_keys_nonfinite_values_and_invalid_unicode(self):
        for source in ('{"a":1,"a":2}', '{"value":NaN}', '{"value":Infinity}'):
            with self.subTest(source=source), self.assertRaises(ValueError):
                loads_json(source)
        with self.assertRaises(ValueError):
            loads_json('{"value":"\\ud800"}')

    def test_artifact_paths_reject_traversal_and_absolute_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            for value in ("../outside.png", "/tmp/outside.png", "a\\b.png", "./a.png"):
                with self.subTest(value=value), self.assertRaises(ValueError):
                    resolve_path(directory, value)

    def test_artifact_resolution_rejects_symlinks_that_escape_root(self):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as outside:
            root = Path(directory)
            (root / "escape").symlink_to(outside, target_is_directory=True)
            with self.assertRaises(ValueError):
                resolve_path(root, "escape/file.png")


if __name__ == "__main__":
    unittest.main()
