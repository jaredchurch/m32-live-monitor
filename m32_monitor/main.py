"""FastAPI application and runtime lifecycle."""
from contextlib import asynccontextmanager
import asyncio
import os
import sys
from pathlib import Path
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
import socket
import time
from fastapi.responses import FileResponse
from m32_monitor.config import get_settings, read_ui_config, save_ui_config
from m32_monitor.hardware import HardwareMonitor
from m32_monitor.simulator import Simulator, TYPE_NAMES_FX_1_4, TYPE_NAMES_FX_5_8
from m32_monitor.state import ConsoleState
from m32_monitor.scenarios import apply_scenario, list_scenarios
from m32_monitor.osc_catalogue import catalogue_snapshot
from pythonosc.osc_packet import OscPacket, ParseError
from pythonosc.osc_message_builder import OscMessageBuilder

settings=get_settings()
state=ConsoleState()
runtime=None

@asynccontextmanager
async def lifespan(_app):
    global runtime
    if settings.mode=="simulator":
        state.mode="simulator"
        runtime=Simulator(state, settings.simulator_host, settings.simulator_port,
                          name=settings.simulator_name, model=settings.simulator_model,
                          firmware=settings.simulator_firmware,
                          server_version=settings.simulator_server_version)
        apply_scenario(state, "service")
    else:
        runtime=HardwareMonitor(state,settings.m32_host,settings.m32_port,
                                settings.osc_listen_host,settings.osc_listen_port)
    await runtime.start()
    try: yield
    finally:
        await runtime.stop()
        runtime=None

app=FastAPI(title="M32 Simulation",version="0.2.0",
            description="Local-first, read-only monitoring for a Midas M32.",lifespan=lifespan)

@app.get("/")
def home():
    return FileResponse(
        Path(__file__).parent/"web"/"index.html",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache"},
    )

@app.get("/favicon.svg", include_in_schema=False)
def favicon():
    return FileResponse(Path(__file__).parent/"web"/"favicon.svg", media_type="image/svg+xml")

@app.get("/console-icons.svg", include_in_schema=False)
def console_icons_svg():
    return FileResponse(
        Path(__file__).parent/"web"/"console-icons.svg",
        media_type="image/svg+xml",
        headers={"Cache-Control": "no-cache"},
    )

@app.get("/health")
def health():
    return {"status":"ok"}



class DashboardConfig(BaseModel):
    mode: str
    m32_host: str
    m32_port: int = Field(ge=1, le=65535)
    osc_listen_port: int = Field(ge=1, le=65535)


@app.get("/api/config")
def dashboard_config():
    """Return persisted dashboard configuration and active runtime settings."""
    desired = {
        "mode": settings.mode,
        "m32_host": settings.m32_host,
        "m32_port": settings.m32_port,
        "osc_listen_port": settings.osc_listen_port,
    }
    desired.update({key: value for key, value in read_ui_config().items()
                    if key in desired})
    return {
        **desired,
        "active_mode": state.mode,
        "restart_required": desired["mode"] != state.mode
            or desired["m32_port"] != settings.m32_port
            or desired["osc_listen_port"] != settings.osc_listen_port,
    }


