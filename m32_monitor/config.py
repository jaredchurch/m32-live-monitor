"""Runtime configuration for local, container and simulator modes."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

CONFIG_PATH = Path(os.getenv(
    "M32_MONITOR_CONFIG_FILE",
    Path(__file__).resolve().parent.parent / ".m32-monitor-config.json"
))

@dataclass(frozen=True)
class Settings:
    mode: str
    m32_host: str
    m32_port: int
    osc_listen_host: str
    osc_listen_port: int
    simulator_host: str
    simulator_port: int
    simulator_name: str
    simulator_model: str
    simulator_firmware: str
    simulator_server_version: str

def read_ui_config() -> dict:
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}

def save_ui_config(data: dict) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = CONFIG_PATH.with_suffix(CONFIG_PATH.suffix + ".tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    temporary.replace(CONFIG_PATH)

def get_settings() -> Settings:
    # Dashboard values persist across restarts and override environment defaults.
    ui = read_ui_config()
    mode = str(ui.get("mode", os.getenv("M32_MODE", "simulator"))).lower()
    if mode not in {"simulator", "hardware"}:
        raise ValueError("M32_MODE must be 'simulator' or 'hardware'")
    return Settings(
        mode=mode,
        m32_host=str(ui.get("m32_host", os.getenv("M32_HOST", "192.168.1.100"))),
        m32_port=int(ui.get("m32_port", os.getenv("M32_PORT", "10023"))),
        osc_listen_host=os.getenv("OSC_LISTEN_HOST", "0.0.0.0"),
        osc_listen_port=int(ui.get("osc_listen_port", os.getenv("OSC_LISTEN_PORT", "10024"))),
        simulator_host=os.getenv("SIMULATOR_HOST", "0.0.0.0"),
        simulator_port=int(os.getenv("SIMULATOR_PORT", "10023")),
        simulator_name=os.getenv("SIMULATOR_NAME", "M32-Simulation"),
        simulator_model=os.getenv("SIMULATOR_MODEL", "M32"),
        simulator_firmware=os.getenv("SIMULATOR_FIRMWARE", "4.06"),
        simulator_server_version=os.getenv("SIMULATOR_SERVER_VERSION", "V2.07"),
    )
