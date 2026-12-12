from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

import m32_monitor.main as main
from m32_monitor.main import app


@pytest.fixture
def client(monkeypatch):
    # Keep tests independent of a locally running M32 simulator or persisted
    # hardware-mode configuration. Port 0 asks the OS for a free UDP port.
    test_settings = replace(
        main.settings,
        mode="simulator",
        simulator_host="127.0.0.1",
        simulator_port=0,
    )
    monkeypatch.setattr(main, "settings", test_settings)
    with TestClient(app) as test_client:
        yield test_client


def test_health_endpoint(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_console_icon_sprite_served(client):
    response = client.get("/console-icons.svg")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")
    assert response.text.count("<symbol id=") == 74
    assert 'id="icon-2"' in response.text
    assert 'id="icon-74"' in response.text
    assert '<symbol id="icon-1" viewBox="0 0 64 64"></symbol>' in response.text


def test_home_page_loads(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "M32 Simulation" in response.text
    # Low Cut is channel processing and is included in the EQ response/hover table.
    assert "low-cut-card" not in response.text
    assert "Low Cut · High-pass filter" not in response.text
    assert 'Input &amp; Preamp <span class="input-preamp-source">' in response.text
    assert "input-preamp-source" in response.text
    assert "input-preamp-card" in response.text
    assert "input-preamp-content{display:grid;grid-template-columns" in response.text
    assert "addHeaderItem('INPUT'" not in response.text
    assert "eq-lowcut" not in response.text
    assert "eq-hover-table" in response.text
    assert "setting:'Low Cut'" in response.text
    assert "Type" in response.text and "Frequency" in response.text and "Q / Slope" in response.text
    assert "STEREO LINKED" in response.text
    # Tap type is shown without the redundant TAP label.
    assert "send-pair-tap" in response.text
    assert "TAP</span>" not in response.text
    assert "send-pair-columns" in response.text
    assert "send-pair-shared" in response.text
    assert "group.values.filter(item=>!['on','level','pan','type','panFollow'].includes(item.name))" in response.text
    assert "mix-vertical-meter" in response.text
    assert "detail-matrix-preview" in response.text
    assert "const sendGroups=item.groups.filter(g=>/^mix\\/\\d{2}$/.test(g.name));" in response.text
    assert "strip-header-meta" in response.text
    assert 'href="/console-icons.svg#icon-' in response.text
    assert "processing-expanded-values" in response.text
    assert ".detail-gate-preview .processing-expanded-values,.dyn-compact-card .processing-expanded-values{display:none}" in response.text
    assert ".processing-dialog-visuals .processing-expanded-values{display:grid}" in response.text
    assert "dynValueRows" not in response.text
    assert "console-icons.png" not in response.text
    assert "function stripTitleColourStyle(value)" in response.text
    assert "background='#000000';color='#b8c0ca'" in response.text
    assert "background='#9ca3af';color='#000000'" in response.text
    assert "backgrounds={9:'#d66b6b',10:'#64b77b',11:'#d9bd5a',12:'#5b9fd0',13:'#bb78b5',14:'#55b9b0',15:'#e2e8f0'}" in response.text
    assert "function gainEnvelopeVisual(kind,values)" in response.text
    assert ";\\n   const summary=" not in response.text
    # Envelope timing is plotted against a fixed 6120 ms axis, with each stage
    # ending at its configured cumulative time rather than stretching to chart width.
    assert "const yStart=82,yPeak=18;" in response.text
    assert "const envelopeScale=6120;" in response.text
    assert "attackEnd=attack,holdEnd=attack+hold,releaseEnd=holdEnd+release" in response.text
    assert "yAt(time)" in response.text
    assert "if(group.name==='gate')return gateVisual(group)" in response.text
    assert "if(group.name==='dyn')return dynamicsVisual(group)" in response.text
    assert "filterVisual(filterGroup,values.keysrc)" in response.text
    assert ".processing-section{grid-column:1/-1}" in response.text
    assert '.detail-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}' in response.text
    assert '.bus-pairs-grid{grid-column:1/-1;display:grid;grid-template-columns:repeat(8,minmax(0,1fr));gap:7px}' in response.text
    assert '@media(max-width:1400px){.bus-pairs-grid{grid-template-columns:repeat(4,minmax(0,1fr))}' in response.text
    assert '.routing-cards-row{grid-column:1/-1;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}' in response.text
    # Delay, FX Insert and Main Mix visuals now live in the strip header, not lower routing cards.
    assert "const delayPreview=delayGroup?'<div class=\"detail-delay-preview\">'+delayVisual(delayGroup)+'</div>':''" in response.text
    assert "const insertPreview=insertGroup?'<div class=\"detail-insert-preview\">'+insertVisual(insertGroup,item.groups,item.headamp,fxRack)+'</div>':''" in response.text
    assert "INSERT ON" in response.text and "INSERT OFF" in response.text
    assert "<div class=\"insert-path\">" not in response.text
    assert "Position: '+esc(position)" not in response.text
    assert "'+inputCard+delayPreview+insertPreview+'<div class=\"detail-mute-group-bottom\">'" in response.text
    assert "const regularGroups=nonSendGroups.filter(g=>!['preamp','gate','gate/filter','dyn','dyn/filter','mix','delay','insert'].includes(g.name))" in response.text
    assert "const nonEqSections=regularSections+" in response.text
    assert "bus-pairs-grid" in response.text
    assert "pairSections" in response.text
    assert "grid-template-columns:repeat(3,minmax(0,1fr))" in response.text
    assert 'class="processing-value"' in response.text
    assert "regularGroups=nonSendGroups.filter(g=>!['preamp','gate','gate/filter','dyn','dyn/filter','mix','delay','insert'].includes(g.name))" in response.text
    assert "<span>Gain envelope</span>" in response.text
    assert " over time: attack " in response.text and " milliseconds and release " in response.text
    assert "const automixPreview=automixGroup?" in response.text
    assert "Input &amp; Preamp" in response.text
    assert "input-preamp-card" in response.text
    assert "addHeaderItem('INPUT'" not in response.text
    assert "const curveBands=lowCutAvailable?[{type:0,frequency:lowCutFrequency,gain:0,q:1,slope:lowCutSlope,isLowCut:true,enabled:lowCutOn},...eqBands]:eqBands;" in response.text
    assert "setting:'Low Cut',type:'Low Cut'" in response.text
    assert "!['eq','grp','config','automix'].includes(g.name)" in response.text


def test_strip_detail_exposes_bus_pair_link_state(client):
    channel = client.get("/api/strip/ch/1")
    assert channel.status_code == 200
    assert channel.json()["busLinks"]["1-2"]["known"] is True
    assert "faderMuteLinked" in channel.json()

    bus = client.get("/api/strip/bus/1")
    assert bus.status_code == 200
    assert bus.json()["busLinks"]["1-2"]["known"] is True


def test_channels_api_exposes_mix_bus_pair_and_fader_link_preferences(client):
    response = client.get("/api/channels")
    assert response.status_code == 200
    bus = next(item for item in response.json() if item["stripType"] == "bus" and item["number"] == 1)
    assert bus["busPair"]["number"] == 1
    assert bus["busPair"]["partner"] == 2
    assert bus["busPair"]["known"] is True
    assert bus["busPair"]["faderMuteKnown"] is True


def test_dashboard_config_is_available_in_simulator_mode(client):
    response = client.get("/api/config")
    assert response.status_code == 200
    data = response.json()
    assert data["active_mode"] == "simulator"
    assert data["mode"] == "simulator"
    assert data["m32_port"] == 10023
    assert data["osc_listen_port"] == 10024


def test_dashboard_config_can_be_saved(monkeypatch, client, tmp_path):
    import m32_monitor.config as config_module
    monkeypatch.setattr(config_module, "CONFIG_PATH", tmp_path / "dashboard.json")
    monkeypatch.setattr("m32_monitor.main.socket.getaddrinfo", lambda *args, **kwargs: [])
    response = client.post("/api/config", json={
        "mode": "hardware", "m32_host": "m32.local",
        "m32_port": 10023, "osc_listen_port": 10024
    })
    assert response.status_code == 200
    assert response.json()["restart_required"] is True
    saved = config_module.read_ui_config()
    assert saved["mode"] == "hardware"
    assert saved["m32_host"] == "m32.local"


def test_dashboard_config_rejects_invalid_mode(client):
    response = client.post("/api/config", json={
        "mode": "invalid", "m32_host": "192.168.1.50",
        "m32_port": 10023, "osc_listen_port": 10024
    })
    assert response.status_code == 400


def test_hardware_target_endpoint_rejects_simulator_mode(client):
    response = client.post("/api/hardware/host?host=192.168.1.50")
    assert response.status_code == 409


def test_hardware_target_form_is_present(client):
    page = client.get("/").text
    assert 'id="m32-host-input"' in page
    assert 'id="m32-host-save"' in page
    assert 'id="config-mode"' in page
    assert 'id="m32-port-input"' in page
    assert 'id="osc-port-input"' in page


def test_status_reports_simulator(client):
    response = client.get("/api/status")
    assert response.status_code == 200
    assert response.json()["mode"] == "simulator"
    assert response.json()["online"] is True


def test_channel_endpoint_has_channel_mapping(client):
    response = client.get("/api/channels")
    assert response.status_code == 200
    assert response.json()[0]["sourceLabel"] == "IN01"
    assert response.json()[0]["number"] == 1

def test_strip_detail_returns_all_known_processing_sections(client):
    from m32_monitor.main import state
    state.strip_nodes["/ch/01/preamp/trim"] = 6.0
    state.strip_nodes["/ch/01/gate/on"] = 1
    state.strip_nodes["/ch/01/eq/2/g"] = -3.5
    state.headamps[0]["phantom"] = 1
    # The strip detail uses the console's physical input-to-headamp map,
    # not the logical IN01 source label.
    state.input_headamps[0] = 0
    state.received.add("/-ha/00/index")
    from m32_monitor.main import state as console_state
    console_state.channels[1].dca_mask = (1 << 0) | (1 << 3)
    console_state.channels[1].mute_mask = (1 << 1) | (1 << 4)
    response = client.get("/api/strip/ch/1")
    assert response.status_code == 200
    data = response.json()
    assert data["family"] == "ch" and data["number"] == 1
    groups = {group["name"]: {v["name"]: v for v in group["values"]}
              for group in data["groups"]}
    assert groups["preamp"]["trim"]["value"] == 6.0
    assert groups["gate"]["on"]["display"] == "ON"
    assert groups["eq/2"]["g"]["value"] == -3.5
    assert "mix/01" in groups
    assert data["headamp"]["source"] == "Local XLR 01"
    assert data["headamp"]["phantom"] is True
    assert data["headamp"]["phantomKnown"] is True
    assert data["groupAssignments"]["dcas"] == [1, 4]
    assert data["groupAssignments"]["muteGroups"] == [2, 5]
    assert data["groupAssignments"]["dcaKnown"] is True
    assert data["groupAssignments"]["muteKnown"] is True


def test_strip_detail_reads_channel_bus_send_state(client):
    from m32_monitor.main import state
    state.channels[10].sends[9] = {"on": False, "level": 0.5875}
    response = client.get("/api/strip/ch/10")
    assert response.status_code == 200
    groups = {group["name"]: {v["name"]: v for v in group["values"]}
              for group in response.json()["groups"]}
    assert groups["mix/09"]["level"]["value"] == 0.5875
    assert groups["mix/09"]["on"]["value"] == 0
    assert groups["mix/09"]["on"]["display"] == "OFF"


def test_monitor_tabs_are_deep_linkable(client):
    response = client.get("/")
    assert response.status_code == 200
    for panel in ("matrix", "channels-panel", "routing-panel", "diagnostics-panel", "simulator-panel", "catalogue-panel"):
        assert f'href="#{panel}"' in response.text

def test_channel_cards_are_keyboard_and_mouse_activatable(client):
    response = client.get("/")
    page = response.text
    assert 'role="button" tabindex="0"' in page
    assert 'data-strip-family="' in page
    assert "openStripCard(event.target.closest('.channel[data-strip-family]'))" in page
    assert "event.key!=='Enter'&&event.key!==' '" in page
    assert "(c.dcaNumbers||[]).map(number=>" in page
    assert 'href="#dca/' in page
    assert "DCA ASSIGNMENT" in page
    assert "MUTE GROUPS" in page
    assert "Array.from({length:count}" in page
    assert "groupRow('DCA ASSIGNMENT',8" in page
    assert "groupRow('MUTE GROUPS',6" in page
    assert "!['eq','grp','config','automix'].includes(g.name)" in page


def test_osc_catalogue_endpoint_lists_categories_and_commands(client):
    response = client.get("/api/osc-catalogue")
    assert response.status_code == 200
    data = response.json()
    names = {category["category"] for category in data["categories"]}
    assert "Configuration and stereo linking" in names
    assert "Input channels" in names
    assert "Meters and subscriptions" in names
    assert any(command["address"] == "/node" for command in data["commands"])


def test_channel_endpoint_preserves_off_strips_and_reports_dca_state(client):
    from m32_monitor.main import state
    state.channels[1].dca_mask = 1
    state.buses[1]["dca_mask"] = 2
    state.dca_mutes_enabled = True
    state.dcas[2]["on"] = False
    state.strip_nodes["/ch/01/eq/on"] = 1
    state.strip_nodes["/ch/01/eq/1/g"] = 5.0
    response = client.get("/api/channels")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 64
    assert sum(item["stripType"] == "bus" for item in data) == 16
    assert all("active" in item for item in data)
    assert all("mutedDcas" in item and "dcaMuteUnknown" in item for item in data)
    assert all("dcaLabels" in item and "eqBands" in item for item in data)
    assert all(len(item["eqBands"]) == (6 if item["stripType"] == "bus" else 4)
               for item in data)
    channel = next(item for item in data if item["stripType"] == "channel" and item["number"] == 1)
    bus = next(item for item in data if item["stripType"] == "bus" and item["number"] == 1)
    assert channel["dcaNumbers"] == [1]
    assert channel["eqOn"] is True and channel["eqBands"][0]["gain"] == 5.0
    assert bus["dcaNumbers"] == [2] and bus["mutedDcas"] == [2]


def test_simulator_logging_can_be_paused_and_resumed(client):
    from m32_monitor.main import runtime
    runtime.clear_events()
    runtime.record("in", "received", address="/before-pause")
    paused = client.post("/api/simulator/logs/pause?paused=true")
    assert paused.status_code == 200
    assert paused.json()["logging_paused"] is True
    runtime.record("in", "received", address="/during-pause")
    snapshot = client.get("/api/simulator/logs?all_events=true").json()
    assert snapshot["logging_paused"] is True
    assert snapshot["event_count"] == 1
    assert [event["address"] for event in snapshot["events"]] == ["/before-pause"]
    resumed = client.post("/api/simulator/logs/pause?paused=false")
    assert resumed.status_code == 200
    runtime.record("in", "received", address="/after-resume")
    snapshot = client.get("/api/simulator/logs?all_events=true").json()
    assert snapshot["logging_paused"] is False
    assert snapshot["event_count"] == 2
    assert [event["address"] for event in snapshot["events"]] == ["/before-pause", "/after-resume"]


def test_simulator_log_export_can_return_all_retained_events(client):
    from m32_monitor.main import runtime
    runtime.clear_events()
    for index in range(2105):
        runtime.record("in", "received", address=f"/test/{index}")
    response = client.get("/api/simulator/logs?all_events=true")
    assert response.status_code == 200
    data = response.json()
    assert data["event_count"] == 2105
    assert data["retained_events"] == 2105
    assert len(data["events"]) == 2105



def test_simulator_exceptions_only_capture_api_and_export(client):
    from m32_monitor.main import runtime
    runtime.clear_events()
    enabled = client.post("/api/simulator/logs/exceptions-only?enabled=true")
    assert enabled.status_code == 200
    assert enabled.json()["capture_exceptions_only"] is True

    # The simulator may receive routine startup traffic while the test client
    # is being initialised. Clear once capture-only mode is active so this
    # assertion tests events captured under that mode, not earlier traffic.
    runtime.clear_events()
    runtime.record("in", "received", address="/routine")
    runtime.record("in", "unhandled_set", address="/unsupported")

    response = client.get("/api/simulator/logs?all_events=true&exceptions_only=true")
    assert response.status_code == 200
    data = response.json()
    assert data["capture_exceptions_only"] is True
    assert data["retained_non_exception_events"] == 0
    assert data["retained_exceptions"] == 1
    assert [event["address"] for event in data["events"]] == ["/unsupported"]

    disabled = client.post("/api/simulator/logs/exceptions-only?enabled=false")
    assert disabled.status_code == 200
    assert disabled.json()["capture_exceptions_only"] is False
    runtime.clear_events()

def test_favicon_is_served_and_linked(client):
    page = client.get("/")
    assert '<link rel="icon" type="image/svg+xml" href="/favicon.svg">' in page.text
    icon = client.get("/favicon.svg")
    assert icon.status_code == 200
    assert icon.headers["content-type"].startswith("image/svg+xml")
    assert "<svg" in icon.text


def test_channel_strip_api_exposes_dca_assignment_and_known_state(client):
    from m32_monitor.main import state
    state.channels[1].dca_mask = (1 << 0) | (1 << 3)
    response = client.get("/api/channels")
    assert response.status_code == 200
    channel = next(item for item in response.json()
                   if item["stripType"] == "channel" and item["number"] == 1)
    assert channel["dcaNumbers"] == [1, 4]
    assert channel["dcaAssignmentKnown"] is True
    assert [item["name"] for item in channel["dcaLabels"]] == [
        state.dcas[1]["name"], state.dcas[4]["name"]
    ]


def test_channel_strip_api_marks_hardware_dca_assignment_unknown(monkeypatch):
    from types import SimpleNamespace
    import m32_monitor.main as main
    original_received = set(main.state.received)
    original_state_mode = main.state.mode
    monkeypatch.setattr(main, "settings", SimpleNamespace(mode="hardware"))
    try:
        main.state.mode = "hardware"
        main.state.received.discard("/ch/01/grp/dca")
        channel = next(item for item in main.channels()
                       if item["stripType"] == "channel" and item["number"] == 1)
        assert channel["dcaAssignmentKnown"] is False
    finally:
        main.state.mode = original_state_mode
        main.state.received.clear()
        main.state.received.update(original_received)


def test_dca_endpoint_lists_masters_and_assigned_strips(client):
    from m32_monitor.main import state
    masks = (
        [(strip, "dca_mask") for collection in
         (state.channels, state.auxins, state.fx_returns) for strip in collection.values()]
        + [(strip, "dca_mask") for strip in state.buses.values()]
        + [(strip, "dca_mask") for strip in state.matrices.values()]
        + [(strip, "dca_mask") for strip in state.outputs.values()]
    )
    original_masks = [(strip, key, strip[key] if isinstance(strip, dict) else getattr(strip, key))
                      for strip, key in masks]
    original_name, original_fader = state.dcas[1]["name"], state.dcas[1]["fader"]
    try:
        for strip, key in masks:
            if isinstance(strip, dict): strip[key] = 0
            else: setattr(strip, key, 0)
        state.channels[1].dca_mask = 1
        state.auxins[2].dca_mask = 1
        state.buses[3]["dca_mask"] = 2
        state.dcas[1]["name"] = "Vocals"
        state.dcas[1]["fader"] = 0.63
        response = client.get("/api/dcas")
        assert response.status_code == 200
        data = response.json()
        dca1 = next(item for item in data["dcas"] if item["number"] == 1)
        assert dca1["name"] == "Vocals"
        assert dca1["fader"] == 0.63
        assert dca1["memberCount"] == 2
        assert {(item["family"], item["number"]) for item in dca1["members"]} == {
            ("CH", 1), ("AUX", 2)
        }
        dca2 = next(item for item in data["dcas"] if item["number"] == 2)
        assert [(item["family"], item["number"]) for item in dca2["members"]] == [("BUS", 3)]
    finally:
        for strip, key, value in original_masks:
            if isinstance(strip, dict): strip[key] = value
            else: setattr(strip, key, value)
        state.dcas[1]["name"], state.dcas[1]["fader"] = original_name, original_fader


def test_dca_cards_and_detail_navigation_are_present(client):
    page = client.get("/").text
    assert 'id="dca-cards"' in page
    assert 'id="dca-panel"' in page
    assert "function renderDcas(data)" in page
    assert "function loadDcaDetail(number)" in page
    assert "location.hash='dca/'+number" in page


def test_restart_endpoint_schedules_process_restart(monkeypatch, client):
    import m32_monitor.main as main_module
    scheduled = []
    monkeypatch.setattr(main_module.asyncio, "create_task", lambda task: scheduled.append(task))
    response = client.post("/api/restart")
    assert response.status_code == 202
    assert response.json()["status"] == "restarting"
    assert len(scheduled) == 1
    scheduled[0].close()


def test_restart_button_is_present_and_confirms_action(client):
    page = client.get("/").text
    assert 'id="m32-restart"' in page
    assert "Restart the monitor now?" in page
    assert "fetch('/api/restart'" in page