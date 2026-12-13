import pytest

from pythonosc.osc_bundle_builder import IMMEDIATELY, OscBundleBuilder
from pythonosc.osc_message import OscMessage
from pythonosc.osc_message_builder import OscMessageBuilder

from m32_monitor.hardware import HardwareMonitor
from m32_monitor.state import ConsoleState


def message(address, *args):
    builder = OscMessageBuilder(address=address)
    for arg in args:
        builder.add_arg(arg)
    return builder.build()


def test_hardware_monitor_applies_individual_osc_updates():
    state = ConsoleState()
    monitor = HardwareMonitor(state, "192.0.2.10", 10023, "127.0.0.1", 10024)

    builder = OscMessageBuilder(address="/ch/01/config/name")
    builder.add_arg("W1 - Male")
    monitor._process_datagram(builder.build().dgram)

    assert state.channels[1].name == "W1 - Male"
    assert state.last_seen is not None


def test_hardware_monitor_applies_messages_inside_osc_bundle():
    state = ConsoleState()
    monitor = HardwareMonitor(state, "192.0.2.10", 10023, "127.0.0.1", 10024)
    bundle = OscBundleBuilder(IMMEDIATELY)
    for address, value in (
        ("/ch/01/config/name", "W1 - Male"),
        ("/ch/01/config/color", 2),
        ("/ch/01/config/source", 7),
        ("/ch/01/mix/fader", 0.2913),
        ("/ch/01/mix/on", 0),
    ):
        bundle.add_content(message(address, value))

    monitor._process_datagram(bundle.build().dgram)

    channel = state.channels[1]
    assert channel.name == "W1 - Male"
    assert channel.colour == 2
    assert channel.source == 7
    assert channel.connected is True
    assert channel.fader == pytest.approx(0.2913)
    assert channel.muted is True
    assert state.visible_channels()[0]["number"] == 1


def test_hardware_monitor_does_not_mark_unknown_messages_as_console_activity():
    state = ConsoleState()
    state.mode = "hardware"
    state.last_seen = None
    monitor = HardwareMonitor(state, "192.0.2.10", 10023, "127.0.0.1", 10024)
    builder = OscMessageBuilder(address="/unrecognised/path")
    builder.add_arg(1)

    monitor._process_datagram(builder.build().dgram)

    assert state.last_seen is None


def test_hardware_monitor_ignores_malformed_osc_datagram():
    state = ConsoleState()
    monitor = HardwareMonitor(state, "192.0.2.10", 10023, "127.0.0.1", 10024)

    monitor._process_datagram(b"not an OSC packet")

    assert state.channels[1].name == "CH 01"


def test_hardware_monitor_send_builds_enquiry_without_arguments():
    class FakeSocket:
        def __init__(self):
            self.sent = []

        def sendto(self, data, destination):
            self.sent.append((data, destination))

    monitor = HardwareMonitor(ConsoleState(), "192.0.2.10", 10023, "127.0.0.1", 10024)
    monitor.sock = FakeSocket()
    monitor._send("/xremote")

    data, destination = monitor.sock.sent[0]
    sent = OscMessage(data)
    assert destination == ("192.0.2.10", 10023)
    assert sent.address == "/xremote"
    assert sent.params == []

def test_hardware_monitor_records_unexpected_address():
    state = ConsoleState()
    monitor = HardwareMonitor(state, "192.0.2.10", 10023, "127.0.0.1", 10024)
    monitor._process_datagram(message("/vendor/private/parameter", 12).dgram)
    assert monitor.diagnostics.counters["unexpected_addresses"] == 1


def test_hardware_monitor_records_wrong_argument_type_for_expected_address():
    state = ConsoleState()
    monitor = HardwareMonitor(state, "192.0.2.10", 10023, "127.0.0.1", 10024)
    monitor.diagnostics.begin_cycle(["/ch/01/mix/fader"])
    monitor._process_datagram(message("/ch/01/mix/fader", "not-a-number").dgram)
    assert monitor.diagnostics.counters["invalid_responses"] == 1
    assert "/ch/01/mix/fader" not in state.received


def test_hardware_monitor_decodes_m32_meter_blob_after_osc_header_is_removed():
    import struct

    state = ConsoleState()
    monitor = HardwareMonitor(state, "192.0.2.10", 10023, "127.0.0.1", 10024)
    values = (0.25, 0.5, 1.0, 2.0)
    # OSC's own blob length prefix is added by OscMessageBuilder. The M32
    # payload begins with a little-endian count, then little-endian float32s.
    blob = struct.pack("<I4f", len(values), *values)

    monitor._process_datagram(message("/meters/6", blob).dgram)

    assert state.meters["6"]["values"] == pytest.approx(values)
    assert monitor.diagnostics.counters["invalid_responses"] == 0
    assert monitor.diagnostics.counters["valid_responses"] == 1