@app.post("/api/config")
def update_dashboard_config(config: DashboardConfig):
    """Persist dashboard settings and apply an active hardware target change."""
    mode = config.mode.strip().lower()
    if mode not in {"simulator", "hardware"}:
        raise HTTPException(status_code=400, detail="Mode must be simulator or hardware")
    host = config.m32_host.strip()
    if not host or len(host) > 253 or any(ch.isspace() for ch in host) or "://" in host or "/" in host:
        raise HTTPException(status_code=400, detail="Enter an IP address or DNS hostname, not a URL")
    try:
        socket.getaddrinfo(host, config.m32_port, type=socket.SOCK_DGRAM)
    except OSError as exc:
        raise HTTPException(status_code=400, detail="Console host could not be resolved: %s" % exc) from exc

    selected = {
        "mode": mode,
        "m32_host": host,
        "m32_port": config.m32_port,
        "osc_listen_port": config.osc_listen_port,
    }
    try:
        save_ui_config(selected)
    except OSError as exc:
        raise HTTPException(status_code=500, detail="Unable to save configuration: %s" % exc) from exc

    restart_required = (mode != state.mode or config.m32_port != settings.m32_port
                        or config.osc_listen_port != settings.osc_listen_port)
    if mode == "hardware" and isinstance(runtime, HardwareMonitor):
        runtime.host = host
        runtime.port = config.m32_port
        runtime.diagnostics.console_host = host
        runtime.diagnostics.expected.clear()
        runtime.diagnostics.cycle_received.clear()
        runtime.diagnostics.last_received.clear()
        runtime.diagnostics.last_cycle_at = None
        runtime.diagnostics.cycle_started_at = None
        runtime.state.last_seen = None
        if config.m32_port != settings.m32_port:
            restart_required = True
    return {
        **selected,
        "restart_required": restart_required,
        "message": (
            "Configuration saved. Restart the monitor to apply the mode or listener changes."
            if restart_required else "Configuration saved and console target updated."
        ),
    }


async def _restart_process():
    """Re-exec the local Uvicorn process so persisted dashboard settings take effect."""
    await asyncio.sleep(1.0)  # Allow the HTTP response to reach the browser.
    command = [
        sys.executable, "-m", "uvicorn", "m32_monitor.main:app",
        "--host", os.getenv("WEB_HOST", "127.0.0.1"),
        "--port", os.getenv("WEB_PORT", "8000"),
    ]
    os.execv(sys.executable, command)


@app.post("/api/restart", status_code=202)
async def restart_monitor():
    """Restart the local Uvicorn process using the saved dashboard configuration."""
    asyncio.create_task(_restart_process())
    return {"status": "restarting",
            "message": "Monitor is restarting. The dashboard will reconnect shortly."}

