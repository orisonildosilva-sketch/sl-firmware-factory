import unittest
from app.olt_inventory import _parse, SUPPORTED

class OltInventoryTests(unittest.TestCase):
    def test_supported_models(self):
        self.assertEqual(set(SUPPORTED), {
            "zte_c320", "zte_c620", "fiberhome_an5516",
            "huawei_ma5600", "huawei_ma5800"
        })

    def test_parse_snmp_string(self):
        rows = _parse(['.1.3.6.1.2.1.1.5.0 = STRING: "OLT-POP-01"'])
        self.assertEqual(rows[0]["oid"], ".1.3.6.1.2.1.1.5.0")
        self.assertEqual(rows[0]["value"], "OLT-POP-01")

    def test_parse_integer(self):
        rows = _parse([".1.3.6.1.2.1.2.2.1.8.1 = INTEGER: 1"])
        self.assertEqual(rows[0]["value"], "1")

if __name__ == "__main__":
    unittest.main()
