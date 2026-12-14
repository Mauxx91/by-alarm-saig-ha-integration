"""Temporary tests for the SAIG2 zone discovery comparison."""
import json
from types import SimpleNamespace
import unittest

from test_panels import _load, const, status, zone

diagnostics = _load("diagnostics")


class ZoneDiscoveryTests(unittest.IsolatedAsyncioTestCase):
    async def export(self, data):
        observer = SimpleNamespace(report=lambda: {"connected": True})
        co = SimpleNamespace(data=data, ws_observer=observer)
        hass = SimpleNamespace(data={const.DOMAIN: {"entry": co}})
        return await diagnostics.async_get_config_entry_diagnostics(hass, SimpleNamespace(entry_id="entry"))

    async def test_classification_hints_and_redaction(self):
        blocks = [{"sstype": "SS_SaiPlant_All_Saig2"}]
        for number, kind in enumerate(("private-a", "private-b", "private-a"), 1):
            item = zone(123456, number, "private-room", opened=True)
            item.update(icon=kind, token="private-token", sensorType="PIR")
            item["elements"].extend([
                {"sfetype": "SFE_State_ZoneType", "value": "12"},
                {"sfetype": "SFE_State_Unexpected", "value": "private-value"},
            ])
            blocks.append(item)
        report = await self.export(status(blocks))
        rows = report["zone_discovery"]
        self.assertEqual([r["numero_zona"] for r in rows], [1, 2, 3])
        self.assertEqual([r["hints"]["icon"] for r in rows], ["group-1", "group-2", "group-1"])
        self.assertEqual(rows[0]["hints"]["sensorType"], "pir")
        self.assertEqual(rows[0]["hints"]["SFE_State_ZoneType"], "12")
        self.assertIn("SFE_State_Unexpected", rows[0]["fields"])
        for secret in ("private-", "123456", "True"):
            self.assertNotIn(secret, json.dumps(rows))

    async def test_technical_zone_is_diagnostic_only(self):
        data = status([{"sstype": "SS_SaiPlant_All_Saig2"},
                       {"sstype": "SS_Zone_Technical", "elements": [None], "icon": {}}])
        self.assertEqual(data.zones, [])
        self.assertIsNone((await self.export(data))["zone_discovery"][0]["numero_zona"])

    async def test_legacy_unchanged(self):
        self.assertEqual(await self.export(status([])), {"websocket": {"connected": True}})
