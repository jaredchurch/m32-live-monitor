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



def test_diagnostics_keeps_last_five_values_per_osc_address(monkeypatch):
    import m32_monitor.diagnostics as diagnostics_module

    now = [1_000.0]
    monkeypatch.setattr(diagnostics_module.time, "time", lambda: now[0])
    diag = OscDiagnostics("192.0.2.10")
    for value in range(7):
        diag.received("/ch/01/eq/1/f", value)
        now[0] += 1
    diag.received("/ch/01/eq/1/g", -2.5)

    snapshot = diag.snapshot()
    history = {row["address"]: row["responses"] for row in snapshot["recent_responses"]}

    assert [entry["value"] for entry in history["/ch/01/eq/1/f"]] == [6, 5, 4, 3, 2]
    assert history["/ch/01/eq/1/f"][0]["time"] == 1_006.0
    assert [entry["value"] for entry in history["/ch/01/eq/1/g"]] == [-2.5]


def test_diagnostics_reports_countdown_to_next_sync(monkeypatch):
    import m32_monitor.diagnostics as diagnostics_module

    now = [1_000.0]
    monkeypatch.setattr(diagnostics_module.time, "time", lambda: now[0])
    diag = OscDiagnostics("192.0.2.10")

    assert diag.snapshot()["next_sync_in_seconds"] is None
    diag.last_cycle_at = now[0]
    assert diag.snapshot()["next_sync_in_seconds"] == 30

    now[0] += 12.4
    snapshot = diag.snapshot()
    assert snapshot["sync_interval_seconds"] == 30
    assert snapshot["next_sync_in_seconds"] == 17.6

    now[0] += 20
    assert diag.snapshot()["next_sync_in_seconds"] == 0


def test_diagnostics_pause_stops_capture_and_resume_restarts_it():
    diag = OscDiagnostics("192.0.2.10")
    diag.recording = False
    diag.event("invalid_responses", "ignored while paused", "/ch/01/eq/1/f")
    diag.received("/ch/01/eq/1/f", 1200.0)
    snapshot = diag.snapshot()
    assert snapshot["recording"] is False
    assert snapshot["counters"] == {}
    assert snapshot["events"] == []
    assert snapshot["recent_responses"] == []

    diag.recording = True
    diag.event("invalid_responses", "captured", "/ch/01/eq/1/f")
    diag.received("/ch/01/eq/1/f", 1200.0)
    snapshot = diag.snapshot()
    assert snapshot["recording"] is True
    assert snapshot["counters"]["invalid_responses"] == 1
    assert snapshot["recent_responses"][0]["responses"][0]["value"] == 1200.0


def test_diagnostics_clear_resets_capture_but_preserves_recording_and_expected():
    diag = OscDiagnostics("192.0.2.10")
    diag.begin_cycle(["/info", "/ch/01/eq/1/f"])
    diag.received("/info", "OK")
    diag.event("invalid_responses", "bad response", "/ch/01/eq/1/f")
    diag.last_cycle_at = diag.cycle_started_at + 1

    diag.clear()
    snapshot = diag.snapshot()

    assert snapshot["recording"] is True
    assert snapshot["counters"] == {}
    assert snapshot["events"] == []
    assert snapshot["recent_responses"] == []
    assert snapshot["last_cycle_at"] is None
    assert snapshot["expected_count"] == 2
    assert snapshot["received_count"] == 0
