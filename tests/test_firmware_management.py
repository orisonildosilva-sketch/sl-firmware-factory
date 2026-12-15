import hashlib
import tempfile
import unittest
from pathlib import Path

from app.firmware_management import sha256_file, VENDORS, ALLOWED_EXTENSIONS


class FirmwareManagementTests(unittest.TestCase):
    def test_sha256_is_calculated_incrementally(self):
        expected = hashlib.sha256(b"firmware-test").hexdigest()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "image.bin"
            path.write_bytes(b"firmware-test")
            self.assertEqual(sha256_file(path), expected)

    def test_supported_vendor_catalog(self):
        self.assertIn("FiberHome", VENDORS)
        self.assertIn("Huawei", VENDORS)
        self.assertIn("ZTE", VENDORS)

    def test_bin_extension_is_allowed(self):
        self.assertIn(".bin", ALLOWED_EXTENSIONS)


if __name__ == "__main__":
    unittest.main()