def test_hardware_monitor_rejects_meter_blob_with_inconsistent_count():
    import struct

    state = ConsoleState()
    monitor = HardwareMonitor(state, "192.0.2.10", 10023, "127.0.0.1", 10024)
    blob = struct.pack("<I2f", 4, 0.25, 0.5)

    monitor._process_datagram(message("/meters/6", blob).dgram)

    assert "6" not in state.meters
    assert monitor.diagnostics.counters["invalid_responses"] == 1


def test_hardware_monitor_records_malformed_packet():
    state = ConsoleState()
    monitor = HardwareMonitor(state, "192.0.2.10", 10023, "127.0.0.1", 10024)
    monitor._process_datagram(b"not an OSC packet")
    assert monitor.diagnostics.counters["malformed_packets"] == 1


def test_hardware_monitor_rejects_unexpected_peer():
    state = ConsoleState()
    state.mode = "hardware"
    state.last_seen = None
    monitor = HardwareMonitor(state, "192.0.2.10", 10023, "127.0.0.1", 10024)
    monitor._process_datagram(message("/info").dgram, ("198.51.100.7", 10023))
    assert monitor.diagnostics.counters["unexpected_peers"] == 1
    assert state.last_seen is None


def test_hardware_monitor_decodes_normalized_eq_frequency_response():
    state = ConsoleState()
    monitor = HardwareMonitor(state, "192.0.2.10", 10023, "127.0.0.1", 10024)
    address = "/main/st/eq/6/f"
    monitor.diagnostics.begin_cycle([address])

    monitor._process_datagram(message(address, 0.9).dgram)

    assert state.strip_nodes[address] == pytest.approx(20.0 * (20000.0 / 20.0) ** 0.9)
    assert address in state.received
    assert monitor.diagnostics.counters["invalid_responses"] == 0
    assert monitor.diagnostics.response_history[address][0]["value"] == pytest.approx(
        state.strip_nodes[address])


def test_hardware_monitor_decodes_normalized_eq_gain_and_q_responses():
    state = ConsoleState()
    monitor = HardwareMonitor(state, "192.0.2.10", 10023, "127.0.0.1", 10024)

    monitor._process_datagram(message("/ch/01/eq/1/g", 0.5).dgram)
    monitor._process_datagram(message("/ch/01/eq/1/q", 0.5).dgram)

    assert state.strip_nodes["/ch/01/eq/1/g"] == pytest.approx(0.0)
    assert state.strip_nodes["/ch/01/eq/1/q"] == pytest.approx(
        10.0 * (0.3 / 10.0) ** (36 / 71))
    assert monitor.diagnostics.counters["invalid_responses"] == 0


def test_hardware_query_cycle_includes_every_eq_band_parameter():
    monitor = HardwareMonitor(ConsoleState(), "192.0.2.10", 10023, "127.0.0.1", 10024)

    addresses = monitor._complete_parameter_enquiries([
        "/ch/01/mix/fader",
        "/ch/01/eq/2/f",
    ])

    for field in ("type", "f", "g", "q"):
        assert "/ch/01/eq/2/" + field in addresses
    assert "/ch/32/eq/2/g" in addresses
    assert "/auxin/01/eq/2/q" in addresses
    assert "/fxrtn/01/eq/2/type" in addresses
    assert "/bus/01/eq/2/f" in addresses
    assert "/mtx/01/eq/2/g" in addresses
    assert "/main/st/eq/2/q" in addresses
    assert "/headamp/000/phantom" in addresses
    assert "/headamp/127/phantom" in addresses
    assert "/-ha/00/index" in addresses
    assert "/-ha/31/index" in addresses
    assert "/-ha/39/index" in addresses
    assert len(addresses) == len(set(addresses))



def test_hardware_monitor_can_queue_full_refresh():
    monitor = HardwareMonitor(ConsoleState(), "192.0.2.10", 10023, "127.0.0.1", 10024)
    assert not monitor.refresh_requested.is_set()
    monitor.request_full_refresh()
    assert monitor.refresh_requested.is_set()


