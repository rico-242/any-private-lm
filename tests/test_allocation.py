from pathlib import Path
import struct
import tempfile
import unittest

from privatelm_worker.allocation import allocate, block_count


class AllocationTests(unittest.TestCase):
    def test_automatic_offloads_more_than_one_layer_per_worker(self):
        layers, weights = allocate(14000, 40, 8000, [8000, 16000])
        self.assertEqual(layers, 31)
        self.assertEqual(weights, [6000, 12000])

    def test_small_workers_are_capped_and_master_retains_layers(self):
        layers, _ = allocate(14000, 40, 32000, [1000])
        self.assertEqual(layers, 1)

    def test_explicit_worker_share_and_manual_override(self):
        self.assertEqual(allocate(14000, 40, 16000, [32000], worker_share=80)[0], 32)
        self.assertEqual(allocate(14000, 40, 16000, [1000], layers=20)[0], 20)
        with self.assertRaises(ValueError):
            allocate(14000, 40, 16000, [1000], worker_share=80)
        for share in (0, 101, float("nan")):
            with self.assertRaises(ValueError):
                allocate(100, 40, 10000, [10000], worker_share=share)

    def test_insufficient_cluster_capacity(self):
        with self.assertRaisesRegex(ValueError, "cluster budget"):
            allocate(14000, 40, 1000, [1000, 1000])

    def test_metadata_skips_string_arrays_and_reads_architecture_blocks(self):
        def text(value):
            data = value.encode()
            return struct.pack("<Q", len(data)) + data
        header = b"GGUF" + struct.pack("<IQQ", 3, 0, 3)
        header += text("tokenizer.ggml.tokens") + struct.pack("<IIQ", 9, 8, 2) + text("hello") + text("world")
        header += text("general.architecture") + struct.pack("<I", 8) + text("llama")
        header += text("llama.block_count") + struct.pack("<II", 4, 40)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "model.gguf"
            path.write_bytes(header)
            self.assertEqual(block_count(path), 40)
            path.write_bytes(header[:-1])
            with self.assertRaises(ValueError):
                block_count(path)
