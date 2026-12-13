from m32_monitor.state import ConsoleState

def test_channels_without_source_or_scribble_colour_are_hidden():
    state=ConsoleState()
    assert len(state.visible_channels())==32
    state.update("/ch/01/config/source",0)
    state.update("/ch/02/config/color",0)
    visible=[c["number"] for c in state.visible_channels()]
    assert 1 not in visible and 2 not in visible
    assert len(visible)==30

def test_channel_parameter_updates():
    state=ConsoleState()
    assert state.update("/ch/01/config/name","W1 - Male")
    assert state.update("/ch/01/mix/fader",0.2913)
    assert state.update("/ch/01/mix/on",0)
    channel=state.channels[1]
    assert channel.name=="W1 - Male"
    assert channel.fader==0.2913
    assert channel.muted is True

def test_source_label_decoding():
    assert ConsoleState.source_label(24)=="IN01"
    assert ConsoleState.source_label(33)=="IN10"
    assert ConsoleState.source_label(56)=="AUX1"
    assert ConsoleState.source_label(64)=="FX1L"
    assert ConsoleState.source_label(72)=="BUS01"

def test_hardware_connection_times_out():
    state=ConsoleState()
    state.mode="hardware"
    state.last_seen=None
    assert state.online is False
    state.mark_seen()
    assert state.online is True
    state.last_seen=0
    assert state.online is False


def test_stereo_linked_channels_render_as_one_monitor_strip():
    state = ConsoleState()
    assert state.update("/config/chlink/1-2", 1)
    visible = state.visible_channels()
    pair = next(channel for channel in visible if channel["number"] == 1)
    assert pair["stereoLinked"] is True
    assert pair["linkedNumber"] == 2
    assert pair["linkedName"] == state.channels[2].name
    assert 2 not in [channel["number"] for channel in visible]
    assert len(visible) == 31


def test_stereo_link_values_must_be_binary():
    state = ConsoleState()
    assert state.update("/config/chlink/1-2", 1) is True
    assert state.update("/config/chlink/3-4", 2) is False
    assert state.update("/config/chlink/5-6", "ON") is False


def test_channel_layout_includes_off_slots_and_stereo_pair_metadata():
    state = ConsoleState()
    state.update("/ch/01/config/source", 0)
    state.update("/config/chlink/3-4", 1)
    strips = state.visible_channels(include_off=True)
    channel_strips = [item for item in strips if item["stripType"] == "channel"]
    assert len(channel_strips) == 31
    assert channel_strips[0]["active"] is False
    pair = next(item for item in channel_strips if item["number"] == 3)
    assert pair["stereoLinked"] is True
    assert pair["linkedNumber"] == 4
    assert pair["linkedDcaMask"] == state.channels[4].dca_mask

def test_main_mix_updates_are_reflected_in_strip_node_snapshot():
    state = ConsoleState()
    values = {
        "/ch/10/mix/on": 0,
        "/ch/10/mix/fader": 0.42,
        "/ch/10/mix/st": 0,
        "/ch/10/mix/mono": 1,
        "/ch/10/mix/mlevel": 0.31,
    }
    for address, value in values.items():
        assert state.update(address, value) is True
        assert state.strip_nodes[address] == value
        assert address in state.received

    channel = state.channels[10]
    assert channel.muted is True
    assert channel.fader == 0.42
    assert channel.main_st is False
    assert channel.main_mono is True
    assert channel.main_mono_level == 0.31


def test_input_headamp_mapping_accepts_console_physical_preamp_indices():
    state = ConsoleState()
    assert state.update("/-ha/00/index", 35) is True
    assert state.input_headamps[0] == 35
    assert "/-ha/00/index" in state.received
    assert state.update("/-ha/01/index", -1) is True
    assert state.input_headamps[1] == -1
    assert state.update("/-ha/40/index", 35) is False
    assert state.update("/-ha/02/index", 128) is False
    assert state.update("/-ha/03/index", 1.5) is False


def test_console_surface_status_updates_are_recognised_and_range_checked():
    state = ConsoleState()

    assert state.update("/-stat/chfaderbank", 2) is True
    assert state.update("/-stat/chfaderbank", 3) is True
    assert state.console_status["/-stat/chfaderbank"] == 3
    assert state.update("/-stat/grpfaderbank", 3) is True
    assert state.console_status["/-stat/grpfaderbank"] == 3
    assert state.update("/-stat/solo", 1) is True
    assert state.console_status["/-stat/solo"] == 1
    assert state.update("/-stat/dcaspill", 8) is True
    assert state.console_status["/-stat/dcaspill"] == 8

    assert state.update("/-stat/chfaderbank", 4) is False
    assert state.update("/-stat/grpfaderbank", 4) is False
    assert state.update("/-stat/solo", 2) is False
    assert state.update("/-stat/dcaspill", 9) is False
    assert state.update("/-stat/solo", 0.5) is False


def test_console_screen_navigation_status_updates_are_range_checked():
    state = ConsoleState()
    for address, value in (
        ("/-stat/screen/LIB/page", 3),
        ("/-stat/screen/FX/page", 8),
        ("/-stat/screen/MON/page", 3),
        ("/-stat/screen/ASSIGN/page", 0),
        ("/-stat/userbank", 2),
        ("/-stat/screen/utils", 1),
        ("/-stat/screen/mutegrp", 0),
    ):
        assert state.update(address, value) is True
        assert state.console_status[address] == value
        assert address in state.received

    assert state.update("/-stat/screen/LIB/page", 4) is False
    assert state.update("/-stat/screen/FX/page", 9) is False
    assert state.update("/-stat/screen/MON/page", 4) is False
    assert state.update("/-stat/screen/ASSIGN/page", 4) is False
    assert state.update("/-stat/userbank", 3) is False
    assert state.update("/-stat/screen/utils", 2) is False
    assert state.update("/-stat/screen/mutegrp", -1) is False


def test_usb_directory_metadata_accepts_empty_string_entries():
    state = ConsoleState()
    values = {
        "/-usb/path": "Root",
        "/-usb/title": "",
        "/-usb/dir/dirpos": 256,
        "/-usb/dir/maxpos": 0,
        "/-usb/dir/223/name": "",
        "/-usb/dir/223/type": "",
    }
    for address, value in values.items():
        assert state.update(address, value) is True
        assert state.misc_nodes[address] == value
        assert address in state.received

    
def test_aes50_chain_status_strings_are_stored_and_readable():
    state = ConsoleState()
    for address, value in (
        ("/-stat/aes50/A", "c  b000000"),
        ("/-stat/aes50/B", "cb b000000"),
    ):
        assert state.update(address, value) is True
        assert state.get(address) == value
        assert address in state.received
