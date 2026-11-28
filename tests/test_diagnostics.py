from m32_monitor.diagnostics import OscDiagnostics


def test_diagnostics_tracks_cycle_coverage_and_recent_valid_response():
    diag = OscDiagnostics("192.0.2.10")
    diag.begin_cycle(["/info", "/ch/01/mix/fader"])
    diag.received("/info")
    snapshot = diag.snapshot(online=True)
    assert snapshot["cycle_complete"] is False
    assert snapshot["missing"] == []
    diag.last_cycle_at = diag.cycle_started_at + 1
    snapshot = diag.snapshot(online=True)
    assert snapshot["cycle_complete"] is True
    assert snapshot["received_count"] == 1
    assert snapshot["missing"] == ["/ch/01/mix/fader"]


def test_diagnostics_retains_bounded_recent_events_and_counters():
    diag = OscDiagnostics("192.0.2.10")
    for number in range(105):
        diag.event("invalid_responses", "bad value", "/ch/01/mix/fader", number)
    snapshot = diag.snapshot()
    assert snapshot["counters"]["invalid_responses"] == 105
    assert len(snapshot["events"]) == 50
    assert snapshot["last_error"]["detail"] == 104


def test_diagnostics_returns_all_missing_addresses_for_client_side_filtering():
    diag = OscDiagnostics("192.0.2.10")
    addresses = ["/ch/%02d/eq/1/f" % channel for channel in range(1, 33)]
    addresses += ["/ch/01/eq/%d/%s" % (band, field)
                  for band in range(1, 5) for field in ("type", "f", "g", "q")]
    addresses += ["/auxin/%02d/eq/1/f" % channel for channel in range(1, 9)]
    diag.begin_cycle(addresses)
    diag.last_cycle_at = diag.cycle_started_at + 1

    snapshot = diag.snapshot()

    # /ch/01/eq/1/f appears in both the per-channel sample and the full
    # band-field list; diagnostics correctly de-duplicates expected OSC paths.
    unique_addresses = set(addresses)
    assert snapshot["missing_count"] == len(unique_addresses)
    assert len(snapshot["missing"]) == len(unique_addresses)
    assert "/ch/01/eq/1/type" in snapshot["missing"]



def test_diagnostics_keeps_recent_responses_current_for_two_minutes(monkeypatch):
    import m32_monitor.diagnostics as diagnostics_module

    now = 1_000.0
    monkeypatch.setattr(diagnostics_module.time, "time", lambda: now)
    diag = OscDiagnostics("192.0.2.10")
    diag.last_received["/ch/01/eq/1/f"] = now - 119
    assert diag.snapshot()["stale"] == []

    diag.last_received["/ch/01/eq/1/f"] = now - 121
    stale = diag.snapshot()["stale"]
    assert len(stale) == 1
    assert stale[0]["address"] == "/ch/01/eq/1/f"