def test_hardware_monitor_decodes_normalized_main_mix_pan_response():
    state = ConsoleState()
    state.mode = "hardware"
    monitor = HardwareMonitor(state, "192.0.2.10", 10023, "127.0.0.1", 10024)
    address = "/ch/10/mix/pan"

    monitor._process_datagram(message(address, 0.75).dgram)

    assert state.strip_nodes[address] == 50.0
    assert state.get(address) == 50.0
    assert address in state.received
    assert monitor.diagnostics.counters["invalid_responses"] == 0


def test_hardware_monitor_decodes_normalized_bus_send_pan_response():
    state = ConsoleState()
    state.mode = "hardware"
    monitor = HardwareMonitor(state, "192.0.2.10", 10023, "127.0.0.1", 10024)
    address = "/ch/10/mix/01/pan"

    monitor._process_datagram(message(address, 0.25).dgram)

    assert state.strip_nodes[address] == -50.0
    assert address in state.received
    assert monitor.diagnostics.counters["invalid_responses"] == 0


def test_hardware_monitor_preserves_engineering_scale_pan_values():
    state = ConsoleState()
    state.mode = "hardware"
    monitor = HardwareMonitor(state, "192.0.2.10", 10023, "127.0.0.1", 10024)
    address = "/ch/10/mix/pan"

    monitor._process_datagram(message(address, -60.0).dgram)

    assert state.strip_nodes[address] == -60.0
    assert monitor.diagnostics.counters["invalid_responses"] == 0


def test_hardware_monitor_decodes_normalized_processing_values_from_real_desk_log():
    state = ConsoleState()
    state.mode = "hardware"
    monitor = HardwareMonitor(state, "192.0.2.10", 10023, "127.0.0.1", 10024)
    samples = {
        "/ch/23/dyn/mix": 1.0,
        "/ch/23/dyn/attack": 0.30000001192092896,
        "/ch/23/dyn/release": 0.20999999344348907,
        "/ch/23/dyn/knee": 0.20000000298023224,
        "/ch/23/dyn/thr": 0.32499998807907104,
        "/ch/23/gate/range": 0.6491228342056274,
        "/ch/23/gate/filter/f": 0.5649999976158142,
        "/ch/23/preamp/hpf": 0.41999998688697815,
        "/ch/23/delay/time": 0.0,
    }

    for address, value in samples.items():
        monitor._process_datagram(message(address, value).dgram)

    assert state.strip_nodes["/ch/23/dyn/mix"] == pytest.approx(100.0)
    assert state.strip_nodes["/ch/23/dyn/attack"] == pytest.approx(36.0)
    assert state.strip_nodes["/ch/23/dyn/release"] == pytest.approx(5.0 + 0.21 * 3995.0)
    assert state.strip_nodes["/ch/23/dyn/knee"] == pytest.approx(1.0)
    assert state.strip_nodes["/ch/23/dyn/thr"] == pytest.approx(-40.5)
    assert state.strip_nodes["/ch/23/gate/range"] == pytest.approx(40.0)
    assert state.strip_nodes["/ch/23/gate/filter/f"] == pytest.approx(
        20.0 * (20000.0 / 20.0) ** 0.565)
    assert state.strip_nodes["/ch/23/preamp/hpf"] == pytest.approx(
        20.0 * (400.0 / 20.0) ** 0.42)
    assert state.strip_nodes["/ch/23/delay/time"] == pytest.approx(0.3)
    assert monitor.diagnostics.counters["invalid_responses"] == 0


@pytest.mark.parametrize(
    ("address", "normalized", "expected"),
    (
        ("/ch/23/dyn/thr", 0.32499998807907104, -40.5),
        ("/ch/23/dyn/attack", 0.30000001192092896, 36.0),
        ("/ch/24/gate/thr", 0.612500011920929, -31.0),
        ("/mtx/01/dyn/thr", 0.550000011920929, -27.0),
        ("/main/st/dyn/thr", 0.4166666567325592, -35.0),
    ),
)
def test_hardware_monitor_snaps_normalized_stepped_controls(address, normalized, expected):
    state = ConsoleState()
    state.mode = "hardware"
    monitor = HardwareMonitor(state, "192.0.2.10", 10023, "127.0.0.1", 10024)
    monitor.diagnostics.begin_cycle([address])

    monitor._process_datagram(message(address, normalized).dgram)

    assert state.strip_nodes[address] == pytest.approx(expected)
    assert address in state.received
    assert monitor.diagnostics.counters["invalid_responses"] == 0


