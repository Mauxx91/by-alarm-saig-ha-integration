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
    def test_exit_push_duration_survives_motion_and_duplicates(self):
        trace = api.DiscoveryTrace()
        trace.snapshot([AREA], 1)
        trace.start = 100
        label = "SS_Area_Saig2#1"
        with patch.object(api.time, "monotonic", side_effect=[101, 102, 110, 131]):
            trace.record("push", label, api._EXIT, "True")
            trace.record("push", label, api._EXIT, True)
            trace.record("poll", label, api._EXIT, "False")
            trace.record("push", label, api._EXIT, False)
        for i in range(300):
            trace.record("push", "zone", "SFE_State_Opened", bool(i % 2))
        report = trace.report()
        self.assertEqual(report["exit_buzzer_intervals"][0]["observed_ms"], 30000)
        self.assertEqual(report["arming_timeline"][-1]["field"], api._EXIT)

    def test_no_interval_across_sessions(self):
        trace = api.DiscoveryTrace()
        trace.snapshot([AREA], 1)
        trace.record("push", "area", api._EXIT, True)
        trace.snapshot([AREA], 2)
        trace.record("push", "area", api._EXIT, False)
        self.assertFalse(trace.report()["exit_buzzer_intervals"])

    def test_battery_and_nested_timer(self):
        for token in ("95%", "12.5 V", "Low", "3"):
            self.assertEqual(api._sample(api._BATTERY, token), token)
        self.assertEqual(api._sample(api._BATTERY, "private-value"), "unrecognized")
        self.assertEqual(api._sample(api._EXIT, '{"remainingSeconds":29,"token":"private"}'),
                         {"remainingSeconds": 29})

    def test_extra_area_timer_is_diagnostic_only(self):
        trace = api.DiscoveryTrace()
        trace.snapshot([AREA], 1)
        msg = {"args": [{"idsf": 10, "elements": [
            {"sfetype": "SFE_State_ExitCountdown", "value": "28"},
            {"sfetype": "SFE_State_EntryCode", "value": "1234"},
        ]}]}
        trace.push(msg, {10: ["SFE_State_Insert"]}, 1)
        self.assertEqual(trace.report()["arming_timeline"][-1]["value"], 28)
        self.assertNotIn("EntryCode", json.dumps(trace.report()))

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
