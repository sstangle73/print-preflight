"""Build small synthetic .gcode.3mf files shaped like Bambu Studio's, so the tests need no real models."""

from __future__ import annotations

import hashlib
import json
import zipfile

import pytest

P1S = {"model": "Bambu Lab P1S", "settings": "Bambu Lab P1S 0.4 nozzle", "change": ";=P1S 20251031="}
A1 = {"model": "Bambu Lab A1", "settings": "Bambu Lab A1 0.4 nozzle", "change": ";===== A1 change filament ====="}


def gcode(printer=P1S, bed=55, bed_type="High Temp Plate", flush="0.4", nozzle="0.4", changes=2, brim=False,
          supports=False):
    lines = [
        "; HEADER_BLOCK_START",
        "; model printing time: 1h 1m; total estimated time: 1h 2m 3s",
        "; HEADER_BLOCK_END",
        "; CONFIG_BLOCK_START",
        f"; printer_model = {printer['model']}",
        f"; printer_settings_id = {printer['settings']}",
        f"; curr_bed_type = {bed_type}",
        f"; nozzle_diameter = {nozzle}",
        f"; flush_multiplier = {flush}",
        f"; brim_type = {'brim_ears' if brim else 'no_brim'}",
        "; layer_height = 0.2",
        "; max_z_height = 20",
        f"; change_filament_gcode = {printer['change']}\\nM620 S[next_extruder]A\\n; FLUSH_START\\n; FLUSH_END",
        "; filament_density = 1.26,1.26",
        "; filament_diameter = 1.75,1.75",
        "; CONFIG_BLOCK_END",
        f"M140 S{bed}",
        f"M190 S{bed}",
        "M620 S0A",
        "; FEATURE: Custom",
        "G1 X1 E40",
        "; FEATURE: Outer wall",
        "G1 X2 E400",
    ]
    if brim:
        lines += ["; FEATURE: Brim", "G1 X3 E20"]
    if supports:
        lines += ["; FEATURE: Support", "G1 X3 E30"]
    for i in range(changes):
        # a colour change: cut, reload what the cut pulled back (nets to nothing), purge, prime tower, part
        lines += [f"M620 S{(i + 1) % 2}A", "M628 S1", "G1 E18", "M629", "; FEATURE: Prime tower",
                  "; FLUSH_START", "G1 E50", "; FLUSH_END", "G1 X5 E20", "; FEATURE: Outer wall", "G1 X6 E100"]
    lines += ["M140 S0"]
    return "\n".join(lines) + "\n"


def make_3mf(path, *, plates=(1,), tamper=False, filaments=(("PLA", "#000000", 20.0), ("PLA", "#FFFFFF", 8.0)),
             bbox=(100, 100, 150, 140), tower=(200, 200, 220, 220), **kw):
    with zipfile.ZipFile(path, "w") as z:
        for n in plates:
            g = gcode(**kw).encode()
            z.writestr(f"Metadata/plate_{n}.gcode", g)
            md5 = hashlib.md5(g).hexdigest()
            z.writestr(f"Metadata/plate_{n}.gcode.md5", ("0" * 32) if tamper else md5)
            objs = [{"name": "part", "bbox": list(bbox)}]
            if tower:
                objs.append({"name": "wipe_tower", "bbox": list(tower)})
            z.writestr(f"Metadata/plate_{n}.json", json.dumps({"bbox_objects": objs}))
        fil = "".join(
            f'<filament id="{i}" tray_info_idx="" type="{t}" color="{c}" used_m="1" used_g="{g:.2f}" />'
            for i, (t, c, g) in enumerate(filaments, 1))
        z.writestr("Metadata/slice_info.config", f"<config><plate>{fil}</plate></config>")
    return str(path)


CONFIG = """
[printer]
name = "Test P1S"
model = "P1S"
nozzle = 0.4

[plate]
type = "High Temp Plate"
label = "Smooth PEI"

[bed]
PLA = 55

[purge]
max_multiplier = 0.4

[warn]
tower_behind_parts = true

[card]
footer = "Timelapse on."
approver = "the tester"

[bambuddy]
url = "https://bambuddy.example.test"
printer_id = 1
"""


@pytest.fixture
def cfg_path(tmp_path):
    p = tmp_path / "config.toml"
    # state_dir is a top-level key, so it goes before the first [table]
    p.write_text(f'state_dir = "{(tmp_path / "state").as_posix()}"\n' + CONFIG, encoding="utf-8")
    return str(p)


@pytest.fixture
def cfg(cfg_path):
    from print_preflight import config

    return config.load(cfg_path)
