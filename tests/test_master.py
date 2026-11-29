from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from privatelm_worker.master import choose_model, worker_endpoints, remote_devices


class ModelSelectionTests(unittest.TestCase):
    def test_multiple_worker_addresses(self):
        self.assertEqual(worker_endpoints(["192.168.1.2,192.168.1.3:50053", "192.168.1.2:50052"]),
                         ["192.168.1.2:50052", "192.168.1.3:50053"])
        for invalid in ["", "localhost", "192.168.1.3:0"]:
            with self.assertRaises(ValueError):
                worker_endpoints([invalid])

    def test_rpc_device_enumeration(self):
        from subprocess import CompletedProcess
        output = "  RPC0: 192.168.1.2:50052 (123 MiB, 100 MiB free)\n  RPC1: 192.168.1.3:50052 (123 MiB, 100 MiB free)"
        with patch("subprocess.run", return_value=CompletedProcess([], 0, output)):
            self.assertEqual(remote_devices("server", ["192.168.1.2:50052", "192.168.1.3:50052"]),
                             [("RPC0", "192.168.1.2:50052", 100), ("RPC1", "192.168.1.3:50052", 100)])
            with self.assertRaises(ValueError):
                remote_devices("server", ["192.168.1.4:50052"])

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