@app.get("/api/discover")
def discover_consoles():
    """Discover M32/X32 consoles responding to OSC info broadcasts on the local LAN."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.settimeout(0.25)
    devices = {}
    try:
        sock.bind(("", 0))
        for address in ("/xinfo", "/info"):
            builder = OscMessageBuilder(address=address)
            sock.sendto(builder.build().dgram, ("255.255.255.255", 10023))
        deadline = time.monotonic() + 2.0
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            sock.settimeout(min(0.25, remaining))
            try:
                packet_data, peer = sock.recvfrom(4096)
            except socket.timeout:
                continue
            try:
                packet = OscPacket(packet_data)
            except ParseError:
                continue
            for timed_message in packet.messages:
                message = timed_message.message
                if message.address not in ("/xinfo", "/info"):
                    continue
                fields = [str(value) for value in message.params]
                joined = " ".join(fields).upper()
                model = next((token for token in ("M32", "X32") if token in joined), None)
                if not model:
                    continue
                firmware = next((value for value in reversed(fields)
                                 if value and value[0].isdigit() and "." in value), None)
                name = next((value for value in fields
                             if value and value.upper() not in
                             ("OSC-SERVER", "M32", "X32") and
                             not (value[0].isdigit() and "." in value)), None)
                devices[peer[0]] = {
                    "ip": peer[0], "model": model,
                    "name": name or model, "firmware": firmware,
                    "details": fields,
                }
    finally:
        sock.close()
    return {"devices": sorted(devices.values(), key=lambda device: device["ip"]),
            "message": "No M32/X32 consoles responded." if not devices else None}


@app.get("/api/status")
def status():
    online=state.online
    return {"application":"M32 Simulation","mode":state.mode,
            "m32_host":runtime.host if settings.mode=="hardware" and isinstance(runtime, HardwareMonitor) else None,
            "m32_port":runtime.port if isinstance(runtime, HardwareMonitor) else settings.m32_port,
            "osc_listen_port":settings.osc_listen_port,
            "connection":"connected" if online else "waiting for console",
            "online":online,"read_only":settings.mode=="hardware"}

@app.get("/api/fx-rack")
def fx_rack():
    """Return the current effect type assigned to each FX rack slot."""
    result = []
    for number, fx in state.fx.items():
        names = TYPE_NAMES_FX_1_4 if number <= 4 else TYPE_NAMES_FX_5_8
        effect_type = int(fx.get("type", 0))
        result.append({
            "number": number,
            "name": names[effect_type] if 0 <= effect_type < len(names) else None,
            "known": settings.mode == "simulator" or "/fx/%d/type" % number in state.received,
        })
    return {"effects": result}

@app.get("/api/channels")
def channels():
    """Return input strips and bus masters with DCA assignments and EQ settings."""
    result=[]
    for channel in state.visible_channels(include_off=True):
        kind = channel.get("stripType")
        family = {"channel": "ch", "aux": "auxin", "fx_return": "fxrtn"}[kind]
        prefix = "/%s/%02d/" % (family, channel["number"])
        channel["sourceLabel"] = ("FX RETURN" if kind == "fx_return"
                                  else state.source_label(channel["source"]))
        masks = [channel.get("dca_mask", 0)]
        if channel.get("stereoLinked"):
            masks.append(channel.get("linkedDcaMask", 0))
        assigned = sorted({n for mask in masks for n in range(1, 9) if mask & (1 << (n - 1))})
        channel["dcaNumbers"] = assigned
        channel["dcaAssignmentKnown"] = (settings.mode == "simulator" or
                                         state._known(prefix + "grp/dca"))
        if channel.get("stereoLinked"):
            linked_prefix = "/%s/%02d/" % (family, channel["linkedNumber"])
            channel["dcaAssignmentKnown"] = (channel["dcaAssignmentKnown"] and
                                             (settings.mode == "simulator" or
                                              state._known(linked_prefix + "grp/dca")))
        channel["dcaLabels"] = [{"number": n, "name": state.dcas[n]["name"],
                                  "muted": state.dca_mutes_enabled is True and not state.dcas[n]["on"],
                                  "fader": state.dcas[n]["fader"]} for n in assigned]
        channel["mutedDcas"] = [n for n in assigned
                                if state.dca_mutes_enabled is True and not state.dcas[n]["on"]]
        channel["dcaMuteUnknown"] = [n for n in assigned if state.dca_mutes_enabled is None]
        channel["eqOn"] = bool(state.strip_nodes.get(prefix + "eq/on", 0))
        band_count = 6 if family == "bus" else 4
        channel["eqBands"] = [
            {"number": band, "type": state.strip_nodes.get(prefix + "eq/%d/type" % band, 2),
             "frequency": state.strip_nodes.get(prefix + "eq/%d/f" % band, 1000.0),
             "gain": state.strip_nodes.get(prefix + "eq/%d/g" % band, 0.0),
             "q": state.strip_nodes.get(prefix + "eq/%d/q" % band, 1.0)}
            for band in range(1, band_count + 1)]
        result.append(channel)

    for number, bus in state.buses.items():
        prefix = "/bus/%02d/" % number
        assigned = [n for n in range(1, 9) if bus["dca_mask"] & (1 << (n - 1))]
        result.append({
            **bus, "stripType": "bus", "active": bool(bus["colour"] != 0),
            "offReason": "STRIP OFF" if bus["colour"] == 0 else "",
            "sourceLabel": "BUS MASTER", "muted": not bus["on"],
            "dcaNumbers": assigned,
            "dcaAssignmentKnown": (settings.mode == "simulator" or
                                   state._known(prefix + "grp/dca")),
            "dcaLabels": [{"number": n, "name": state.dcas[n]["name"],
                           "muted": state.dca_mutes_enabled is True and not state.dcas[n]["on"],
                           "fader": state.dcas[n]["fader"]} for n in assigned],
            "mutedDcas": [n for n in assigned
                          if state.dca_mutes_enabled is True and not state.dcas[n]["on"]],
            "dcaMuteUnknown": [n for n in assigned if state.dca_mutes_enabled is None],
            "busPair": {
                "number": number if number % 2 else number - 1,
                "partner": number + 1 if number % 2 else number - 1,
                "linked": bool(state.config_links["buslink"].get("%d-%d" % (number if number % 2 else number - 1, number + 1 if number % 2 else number), 0)),
                "known": (settings.mode == "simulator" or "/config/buslink/%d-%d" % (number if number % 2 else number - 1, number + 1 if number % 2 else number) in state.received),
                "faderMuteLinked": bool(state.link_config["fdrmute"]),
                "faderMuteKnown": (settings.mode == "simulator" or "/config/linkcfg/fdrmute" in state.received),
            },
            "busMix": {
                "stereo": bool(state.strip_nodes.get(prefix + "mix/st", 1)),
                "pan": float(state.strip_nodes.get(prefix + "mix/pan", 0.0)),
                "mono": bool(state.strip_nodes.get(prefix + "mix/mono", 0)),
                "monoLevel": float(state.strip_nodes.get(prefix + "mix/mlevel", 0.75)),
            },
            "matrixSends": [
                {
                    "number": matrix,
                    "on": bool(bus.get("matrix_sends", {}).get(
                        matrix, {"on": True, "level": 0.0})["on"]),
                    "level": float(bus.get("matrix_sends", {}).get(
                        matrix, {"on": True, "level": 0.0})["level"]),
                    "known": (settings.mode == "simulator" or (
                        state._known(prefix + "mix/%02d/on" % matrix) and
                        state._known(prefix + "mix/%02d/level" % matrix))),
                }
                for matrix in range(1, 7)
            ],
            "eqOn": bool(state.strip_nodes.get(prefix + "eq/on", 0)),
            "eqBands": [{"number": band,
                         "type": state.strip_nodes.get(prefix + "eq/%d/type" % band, 2),
                         "frequency": state.strip_nodes.get(prefix + "eq/%d/f" % band, 1000.0),
                         "gain": state.strip_nodes.get(prefix + "eq/%d/g" % band, 0.0),
                         "q": state.strip_nodes.get(prefix + "eq/%d/q" % band, 1.0)}
                        for band in range(1, 7)]
        })
    return result


@app.get("/api/dcas")
def dcas():
    """Return DCA masters and every strip assigned to each one."""
    members_by_dca = {number: [] for number in state.dcas}
    assignment_known = {number: True for number in state.dcas}

    def add_member(mask, family, number, name, address):
        known = settings.mode == "simulator" or state._known(address)
        for dca_number in range(1, 9):
            if int(mask or 0) & (1 << (dca_number - 1)):
                members_by_dca[dca_number].append({
                    "family": family, "number": number, "name": name,
                    "assignmentKnown": known
                })
            if not known:
                assignment_known[dca_number] = False

    for family, collection, prefix, label in (
        ("ch", state.channels, "ch", "CH"),
        ("auxin", state.auxins, "auxin", "AUX"),
        ("fxrtn", state.fx_returns, "fxrtn", "FX RTN"),
    ):
        for number, strip in collection.items():
            add_member(strip.dca_mask, label, number, strip.name,
                       "/%s/%02d/grp/dca" % (prefix, number))
    for number, strip in state.buses.items():
        add_member(strip["dca_mask"], "BUS", number, strip["name"],
                   "/bus/%02d/grp/dca" % number)
    for number, strip in state.matrices.items():
        add_member(strip["dca_mask"], "MATRIX", number, strip["name"],
                   "/mtx/%02d/grp/dca" % number)
    for key, label, name, address in (
        ("main_st", "MAIN", "Main L/R", "/main/st/grp/dca"),
        ("main_mono", "MAIN", "Mono/C", "/main/m/grp/dca"),
    ):
        add_member(state.outputs[key]["dca_mask"], label, key, name, address)

    result = []
    for number, dca in state.dcas.items():
        prefix = "/dca/%d/" % number
        result.append({
            **dca,
            "known": {
                field: settings.mode == "simulator" or prefix + path in state.received
                for field, path in (("name", "config/name"), ("icon", "config/icon"),
                                    ("colour", "config/color"), ("on", "on"), ("fader", "fader"))
            },
            "assignmentKnown": assignment_known[number],
            "members": members_by_dca[number],
            "memberCount": len(members_by_dca[number]),
        })
    return {"dcas": result, "dcaMutesEnabled": state.dca_mutes_enabled}


@app.get("/api/strip/{family}/{number}")
def strip_detail(family: str, number: int):
    """Return the complete known parameter snapshot for one console strip."""
    collections = {"ch": state.channels, "auxin": state.auxins,
                   "fxrtn": state.fx_returns, "bus": state.buses}
    if family not in collections or number not in collections[family]:
        raise HTTPException(status_code=404, detail="Unknown strip")
    strip = collections[family][number]
    if hasattr(strip, "as_dict"):
        strip = strip.as_dict()
    schema = state.strip_node_schema[family]
    prefix = "/%s/%02d/" % (family, number)
    groups = []
    for node, fields in schema.items():
        values = []
        for field_name, spec in fields.items():
            address = prefix + node + "/" + field_name
            value = state.strip_nodes.get(address)
            # Channel send levels and switches are maintained on ChannelState,
            # rather than in the generic strip-node dictionary.
            if family in ("ch", "auxin", "fxrtn") and node.startswith("mix/"):
                send_number_text = node.split("/", 1)[1]
                if send_number_text.isdigit():
                    send_number = int(send_number_text)
                    send = strip.get("sends", {}).get(send_number, {})
                    if field_name in ("on", "level") and field_name in send:
                        value = int(send[field_name]) if field_name == "on" else send[field_name]
                    elif field_name == "type" and send_number in strip.get("send_types", {}):
                        value = strip["send_types"][send_number]
            enum = spec[5]
            display = (enum[int(value)] if enum and isinstance(value, (int, float))
                       and int(value) == value and 0 <= int(value) < len(enum)
                       else value)
            values.append({"name": field_name, "value": value, "display": display,
                           "enum": list(enum) if enum else None,
                           "known": address in state.received or settings.mode == "simulator"})
        groups.append({"name": node, "values": values})
    link_family = "mtxlink" if family == "bus" else "buslink"
    bus_links = {
        pair: {
            "linked": bool(value),
            "known": settings.mode == "simulator" or "/config/" + link_family + "/" + pair in state.received,
        }
        for pair, value in state.config_links[link_family].items()
    }
    headamp = None
    if family == "ch":
        if settings.mode == "simulator":
            # The simulator has no separate input-patch/headamp engine yet;
            # retain its simple IN01 -> local headamp mapping.
            source_number = int(strip.get("source") or 0)
            headamp_index = source_number - 24 if 24 <= source_number <= 55 else None
            mapping_known = True
        else:
            # Use the console's actual physical preamp mapping. The selected
            # channel source may be a logical IN slot whose patch is AES50,
            # Card, User In, etc.; it is not itself the headamp index.
            input_index = int(number) - 1
            headamp_index = state.input_headamps.get(input_index)
            mapping_known = "/-ha/%02d/index" % input_index in state.received
        if headamp_index is None:
            headamp = {
                "index": None, "source": "Physical preamp mapping not received",
                "phantom": False, "phantomKnown": False,
            }
        elif headamp_index == -1:
            headamp = {
                "index": -1, "source": "No physical preamp assigned",
                "phantom": False, "phantomKnown": False,
            }
        elif 0 <= headamp_index <= 127:
            headamp_address = "/headamp/%03d/phantom" % headamp_index
            headamp_state = state.headamps[headamp_index]
            if headamp_index < 32:
                source_label = "Local XLR %02d" % (headamp_index + 1)
            elif headamp_index < 80:
                source_label = "AES50-A %02d" % (headamp_index - 31)
            else:
                source_label = "AES50-B %02d" % (headamp_index - 79)
            headamp = {
                "index": headamp_index,
                "source": source_label,
                "phantom": bool(headamp_state["phantom"]),
                "phantomKnown": (mapping_known and
                                 (settings.mode == "simulator" or headamp_address in state.received)),
            }
    group_assignments = {
        "dcas": [n for n in range(1, 9) if int(strip.get("dca_mask") or 0) & (1 << (n - 1))],
        "muteGroups": [n for n in range(1, 7) if int(strip.get("mute_mask") or 0) & (1 << (n - 1))],
        "dcaKnown": settings.mode == "simulator" or prefix + "grp/dca" in state.received,
        "muteKnown": settings.mode == "simulator" or prefix + "grp/mute" in state.received,
    }
    return {"family": family, "number": number, "strip": strip,
            "groups": groups, "groupAssignments": group_assignments,
            "busLinks": bus_links, "headamp": headamp,
            "faderMuteLinked": bool(state.link_config["fdrmute"]),
            "faderMuteLinkKnown": settings.mode == "simulator" or "/config/linkcfg/fdrmute" in state.received,
            "mode": settings.mode}


@app.get("/api/output-matrix")
def output_matrix():
    """Effective per-channel signal paths, including the reason for each mute."""
    return state.output_matrix()


@app.get("/api/matrix-inputs")
def matrix_inputs():
    """Effective Bus/Main-to-Matrix signal paths."""
    return state.matrix_input_matrix()


@app.get("/api/dp48")
def dp48_configuration():
    """Return read-only DP48 group and broadcast configuration."""
    return state.dp48_snapshot()


@app.get("/api/routing-map")
def routing_map():
    """Return patchbay, FX and monitor routing assignments with freshness markers."""
    snapshot = state.routing.snapshot()
    # User In assignments are held in ConsoleState rather than RoutingState:
    # ConsoleState validates and retains /config/userrout/in/01...32 directly.
    snapshot["user_inputs"] = [
        {
            "slot": slot,
            "address": "/config/userrout/in/%02d" % slot,
            "known": "/config/userrout/in/%02d" % slot in state.received,
            "value": state.user_rout_in[slot],
        }
        for slot in range(1, 33)
    ]
    return snapshot


@app.post("/api/hardware/host")
def set_hardware_host(host: str):
    """Change the physical console destination without restarting the monitor."""
    if settings.mode != "hardware" or not isinstance(runtime, HardwareMonitor):
        raise HTTPException(status_code=409, detail="Console address can only be changed in hardware mode")
    selected = host.strip()
    if not selected or len(selected) > 253 or any(ch.isspace() for ch in selected) or "://" in selected or "/" in selected:
        raise HTTPException(status_code=400, detail="Enter an IP address or DNS hostname, not a URL")
    try:
        socket.getaddrinfo(selected, settings.m32_port, type=socket.SOCK_DGRAM)
    except OSError as exc:
        raise HTTPException(status_code=400, detail="Host could not be resolved: %s" % exc) from exc
    runtime.host = selected
    runtime.diagnostics.console_host = selected
    runtime.diagnostics.expected.clear()
    runtime.diagnostics.cycle_received.clear()
    runtime.diagnostics.last_received.clear()
    runtime.diagnostics.last_cycle_at = None
    runtime.diagnostics.cycle_started_at = None
    runtime.state.last_seen = None
    return {"m32_host": selected, "message": "Console target updated; a fresh enquiry cycle is starting."}


@app.get("/api/diagnostics")
def diagnostics():
    """Structured OSC transport and protocol diagnostics."""
    if settings.mode != "hardware" or runtime is None:
        return {"mode": settings.mode, "available": False, "message": "OSC diagnostics are available in hardware mode."}
    return {"mode": settings.mode, "available": True, "console_port": runtime.port,
            **runtime.diagnostics.snapshot(state.online)}

@app.post("/api/diagnostics/pause")
def pause_diagnostics():
    """Pause diagnostic capture without stopping console monitoring."""
    if settings.mode != "hardware" or not isinstance(runtime, HardwareMonitor):
        raise HTTPException(status_code=409, detail="Diagnostics recording controls are only available in hardware mode")
    runtime.diagnostics.recording = False
    return {"recording": False, "message": "Diagnostics recording paused; console monitoring continues."}


@app.post("/api/diagnostics/start")
def start_diagnostics():
    """Resume diagnostic capture."""
    if settings.mode != "hardware" or not isinstance(runtime, HardwareMonitor):
        raise HTTPException(status_code=409, detail="Diagnostics recording controls are only available in hardware mode")
    runtime.diagnostics.recording = True
    return {"recording": True, "message": "Diagnostics recording started."}


@app.post("/api/diagnostics/clear")
def clear_diagnostics():
    """Clear captured diagnostics without changing console state or stopping monitoring."""
    if settings.mode != "hardware" or not isinstance(runtime, HardwareMonitor):
        raise HTTPException(status_code=409, detail="Diagnostics controls are only available in hardware mode")
    runtime.diagnostics.clear()
    return {"cleared": True, "recording": runtime.diagnostics.recording}


@app.post("/api/diagnostics/refresh")
def refresh_all_console_data():
    """Request a full immediate console enquiry cycle."""
    if settings.mode != "hardware" or not isinstance(runtime, HardwareMonitor):
        raise HTTPException(status_code=409, detail="A full console refresh is only available in hardware mode")
    runtime.request_full_refresh()
    return {"requested": True, "message": "A full console refresh has been queued."}


@app.get("/api/meters")
def meters():
    """Latest read-only audio meter streams received from the console."""
    return state.meters_snapshot()


@app.get("/api/osc-catalogue")
def osc_catalogue():
    """Categorized X32/M32 OSC address-family and command catalogue."""
    return catalogue_snapshot()


@app.post("/api/simulator/response-delay")
def set_simulator_response_delay(delay_ms: int = 0):
    """Set a diagnostic delay for simulator replies to test client timing sensitivity."""
    if settings.mode != "simulator" or runtime is None:
        raise HTTPException(status_code=409, detail="Response delay is only available in simulator mode")
    try:
        selected = runtime.set_response_delay(delay_ms)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    runtime.record("system", "response_delay_changed",
                   detail="Simulator protocol response delay set to %d ms" % selected)
    return {"response_delay_ms": selected}


@app.get("/api/simulator/scenarios")
def simulator_scenarios():
    """Available deterministic simulator presets."""
    if settings.mode != "simulator":
        raise HTTPException(status_code=409, detail="Scenarios are only available in simulator mode")
    return {"scenarios": list_scenarios()}


@app.post("/api/simulator/scenarios/{scenario_id}")
def select_simulator_scenario(scenario_id: str):
    """Reset simulator state to a named scenario."""
    if settings.mode != "simulator":
        raise HTTPException(status_code=409, detail="Scenarios are only available in simulator mode")
    try:
        selected = apply_scenario(state, scenario_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if runtime is not None:
        runtime.record("system", "scenario_loaded", detail=selected)
    return selected


@app.get("/api/simulator/logs")
def simulator_logs(limit: int = 500, direction: str | None = None,
                   outcome: str | None = None, search: str | None = None,
                   exceptions_only: bool = False, all_events: bool = False):
    """Recent inbound/outbound OSC traffic, including unsupported requests."""
    if settings.mode != "simulator" or runtime is None:
        raise HTTPException(status_code=409, detail="Simulator logs are only available in simulator mode")
    return runtime.snapshot(limit=None if all_events else limit, direction=direction, outcome=outcome, search=search,
                            exceptions_only=exceptions_only)


@app.post("/api/simulator/logs/exceptions-only")
def set_simulator_exceptions_only(enabled: bool = True):
    """Capture only exception events, retaining them in the dedicated exception buffer."""
    if settings.mode != "simulator" or runtime is None:
        raise HTTPException(status_code=409, detail="Simulator logging is only available in simulator mode")
    return {"capture_exceptions_only": runtime.set_capture_exceptions_only(enabled)}


@app.post("/api/simulator/logs/pause")
def pause_simulator_logs(paused: bool = True):
    """Pause or resume capture of simulator OSC events."""
    if settings.mode != "simulator" or runtime is None:
        raise HTTPException(status_code=409, detail="Simulator logs are only available in simulator mode")
    return {"logging_paused": runtime.set_logging_paused(paused)}


@app.delete("/api/simulator/logs")
def clear_simulator_logs():
    """Clear the in-memory simulator OSC event log."""
    if settings.mode != "simulator" or runtime is None:
        raise HTTPException(status_code=409, detail="Simulator logs are only available in simulator mode")
    runtime.clear_events()
    return {"cleared": True}
