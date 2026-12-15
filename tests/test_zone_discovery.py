"""Offline investigation of SAIG2 discovery, timing and optional Armed notifications."""
import json
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from test_panels import _load, api, const, zone
from test_subscription import AREA, OK, make_client, notification

diagnostics = _load("diagnostics")
ZONE = zone(20, 7, "private-room")
ZONE["elements"].append({"sfetype": "SFE_State_Armed", "value": "False"})


class DiscoveryTests(unittest.IsolatedAsyncioTestCase):
    async def poll(self, client, *replies):
        client._send_and_wait = AsyncMock(side_effect=[{}, {}, {"result": [AREA, ZONE]}, *replies])
        with patch.object(api.asyncio, "sleep", new_callable=AsyncMock):
            return await client.async_get_status()

    async def test_export_and_timeline(self):
        client = make_client()
        status = await self.poll(client, OK)
        self.assertIn(api._ARMED, client.subscription_targets[20])
        msg = notification()
        msg["args"][0]["elements"] = [{"sfetype": api._ARMED, "value": True}]
        client.trace.push(msg, client.subscription_targets, 1)
        client.trace.push(msg, client.subscription_targets, 2)
        co = SimpleNamespace(client=client, data=status, ws_observer=SimpleNamespace(report=lambda: {}))
        hass = SimpleNamespace(data={const.DOMAIN: {"entry": co}})
        report = await diagnostics.async_get_config_entry_diagnostics(hass, SimpleNamespace(entry_id="entry"))
        trace = report["sai_discovery"]
        self.assertEqual(trace["latest_poll"][1]["block"], "SS_Zone:7")
        self.assertEqual(trace["latest_poll"][1]["values"][api._ARMED], "False")
        self.assertEqual([e["source"] for e in trace["timeline"] if e["field"] == api._ARMED], ["poll", "push"])
        self.assertNotIn("private-", json.dumps(report))

    async def test_rejection_restores_normal_subscription(self):
        client = make_client()
        await self.poll(client, api.ByAlarmError(2, "register"), OK)
        self.assertEqual(client.subscription_status, "accepted")
        self.assertNotIn(api._ARMED, client.subscription_targets[20])
        self.assertIn("SFE_State_AlarmInfo", client.subscription_targets[20])
        self.assertEqual(client.trace.fallback, {"error": 2})

    async def test_poll_only_and_bound(self):
        client = make_client(False)
        await self.poll(client)
        self.assertEqual(client._send_and_wait.await_count, 3)
        for i in range(300):
            client.trace.record("push", "zone", api._ARMED, bool(i % 2))
        self.assertEqual(len(client.trace.report()["timeline"]), 256)

    def test_numeric_timer_and_filter(self):
        self.assertEqual(api._sample("SFE_State_ExitTime", "30"), 30)
        self.assertIsNone(api._sample("SFE_State_EntryCode", "1234"))
        self.assertIsNone(api._sample("SFE_State_ExitTime", "private-value"))
        self.assertIsNone(api._sample("SFE_Cmd_Insert", "1234"))
        self.assertEqual(api._sample("SFE_AvailableInsertMode",
                         '[{"mode":"ParA","exitDelay":30,"name":"private-room"}]'),
                         [{"mode": "ParA", "exitDelay": 30}])
