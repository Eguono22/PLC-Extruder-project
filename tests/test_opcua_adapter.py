"""Tests for OPC UA adapter mapping helpers."""

import asyncio

from extruder_app.plc_adapters import OpcUaPlcAdapter


class TestOpcUaAdapterHelpers:
    def test_build_snapshot_maps_twincat_values(self):
        adapter = OpcUaPlcAdapter.__new__(OpcUaPlcAdapter)
        adapter._cached_alarms = []
        values = {
            "state": "RUNNING",
            "scan_number": 25,
            "run_time_s": 12.5,
            "safety_state": "SAFE",
            "alarm_summary": 0,
            "alarm_any": True,
            "alarm_warning": False,
            "alarm_acknowledged": True,
            "heater_all_at_setpoint": True,
            "die_at_setpoint": True,
            "feed_rate_setpoint": 50.0,
            "screw_rpm_setpoint": 80.0,
            "zone1_sp": 180.0,
            "zone2_sp": 200.0,
            "zone3_sp": 220.0,
            "zone4_sp": 230.0,
            "die_sp": 235.0,
            "recipe_name": "Default Extrusion",
            "zone1_temp": 180.0,
            "zone2_temp": 200.0,
            "zone3_temp": 220.0,
            "zone4_temp": 230.0,
            "die_temp": 235.0,
            "pressure_bar": 110.0,
            "motor_rpm": 80.0,
            "motor_current": 35.0,
            "feeder_rate": 50.0,
            "hopper_level": 82.0,
        }

        snapshot = adapter._build_snapshot(values)

        assert snapshot["state"] == "RUNNING"
        assert snapshot["heater"]["all_at_setpoint"] is True
        assert snapshot["die"]["melt_pressure_bar"] == 110.0
        assert snapshot["motor"]["actual_rpm"] == 80.0
        assert snapshot["active_alarms"][0]["acknowledged"] is True

    def test_node_builder_uses_prefix(self):
        adapter = OpcUaPlcAdapter.__new__(OpcUaPlcAdapter)
        adapter.node_prefix = "ns=4;s="
        assert adapter._node("gExtruderStatus.State") == "ns=4;s=gExtruderStatus.State"

    def test_diagnostics_include_endpoint_and_prefix(self):
        adapter = OpcUaPlcAdapter.__new__(OpcUaPlcAdapter)
        adapter.endpoint = "opc.tcp://127.0.0.1:4840"
        adapter.node_prefix = "ns=2;s="
        adapter._last_poll_succeeded = True
        adapter._last_error = ""
        diagnostics = adapter.diagnostics()
        assert diagnostics["endpoint"] == "opc.tcp://127.0.0.1:4840"
        assert diagnostics["node_prefix"] == "ns=2;s="

    def test_browse_nodes_defaults_to_extruder_status(self):
        adapter = OpcUaPlcAdapter.__new__(OpcUaPlcAdapter)
        adapter.node_prefix = "ns=2;s="
        adapter._last_error = ""
        called = {}

        def fake_run(value):
            return value

        def fake_browse(node_id):
            called["node_id"] = node_id
            return [{"node_id": node_id}]

        adapter._run = fake_run
        adapter._browse = fake_browse

        items = adapter.browse_nodes()

        assert items == [{"node_id": "ns=2;s=gExtruderStatus"}]
        assert called["node_id"] == "ns=2;s=gExtruderStatus"

    def test_command_failure_returns_false_and_records_error(self):
        adapter = OpcUaPlcAdapter.__new__(OpcUaPlcAdapter)
        adapter.node_prefix = "ns=2;s="
        adapter._last_poll_succeeded = True
        adapter._connected = True

        def fake_run(_value):
            raise RuntimeError("PLC offline")

        adapter._run = fake_run

        ok = adapter.start()

        assert ok is False
        assert adapter._connected is False
        assert adapter._last_poll_succeeded is False
        assert adapter._last_error == "PLC offline"

    def test_command_pulse_spans_two_hundred_milliseconds(self, monkeypatch):
        adapter = OpcUaPlcAdapter.__new__(OpcUaPlcAdapter)
        adapter.endpoint = "opc.tcp://127.0.0.1:4840"
        adapter.timeout_s = 5.0
        writes = []
        delays = []

        class FakeNode:
            async def write_value(self, value):
                writes.append(value)

        class FakeClient:
            async def connect(self):
                pass

            async def disconnect(self):
                pass

            def get_node(self, _node_id):
                return FakeNode()

        async def fake_sleep(delay):
            delays.append(delay)

        monkeypatch.setattr("extruder_app.plc_adapters.Client", lambda **_kwargs: FakeClient())
        monkeypatch.setattr("extruder_app.plc_adapters.asyncio.sleep", fake_sleep)

        asyncio.run(adapter._pulse_bool("ns=2;s=gExtruderCmd.EmergencyStop"))

        assert writes == [True, False]
        assert delays == [0.2]

    def test_acknowledge_alarms_uses_ack_command_not_controller_reset(self, monkeypatch):
        adapter = OpcUaPlcAdapter.__new__(OpcUaPlcAdapter)
        adapter.endpoint = "opc.tcp://127.0.0.1:4840"
        adapter.timeout_s = 5.0
        adapter.node_prefix = "ns=2;s="

        class FakeAlarm:
            acknowledged = False

        adapter._cached_alarms = [FakeAlarm()]
        requested_nodes = []

        class FakeNode:
            async def write_value(self, _value):
                pass

        class FakeClient:
            async def connect(self):
                pass

            async def disconnect(self):
                pass

            def get_node(self, node_id):
                requested_nodes.append(node_id)
                return FakeNode()

        async def fake_sleep(_delay):
            pass

        monkeypatch.setattr("extruder_app.plc_adapters.Client", lambda **_kwargs: FakeClient())
        monkeypatch.setattr("extruder_app.plc_adapters.asyncio.sleep", fake_sleep)

        assert adapter.acknowledge_alarms() == 1
        assert requested_nodes == ["ns=2;s=gExtruderCmd.AcknowledgeAlarms"]
