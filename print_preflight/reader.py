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

DEFAULT_DENSITY = 1.24  # g/cm³, when the file doesn't say
DEFAULT_DIAMETER = 1.75  # mm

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

    a["grams_by_slot"] = grams_by_slot(g)
    a["grams"] = {k: round(sum(slot.get(k, 0.0) for slot in a["grams_by_slot"].values()), 1) for k in KINDS}
    a["grams"] = {k: v for k, v in a["grams"].items() if v}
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


# Where a length of filament goes. "model" ends up in the part; the rest doesn't.
KINDS = ("model", "purge", "prime tower", "supports", "brim", "prime line")

# `; FEATURE:` names (lower case) that aren't the part. Bambu Studio and OrcaSlicer write the same names;
# "wipe tower" is the PrusaSlicer family's. A raft is support under the part.
FEATURE_KIND = {
    "support": "supports", "support interface": "supports", "support transition": "supports", "raft": "supports",
    "brim": "brim", "skirt": "brim",
    "prime tower": "prime tower", "wipe tower": "prime tower",
    "custom": "prime line",
}
_E = re.compile(r"(?:^|\s)E(-?\d*\.?\d+)", re.I)


def extrusion_by_slot(lines) -> dict[int, dict[str, float]]:
    """Net filament fed (mm) per AMS slot (0-based) and kind, walking the G-code once.

    - The slot loaded is the last `M620 S<n>` (S255 unloads).
    - E is relative unless `M82` switched it to absolute; `G92 E` moves the origin without feeding.
    - Between `; FLUSH_START` and `; FLUSH_END`, and `; NOZZLE_CHANGE_START`/`_END` (dual-nozzle printers),
      the filament is purge, whatever feature it sits in.
    - `;VG1 E..` lines between `; VFLUSH_START` and `; VFLUSH_END` are a flush the firmware runs itself; they
      count as purge although they're comments.
    - Between `M628 S1` and `M629` the printer feeds back what the filament cut pulled out, so it isn't counted.
    - Before the first `; FEATURE:`, and in `; FEATURE: Custom`, it's the prime line.
    """
    slot: int | None = None
    relative, pos = True, 0.0
    feature: str | None = None
    flush = nozzle = vflush = reload = False
    out: dict[int, dict[str, float]] = {}

    def add(mm: float, kind: str) -> None:
        if slot is not None:
            d = out.setdefault(slot, {})
            d[kind] = d.get(kind, 0.0) + mm

    def kind_now() -> str:
        if flush or nozzle:
            return "purge"
        if feature is None:
            return "prime line"
        return FEATURE_KIND.get(feature, "model")

    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if line[0] == ";":
            if line.startswith("; FEATURE:"):
                feature = line[10:].strip().lower()
            elif line.startswith("; FLUSH_START"):
                flush = True
            elif line.startswith("; FLUSH_END"):
                flush = False
            elif line.startswith("; NOZZLE_CHANGE_START"):
                nozzle = True
            elif line.startswith("; NOZZLE_CHANGE_END"):
                nozzle = False
            elif line.startswith("; VFLUSH_START"):
                vflush = True
            elif line.startswith("; VFLUSH_END"):
                vflush = False
            elif vflush and line.startswith(";VG1 "):
                m = _E.search(line[4:])
                if m:
                    add(float(m.group(1)), "purge")
            continue
        words = line.split(";", 1)[0].split()
        if not words:
            continue
        cmd = words[0].upper()
        if cmd == "M620":
            for w in words[1:]:
                if w[:1].upper() == "S":
                    if w[1:] == "255":
                        slot = None
                    elif (m := re.match(r"\d+", w[1:])):
                        slot = int(m.group(0))
        elif cmd == "M628":
            reload = "S1" in (w.upper() for w in words[1:])
        elif cmd == "M629":
            reload = False
        elif cmd in ("M82", "M83"):
            relative = cmd == "M83"
        elif cmd in ("G0", "G1", "G2", "G3", "G92"):
            for w in words[1:]:
                if w[:1].upper() != "E":
                    continue
                try:
                    e = float(w[1:])
                except ValueError:
                    continue
                if cmd == "G92":
                    pos = e
                    continue
                delta = e if relative else e - pos
                pos = pos + e if relative else e
                if not reload:
                    add(delta, kind_now())
    return out


def _per_filament(g: str, key: str, default: float) -> list[float]:
    vals = []
    for v in re.split(r"[,;]", _header(g, key) or ""):
        try:
            vals.append(float(v))
        except ValueError:
            continue
    return vals or [default]


def grams_by_slot(g: str) -> dict[int, dict[str, float]]:
    """Grams per slot (1-based) and kind, with each filament's own diameter and density from the file.
    A kind never reads below zero (a part can end on a retraction it never fed)."""
    dens = _per_filament(g, "filament_density", DEFAULT_DENSITY)
    dias = _per_filament(g, "filament_diameter", DEFAULT_DIAMETER)
    out = {}
    for slot, kinds in sorted(extrusion_by_slot(g.splitlines()).items()):
        d = dens[slot] if slot < len(dens) and dens[slot] > 0 else dens[0]
        dia = dias[slot] if slot < len(dias) and dias[slot] > 0 else dias[0]
        per_mm = 3.141592653589793 * (dia / 2) ** 2 * d / 1000
        out[slot + 1] = {k: round(max(mm * per_mm, 0.0), 2) for k, mm in kinds.items()}
    return out


def duration_seconds(text: str | None) -> int:
    """'3h 42m 59s' or '1d 2h' -> seconds."""
    units = {"d": 86400, "h": 3600, "m": 60, "s": 1}
    return sum(int(n) * units[u] for n, u in re.findall(r"(\d+)\s*([dhms])", text or ""))
