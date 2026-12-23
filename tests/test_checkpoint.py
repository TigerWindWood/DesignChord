"""Test the legacy reader without importing torch or loading a real pickle."""

import argparse
import hashlib
import importlib.util
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "esm_if1_cpu.py"
spec = importlib.util.spec_from_file_location("esm_if1_cpu", SCRIPT)
reader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reader)


class CheckpointTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / "test.bin"
        self.file.write_bytes(b"fixture")
        self.allowed = [int]
        self.torch = SimpleNamespace(
            serialization=SimpleNamespace(
                get_safe_globals=lambda: self.allowed,
                add_safe_globals=self.allowed.extend,
                clear_safe_globals=self.allowed.clear,
            ),
            load=Mock(),
        )

    def test_unknown_legacy_file_never_loaded(self):
        with self.assertRaisesRegex(ValueError, "original ESM-IF1"):
            reader.read_weights(self.torch, self.file)
        self.torch.load.assert_not_called()
        self.assertEqual(self.allowed, [int])

    def test_restore_globals_even_on_failure(self):
        def load(handle, *, map_location, weights_only):
            self.assertEqual(handle.read(), b"fixture")
            self.assertEqual(map_location, "cpu")
            self.assertIs(weights_only, True)
            self.assertEqual(self.allowed, [argparse.Namespace])
            raise ValueError("broken fixture")

        self.torch.load.side_effect = load
        with patch.object(reader, "IF1_SHA256", hashlib.sha256(b"fixture").hexdigest()):
            with self.assertRaisesRegex(ValueError, "broken fixture"):
                reader.read_weights(self.torch, self.file)
        self.assertEqual(self.allowed, [int])

    def test_no_unrestricted_fallback(self):
        self.torch.serialization = SimpleNamespace()
        with self.assertRaisesRegex(RuntimeError, "newer PyTorch"):
            reader.read_weights(self.torch, self.file)
        self.torch.load.assert_not_called()
