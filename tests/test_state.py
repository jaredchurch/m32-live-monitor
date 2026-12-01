
def test_main_mix_updates_are_reflected_in_strip_node_snapshot():
    state = ConsoleState()
    values = {
        "/ch/10/mix/on": 0,
        "/ch/10/mix/fader": 0.42,
        "/ch/10/mix/st": 0,
        "/ch/10/mix/pan": -60.0,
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

