import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from app.olt_inventory import _parse, _build_topology, _persist_inventory, ENTERPRISE_HINTS, SUPPORTED


class OltInventoryTests(unittest.TestCase):
    def test_supported_models(self):
        self.assertEqual(set(SUPPORTED), {
            "zte_c320", "zte_c620", "fiberhome_an5516",
            "huawei_ma5600", "huawei_ma5800"
        })

    def test_zte_enterprise_hint(self):
        self.assertEqual(ENTERPRISE_HINTS["1.3.6.1.4.1.3902"], "ZTE")

    def test_persists_olt_and_poll_history(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch("app.olt_inventory.DATA_DIR", root), patch("app.olt_inventory.DB_PATH", root / "test.db"):
                asset_id = _persist_inventory("192.168.1.10", "ZTE", "C320",
                    {"name": "OLT-POP-01", "description": "ZTE OLT", "object_id": "1.3.6.1.4.1.3902.1"},
                    {"interfaces": [{"index": 1, "name": "gpon-olt_1/1/1"}], "components": []})
                self.assertGreater(asset_id, 0)
    def test_parse_snmp_string(self):
        rows = _parse(['.1.3.6.1.2.1.1.5.0 = STRING: "OLT-POP-01"'])
        self.assertEqual(rows[0]["oid"], ".1.3.6.1.2.1.1.5.0")
        self.assertEqual(rows[0]["value"], "OLT-POP-01")

    def test_parse_integer(self):
        rows = _parse([".1.3.6.1.2.1.2.2.1.8.1 = INTEGER: 1"])
        self.assertEqual(rows[0]["value"], "1")

    def test_builds_parent_child_component_tree(self):
        data = {
            "entityName": [
                {"oid": ".1.3.6.1.2.1.47.1.1.1.1.7.1", "value": "Chassis"},
                {"oid": ".1.3.6.1.2.1.47.1.1.1.1.7.2", "value": "Slot 1"},
            ],
            "entityContainedIn": [
                {"oid": ".1.3.6.1.2.1.47.1.1.1.1.4.1", "value": "0"},
                {"oid": ".1.3.6.1.2.1.47.1.1.1.1.4.2", "value": "1"},
            ],
            "ifName": [{"oid": ".1.3.6.1.2.1.31.1.1.1.1.7", "value": "gpon-olt_1/1/1"}],
            "ifOperStatus": [{"oid": ".1.3.6.1.2.1.2.2.1.8.7", "value": "1"}],
        }
        topology = _build_topology(data)
        self.assertEqual(topology["components"][1]["parent_index"], 1)
        self.assertEqual(topology["components"][0]["children"], [2])
        self.assertEqual(topology["interfaces"][0]["name"], "gpon-olt_1/1/1")
        self.assertEqual(topology["interfaces"][0]["oper_status"], "1")


if __name__ == "__main__":
    unittest.main()