@pytest.mark.parametrize(
    ("address", "value"),
    (("/ch/22/insert/sel", 0), ("/ch/22/insert/pos", 1), ("/ch/22/insert/on", 0)),
)
def test_hardware_monitor_applies_scalar_insert_responses(address, value):
    state = ConsoleState()
    monitor = HardwareMonitor(state, "192.0.2.10", 10023, "127.0.0.1", 10024)
    monitor.diagnostics.begin_cycle([address])

    monitor._process_datagram(message(address, value).dgram)

    assert state.strip_nodes[address] == value
    assert address in state.received
    assert monitor.diagnostics.counters["invalid_responses"] == 0


@pytest.mark.parametrize(
    ("address", "value", "expected"),
    (
        ("/config/talk/A/level", 0.75, -15.0),
        ("/config/solo/level", 1.0, 10.0),
        ("/config/solo/dimatt", 0.5, -20.0),
        ("/config/solo/delaytime", 0.0, 0.3),
    ),
)
def test_hardware_monitor_decodes_normalized_global_monitor_controls(address, value, expected):
    state = ConsoleState()
    state.mode = "hardware"
    monitor = HardwareMonitor(state, "192.0.2.10", 10023, "127.0.0.1", 10024)
    monitor.diagnostics.begin_cycle([address])

    monitor._process_datagram(message(address, value).dgram)

    assert state.get(address) == pytest.approx(expected)
    assert address in state.received
    assert monitor.diagnostics.counters["invalid_responses"] == 0


def test_hardware_monitor_accepts_dp48_group_name_string_response():
    state = ConsoleState()
    state.mode = "hardware"
    monitor = HardwareMonitor(state, "192.0.2.10", 10023, "127.0.0.1", 10024)
    address = "/config/dp48/grpname/01"
    monitor.diagnostics.begin_cycle([address])

    monitor._process_datagram(message(address, "Drums").dgram)

    assert state.dp48_config["grpname"][1] == "Drums"
    assert address in state.received
    assert monitor.diagnostics.counters["invalid_responses"] == 0


@pytest.mark.parametrize(
    ("address", "value"),
    (
        ("/fx/1/type", 18),
        ("/fx/3/source/l", 15),
        ("/fx/4/par/01", 0.07302433997392654),
    ),
)
def test_hardware_monitor_accepts_scalar_fx_rack_responses(address, value):
    state = ConsoleState()
    state.mode = "hardware"
    monitor = HardwareMonitor(state, "192.0.2.10", 10023, "127.0.0.1", 10024)
    monitor.diagnostics.begin_cycle([address])

    monitor._process_datagram(message(address, value).dgram)

    assert address in state.received
    assert monitor.diagnostics.counters["invalid_responses"] == 0
    assert monitor.diagnostics.counters["unexpected_addresses"] == 0


def test_hardware_monitor_accepts_p16_iq_eq_response():
    state = ConsoleState()
    state.mode = "hardware"
    monitor = HardwareMonitor(state, "192.0.2.10", 10023, "127.0.0.1", 10024)
    address = "/outputs/p16/04/iQ/eq"
    monitor.diagnostics.begin_cycle([address])

    monitor._process_datagram(message(address, 0).dgram)

    assert state.output_p16[4]["iq_eq"] == 0
    assert state.routing.values[address] == 0
    assert address in state.received
    assert monitor.diagnostics.counters["invalid_responses"] == 0


@pytest.mark.parametrize(
    ("address", "normalized", "expected"),
    (
        ("/outputs/main/01/delay/time", 0.0, 0.3),
        ("/outputs/main/07/delay/time", 0.3075845539569855, 154.0),
        ("/outputs/main/05/delay/time", 0.30838504433631897, 154.4),
        ("/outputs/main/16/delay/time", 1.0, 500.0),
    ),
)
def test_hardware_monitor_decodes_normalized_main_output_delay(address, normalized, expected):
    state = ConsoleState()
    state.mode = "hardware"
    monitor = HardwareMonitor(state, "192.0.2.10", 10023, "127.0.0.1", 10024)
    monitor.diagnostics.begin_cycle([address])

    monitor._process_datagram(message(address, normalized).dgram)

    number = int(address.split("/")[3])
    assert state.output_main[number]["delay_time"] == pytest.approx(expected)
    assert state.routing.values[address] == pytest.approx(expected)
    assert address in state.received
    assert monitor.diagnostics.counters["invalid_responses"] == 0


