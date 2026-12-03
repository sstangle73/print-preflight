"""The printer description the checks hold a file to: a TOML file, by default ~/.print-preflight/config.toml."""

from __future__ import annotations

import copy
import os
import tomllib

DEFAULT_DIR = os.path.join(os.path.expanduser("~"), ".print-preflight")
ENV = "PRINT_PREFLIGHT_CONFIG"

DEFAULTS: dict = {
    "printer": {"name": "the printer", "model": None, "accept_models": [], "nozzle": 0.4},
    "plate": {"type": None, "label": None, "centre": [128, 128], "centre_tolerance": 60},
    # filament type -> required bed temperature (°C). Types not listed are refused when the table is set.
    "bed": {},
    "purge": {"max_multiplier": None},
    "warn": {"brim": True, "supports": True, "tower_behind_parts": False},
    "card": {"footer": "", "approver": "the approver"},
    "bambuddy": {"url": None, "printer_id": 1, "require_timelapse": True},
    "state_dir": DEFAULT_DIR,
}


class ConfigError(Exception):
    pass


def config_path(explicit: str | None = None) -> str:
    return explicit or os.environ.get(ENV) or os.path.join(DEFAULT_DIR, "config.toml")


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load(explicit: str | None = None) -> dict:
    path = config_path(explicit)
    if not os.path.exists(path):
        raise ConfigError(
            f"no config at {path}. Run `print-preflight init` to write an example there, then set your printer."
        )
    with open(path, "rb") as f:
        try:
            cfg = _merge(DEFAULTS, tomllib.load(f))
        except tomllib.TOMLDecodeError as e:
            raise ConfigError(f"{path}: {e}") from e
    if not cfg["printer"].get("model"):
        raise ConfigError(f"{path}: [printer] model is required, e.g. model = \"P1S\"")
    cfg["state_dir"] = os.path.expanduser(cfg["state_dir"])
    url = cfg["bambuddy"].get("url")
    if url:
        cfg["bambuddy"]["url"] = url.rstrip("/")
    cfg["_path"] = path
    return cfg


EXAMPLE = """\
# print-preflight: the printer every sliced file is held to.
# Values here are an example for a Bambu Lab P1S with AMS printing PLA on the Smooth PEI plate.

[printer]
name = "my P1S"            # how the card and messages refer to it
model = "P1S"              # printer_model in the file must be this ("Bambu Lab P1S")
accept_models = []         # other models whose files you also accept, e.g. ["X1C"]; leave empty to be strict
nozzle = 0.4               # mm

[plate]
type = "High Temp Plate"   # the slicer's name for the plate (Smooth PEI is "High Temp Plate" in Bambu Studio)
label = "Smooth PEI"       # what you call it
centre = [128, 128]        # bed centre in mm, for the "parts near the centre" check
centre_tolerance = 60

[bed]                      # required bed temperature by filament type; other types are refused
PLA = 55
# PETG = 70

[purge]
# max_multiplier = 0.4     # refuse files purging more than this share of the slicer's default
                           # (unless you pass --custom-purge for a flush table you set by hand)

[warn]
brim = true                # flag a brim so someone decides whether it's wanted
supports = true
tower_behind_parts = false # flag a prime tower in front of or left of the parts (e.g. a front-left camera)

[card]
footer = ""                # last line of every approval card, e.g. "Timelapse on."
approver = "the approver"  # who the card is for, used in warnings ("flag it to ...")

[bambuddy]
# url = "https://bambuddy.example.lan"   # set to verify uploads and read AMS colours
printer_id = 1
require_timelapse = true   # the gate refuses queue items without "timelapse": true

# state_dir = "~/.print-preflight"        # where pass and card records are kept
"""
