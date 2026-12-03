"""Read what a sliced Bambu Studio / OrcaSlicer .gcode.3mf says about itself.

Everything here comes from the file: the G-code's own config header, the per-plate JSON and slice_info.config.
Nothing is taken from the slicer project's name or from what the user believes the file is.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import zipfile

# Bambu model names as they appear in printer_model ("Bambu Lab P1S") and in the first line of the
# change_filament_gcode template (";=P1S 20251031=", ";===== A1 ..."). Longest first so "X1C" wins over "X1".
KNOWN_MODELS = ("A1 mini", "X1E", "X1C", "P1P", "P1S", "P2S", "H2D", "H2S", "H2C", "X1", "A1")

# Filament density in g/cm³ by type, for turning extrusion length into grams. Close enough for a split by
# feature; the slicer's own per-filament total is reported beside it.
DENSITY = {"PLA": 1.26, "PETG": 1.27, "ABS": 1.05, "ASA": 1.07, "TPU": 1.22, "PC": 1.20, "PA": 1.14}
DEFAULT_DENSITY = 1.24
FILAMENT_DIAMETER_MM = 1.75

HEADER_KEYS = (
    "printer_model", "printer_settings_id", "curr_bed_type", "nozzle_diameter", "flush_multiplier",
    "flush_volumes_matrix", "filament_type", "filament_colour", "brim_type", "enable_support",
    "enable_prime_tower", "print_sequence", "layer_height", "max_z_height",
)


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def norm_model(name: str | None) -> str:
    """'Bambu Lab A1 mini' -> 'A1MINI'; 'p1s' -> 'P1S'."""
    name = (name or "").strip()
    if name.lower().startswith("bambu lab "):
        name = name[10:]
    return name.upper().replace(" ", "").replace("-", "")


def model_token(text: str) -> str | None:
    """The first known Bambu model named in text, or None."""
    for m in KNOWN_MODELS:
        if re.search(r"(?<![A-Za-z0-9])" + re.escape(m) + r"(?![A-Za-z0-9])", text, re.I):
            return m
    return None


def _header(g: str, key: str) -> str | None:
    m = re.search(r"^; " + re.escape(key) + r"\s*[=:]\s*(.*)$", g, re.M)
    return m.group(1).strip() if m else None


def plates_in(path: str) -> list[int]:
    with zipfile.ZipFile(path) as z:
        return sorted(int(m.group(1)) for n in z.namelist() if (m := re.match(r"Metadata/plate_(\d+)\.gcode$", n)))


def analyse(path: str, plate: int | None = None) -> dict:
    """Facts about one plate of a .gcode.3mf. `plate` may be omitted when the file has exactly one."""
    a: dict = {"file": os.path.abspath(path), "sha256": sha256(path)}
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        plates = sorted(int(m.group(1)) for n in names if (m := re.match(r"Metadata/plate_(\d+)\.gcode$", n)))
        if plate is None and len(plates) == 1:
            plate = plates[0]
        a["plates"], a["plate"] = plates, plate
        if plate not in plates:
            return a
        graw = z.read(f"Metadata/plate_{plate}.gcode")
        md5_name = f"Metadata/plate_{plate}.gcode.md5"
        a["md5_ok"] = md5_name not in names or (
            z.read(md5_name).decode().strip().lower() == hashlib.md5(graw).hexdigest()  # noqa: S324 - the slicer's own check
        )
        pj_name = f"Metadata/plate_{plate}.json"
        pj = json.loads(z.read(pj_name)) if pj_name in names else {}
        si = z.read("Metadata/slice_info.config").decode() if "Metadata/slice_info.config" in names else ""

    g = graw.decode("utf-8", "replace")
    for k in HEADER_KEYS:
        a[k] = _header(g, k)
    m = re.search(r"total estimated time:\s*([^;\n]+)", g)
    a["total_time"] = m.group(1).strip() if m else None
    a["total_seconds"] = duration_seconds(a["total_time"])

    i = g.find("; change_filament_gcode = ")
    head = g[i + 26:i + 90] if i >= 0 else ""
    a["change_gcode_head"] = head.split("\\n")[0].split("\n")[0]
    a["change_gcode_model"] = model_token(a["change_gcode_head"])
    a["bed_temps"] = sorted({int(float(t)) for t in re.findall(r"^M1(?:40|90) S(\d+(?:\.\d+)?)", g, re.M)})

    used = {}
    for m in re.finditer(r'<filament id="(\d+)"[^>]*type="([^"]+)"[^>]*color="([^"]+)"[^>]*used_g="([\d.]+)"', si):
        used[int(m.group(1))] = {"type": m.group(2), "color": m.group(3), "g": float(m.group(4))}
    a["filaments"] = used

    types = [f["type"] for f in used.values()] or [(a.get("filament_type") or "").split(";")[0]]
    density = DENSITY.get(types[0].upper(), DEFAULT_DENSITY) if types and types[0] else DEFAULT_DENSITY
    grams_per_mm = 3.141592653589793 * (FILAMENT_DIAMETER_MM / 2) ** 2 * density / 1000
    a["grams"] = {k: round(v * grams_per_mm, 1) for k, v in _extrusion_by_feature(g).items()}
    a["changes"] = max(0, len(re.findall(r"^M620 S\d+A", g, re.M)) - 1)

    objs = [o for o in pj.get("bbox_objects", []) if o.get("name") != "wipe_tower"]
    tower = [o for o in pj.get("bbox_objects", []) if o.get("name") == "wipe_tower"]
    if objs:
        xs = [o["bbox"][0] for o in objs] + [o["bbox"][2] for o in objs]
        ys = [o["bbox"][1] for o in objs] + [o["bbox"][3] for o in objs]
        a["extent"] = [min(xs), min(ys), max(xs), max(ys)]
        a["objects"] = [
            (o["name"], round(o["bbox"][2] - o["bbox"][0], 1), round(o["bbox"][3] - o["bbox"][1], 1)) for o in objs
        ]
    a["tower"] = tower[0]["bbox"] if tower else None
    return a


def _extrusion_by_feature(g: str) -> dict[str, float]:
    """Extruded length (mm of filament) per kind: model, purge, prime tower, supports, brim, prime line."""
    feat, flushing, e = "", False, {}
    for line in g.splitlines():
        if line.startswith("; FEATURE:"):
            feat = line[10:].strip()
        elif line.startswith("; FLUSH_START"):  # whole-line markers only: the config header quotes both
            flushing = True
        elif line.startswith("; FLUSH_END"):
            flushing = False
        elif line.startswith(("G1", "G2", "G3")) and " E" in line:
            m = re.search(r" E(-?[\d.]+)", line)
            if not m:
                continue
            kind = (
                "purge" if flushing
                else "prime tower" if feat == "Prime tower"
                else "supports" if "Support" in feat
                else "brim" if ("Brim" in feat or "Skirt" in feat)
                else "prime line" if feat == "Custom"
                else "model"
            )
            e[kind] = e.get(kind, 0.0) + float(m.group(1))
    return e


def duration_seconds(text: str | None) -> int:
    """'3h 42m 59s' or '1d 2h' -> seconds."""
    units = {"d": 86400, "h": 3600, "m": 60, "s": 1}
    return sum(int(n) * units[u] for n, u in re.findall(r"(\d+)\s*([dhms])", text or ""))
