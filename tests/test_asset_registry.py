import unittest
from fastapi import HTTPException
from app.asset_registry import private_ip, VENDORS, MAC_RE

class AssetRegistryTests(unittest.TestCase):
    def test_private_management_ip_is_normalized(self):
        self.assertEqual(private_ip("192.168.10.1"), "192.168.10.1")

    def test_public_ip_is_rejected(self):
        with self.assertRaises(HTTPException):
            private_ip("8.8.8.8")

    def test_invalid_ip_is_rejected(self):
        with self.assertRaises(HTTPException):
            private_ip("not-an-ip")

    def test_vendor_allowlist(self):
        self.assertIn("ZTE", VENDORS)
        self.assertIn("Huawei", VENDORS)
        self.assertIn("FiberHome", VENDORS)

    def test_mac_validation_pattern(self):
        self.assertTrue(MAC_RE.fullmatch("AA:BB:CC:DD:EE:FF"))
        self.assertFalse(MAC_RE.fullmatch("AA:BB:CC:DD:EE"))

if __name__ == "__main__":
    unittest.main()
