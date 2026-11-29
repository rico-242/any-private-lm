from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from privatelm_worker.master import choose_model


class ModelSelectionTests(unittest.TestCase):
    def test_directory_with_one_model(self):
        with tempfile.TemporaryDirectory() as folder:
            model = Path(folder) / "test.gguf"
            model.write_bytes(b"GGUFtest")
            self.assertEqual(choose_model(folder), model.resolve())
            self.assertEqual(choose_model(f'"{model}"'), model.resolve())

    def test_multiple_models(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ("a.gguf", "b.GGUF"):
                (Path(folder) / name).write_bytes(b"GGUFtest")
            with patch("builtins.input", return_value="2"):
                self.assertEqual(choose_model(folder).name, "b.GGUF")
            with patch("builtins.input", return_value="0"):
                with self.assertRaisesRegex(ValueError, "model number"):
                    choose_model(folder)

    def test_empty_folder_missing_file_and_invalid_header(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError, "No GGUF"):
                choose_model(folder)
            with self.assertRaisesRegex(ValueError, "does not exist"):
                choose_model(str(Path(folder) / "missing.gguf"))
            model = Path(folder) / "bad.gguf"
            model.write_bytes(b"oops")
            with self.assertRaisesRegex(ValueError, "Expected a GGUF"):
                choose_model(str(model))