def test_hardware_monitor_records_actual_input_headamp_mapping():
    state = ConsoleState()
    state.mode = "hardware"
    monitor = HardwareMonitor(state, "192.0.2.10", 10023, "127.0.0.1", 10024)

    monitor._process_datagram(message("/-ha/00/index", 35).dgram)
    monitor._process_datagram(message("/headamp/035/phantom", 1).dgram)
    monitor._process_datagram(message("/headamp/003/gain", 0.2916666567325592).dgram)

    assert state.input_headamps[0] == 35
    assert "/-ha/00/index" in state.received
    assert state.headamps[35]["phantom"] == 1
    assert "/headamp/035/phantom" in state.received
    assert state.headamps[3]["gain"] == pytest.approx(9.0)
    assert "/headamp/003/gain" in state.received
    assert monitor.diagnostics.counters["invalid_responses"] == 0
    assert monitor.diagnostics.counters["unexpected_addresses"] == 0


def test_hardware_monitor_accepts_console_surface_status_without_unexpected_diagnostics():
    state = ConsoleState()
    monitor = HardwareMonitor(state, "192.0.2.10", 10023, "127.0.0.1", 10024)

    for address, value in (
        ("/-stat/chfaderbank", 0),
        ("/-stat/chfaderbank", 1),
        ("/-stat/chfaderbank", 2),
        ("/-stat/chfaderbank", 3),
        ("/-stat/grpfaderbank", 0),
        ("/-stat/grpfaderbank", 1),
        ("/-stat/grpfaderbank", 2),
        ("/-stat/grpfaderbank", 3),
        ("/-stat/solo", 0),
        ("/-stat/solo", 1),
        ("/-stat/dcaspill", 0),
        ("/-stat/dcaspill", 8),
    ):
        monitor._process_datagram(message(address, value).dgram)

    assert state.console_status["/-stat/chfaderbank"] == 3
    assert state.console_status["/-stat/grpfaderbank"] == 3
    assert state.console_status["/-stat/solo"] == 1
    assert state.console_status["/-stat/dcaspill"] == 8
    assert monitor.diagnostics.counters["unexpected_addresses"] == 0
    assert monitor.diagnostics.counters["valid_responses"] == 12


def test_hardware_monitor_accepts_screen_navigation_and_usb_directory_responses():
    state = ConsoleState()
    monitor = HardwareMonitor(state, "192.0.2.10", 10023, "127.0.0.1", 10024)
    responses = (
        ("/-stat/screen/LIB/page", 3),
        ("/-stat/screen/FX/page", 0),
        ("/-stat/screen/MON/page", 1),
        ("/-stat/screen/ASSIGN/page", 0),
        ("/-stat/userbank", 2),
        ("/-stat/screen/utils", 1),
        ("/-stat/screen/mutegrp", 0),
        ("/-usb/path", "Root"),
        ("/-usb/title", ""),
        ("/-usb/dir/dirpos", 256),
        ("/-usb/dir/maxpos", 0),
        ("/-usb/dir/223/name", ""),
        ("/-usb/dir/223/type", ""),
    )
    for address, value in responses:
        monitor._process_datagram(message(address, value).dgram)

    assert state.console_status["/-stat/screen/LIB/page"] == 3
    assert state.console_status["/-stat/screen/FX/page"] == 0
    assert state.console_status["/-stat/screen/MON/page"] == 1
    assert state.console_status["/-stat/screen/ASSIGN/page"] == 0
    assert state.console_status["/-stat/userbank"] == 2
    assert state.misc_nodes["/-usb/dir/223/name"] == ""
    assert state.misc_nodes["/-usb/dir/223/type"] == ""
    assert monitor.diagnostics.counters["invalid_responses"] == 0
    assert monitor.diagnostics.counters["unexpected_addresses"] == 0
    assert monitor.diagnostics.counters["valid_responses"] == len(responses)

    
@pytest.mark.parametrize(
    ("address", "value", "valid"),
    (
        ("/-stat/aes50/A", "c  b000000", True),
        ("/-stat/aes50/B", "cb b000000", True),
        ("/-stat/aes50/B", "c  b000005", False),
        ("/-stat/aes50/B", "c  b00000", False),
        ("/-stat/aes50/B", 1, False),
    ),
)
def test_hardware_monitor_accepts_and_stores_aes50_chain_status(address, value, valid):
    state = ConsoleState()
    state.mode = "hardware"
    monitor = HardwareMonitor(state, "192.0.2.10", 10023, "127.0.0.1", 10024)

    monitor._process_datagram(message(address, value).dgram)

    if valid:
        assert state.get(address) == value
        assert address in state.received
        assert monitor.diagnostics.counters["valid_responses"] == 1
        assert monitor.diagnostics.counters["invalid_responses"] == 0
    else:
        assert address not in state.received
        assert monitor.diagnostics.counters["valid_responses"] == 0
        assert monitor.diagnostics.counters["invalid_responses"] == 1
