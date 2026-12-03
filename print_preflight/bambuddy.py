"""The few Bambuddy API reads the card and the gate need. Bambuddy: https://github.com/maziggy/bambuddy"""

from __future__ import annotations

import json
import urllib.request


def api(cfg: dict) -> str:
    return cfg["bambuddy"]["url"] + "/api/v1"


def get(cfg: dict, path: str, timeout: float = 15):
    with urllib.request.urlopen(api(cfg) + path, timeout=timeout) as r:  # noqa: S310 - the configured server
        return json.load(r)


def library_hash(cfg: dict, library_id: int) -> str | None:
    return get(cfg, f"/library/files/{library_id}").get("file_hash")


def ams_trays(cfg: dict) -> dict[int, dict]:
    """Tray id (0-3 first AMS, 4-7 second, ...) -> tray info with tray_color. Empty if unreachable."""
    trays: dict[int, dict] = {}
    try:
        st = get(cfg, f"/printers/{cfg['bambuddy']['printer_id']}/status")
    except Exception:  # noqa: BLE001 - colours fall back to the file's own
        return trays
    for unit in st.get("ams") or []:
        for t in unit.get("tray", unit.get("trays", [])):
            try:
                trays[int(t["id"]) + 4 * int(unit.get("id", 0))] = t
            except (KeyError, TypeError, ValueError):
                continue
    return trays


def viewer_link(cfg: dict, library_id: int) -> str:
    return f"{cfg['bambuddy']['url']}/gcode-viewer?library_file={library_id}"


def queue_item(cfg: dict, queue_id: int) -> dict:
    return get(cfg, f"/queue/{queue_id}", timeout=10)
