"""Exercise the native build's cache and patch without accessing the network."""
import hashlib
from io import BytesIO
from pathlib import Path
import runpy
import shutil
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
native = runpy.run_path(str(ROOT / "tools/prepare_native.py"))


class NativeSourcesTest(unittest.TestCase):
    def test_cache_requires_matching_digest(self):
        data = b"release"
        pin = {"sourceUrl": "https://example.invalid/archive", "sha256": hashlib.sha256(data).hexdigest()}
        with tempfile.TemporaryDirectory() as tmp, patch("urllib.request.urlopen") as fetch:
            cache = Path(tmp)
            fetch.return_value = BytesIO(data)
            path = native["archive"](pin, cache)
            path.write_bytes(b"corrupt")
            fetch.return_value = BytesIO(b"wrong release")
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                native["archive"](pin, cache)
            fetch.return_value = BytesIO(data)
            self.assertEqual(native["archive"](pin, cache).read_bytes(), data)

    def test_offline_rebuild_in_checkout(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as tmp, \
                patch("urllib.request.urlopen", side_effect=AssertionError("unexpected download")):
            build = Path(tmp)
            shutil.copytree(ROOT / "build/native-downloads", build / "native-downloads")
            native["prepare"](build)
            tracker = build / "native-sources/poptracker"
            header = tracker / "core/direction.h"
            self.assertIn("[[maybe_unused]]", header.read_text())
            self.assertIn("struct PackFile", (tracker / "luasandbox/packfile.h").read_text())
            timestamp = header.stat().st_mtime_ns
            stale = tracker / "core/stale.cpp"
            stale.touch()
            native["prepare"](build)
            self.assertFalse(stale.exists())
            self.assertEqual(header.stat().st_mtime_ns, timestamp)


if __name__ == "__main__":
    unittest.main()
