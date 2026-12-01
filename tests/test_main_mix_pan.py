"""Regression tests for M32-Edit main mix pan normalisation."""

from m32_monitor.simulator import (
    _decode_strip_fader_parameter,
    _encode_strip_fader_parameter,
)


def test_main_mix_pan_decodes_m32_edit_normalised_values():
    address = "/ch/10/mix/pan"
    assert _decode_strip_fader_parameter(address, 0.0) == -100.0
    assert _decode_strip_fader_parameter(address, 0.5) == 0.0
    assert _decode_strip_fader_parameter(address, 0.75) == 50.0
    assert _decode_strip_fader_parameter(address, 1.0) == 100.0


def test_main_mix_pan_encodes_console_values_for_m32_edit():
    address = "/ch/10/mix/pan"
    assert _encode_strip_fader_parameter(address, -100.0) == 0.0
    assert _encode_strip_fader_parameter(address, 0.0) == 0.5
    assert _encode_strip_fader_parameter(address, 50.0) == 0.75
    assert _encode_strip_fader_parameter(address, 100.0) == 1.0


def test_mix_bus_send_pan_conversion_remains_supported():
    address = "/ch/10/mix/01/pan"
    assert _decode_strip_fader_parameter(address, 0.75) == 50.0
    assert _encode_strip_fader_parameter(address, 50.0) == 0.75
