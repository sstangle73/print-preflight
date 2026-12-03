"""The approval card: what a person reads before saying "start". Plain text, so it reads the same on a phone."""

from __future__ import annotations

import colorsys
import datetime

from .checks import mark

# Colour names carry a shape too, so the card never relies on colour alone (colour-blind readers).
HUES = ((15, "▲", "red"), (45, "●", "orange"), (70, "★", "yellow"), (170, "✚", "green"),
        (260, "◆", "blue"), (300, "⬟", "purple"), (345, "♥", "pink"), (361, "▲", "red"))
ORDER = ("model", "purge", "prime tower", "supports", "brim", "prime line")


def glyph(hexcol: str) -> tuple[str, str]:
    c = (hexcol.lstrip("#") + "000000")[:6]
    r, g, b = (int(c[i:i + 2], 16) / 255 for i in (0, 2, 4))
    h, lum, s = colorsys.rgb_to_hls(r, g, b)
    if lum > 0.85:
        return "▢", "white"
    if lum < 0.15:
        return "■", "black"
    if s < 0.15:
        return "◇", "grey"
    deg = h * 360
    return next((gl, name) for top, gl, name in HUES if deg < top)


def slot_name(tray: int) -> str:
    """0 -> A1, 3 -> A4, 4 -> B1; 254/255 -> external spool."""
    if tray >= 254:
        return "external spool"
    return f"{'ABCDEFGH'[tray // 4]}{tray % 4 + 1}"


def clock(dt: datetime.datetime) -> str:
    return dt.strftime("%I:%M %p").lstrip("0")


def hm(sec: int) -> str:
    h, m = divmod(round(sec / 60), 60)
    return f"{h} h {m} m" if h else f"{m} m"


def build(a: dict, cfg: dict, title: str, *, ams: list[int] | None = None, start: datetime.datetime | None = None,
          link: str | None = None, trays: dict | None = None, notes: str | None = None,
          library_id: int | None = None) -> tuple[list[str], str]:
    """Card lines and a one-line caption."""
    trays = trays or {}
    start = start or datetime.datetime.now()
    eta = start + datetime.timedelta(seconds=a.get("total_seconds") or 0)
    t = hm(a.get("total_seconds") or 0)

    g = a.get("grams", {})
    total_g = round(sum(g.values()), 1)
    split = ", ".join(f"{k} {g.get(k, 0)}" for k in ORDER if g.get(k) or k in ("model", "purge", "prime tower"))

    cols = []
    for fid, f in sorted(a.get("filaments", {}).items(), key=lambda kv: int(kv[0])):
        idx = int(fid) - 1
        tray = ams[idx] if ams and idx < len(ams) else None
        colour = (trays.get(tray, {}).get("tray_color") if tray is not None else None) or f["color"]
        gl, name = glyph(colour)
        where = slot_name(tray) if tray is not None else ("unmapped!" if ams else f"filament {fid}")
        cols.append(f"{gl} {name} {f['type']} {where} {f['g']:.1f} g")

    ext, height = a.get("extent"), float(a.get("max_z_height") or 0)
    if ext:
        w, d = ext[2] - ext[0], ext[3] - ext[1]
        size = f"{w:.0f} x {d:.0f} x {height:.0f} mm ({w / 25.4:.1f} x {d / 25.4:.1f} x {height / 25.4:.1f} in)"
    else:
        size = "?"
    objs = a.get("objects", [])
    if len(objs) > 1:
        each = ", ".join(sorted({f"{w:.0f} x {d:.0f}" for _, w, d in objs}))
        size_line = (f"Size: {size}, the whole layout of {len(objs)} parts "
                     f"(each takes about {each} mm of plate as placed, {height:.0f} mm tall)")
    else:
        size_line = f"Size: {size}"

    brim_kind = str(a.get("brim_type")).replace("_", " ")
    bed = ", ".join(str(x) for x in a.get("bed_temps", []) if x) or "?"
    plate = cfg["plate"].get("label") or a.get("curr_bed_type")
    lines = [title]
    if link:
        lines.append(f"Preview: {link}")
    lines += ["", f"Pre-flight for {cfg['printer']['name']}, read from the sliced file itself:"]
    lines += [f"  {mark(ok)} {text}" for ok, text in a.get("checks", [])]
    lines += [
        "",
        size_line,
        f"Time: {t}, done about {clock(eta)} if started at {clock(start)}",
        f"Total about {total_g} g: {split}",
        "  Supports: " + (f"yes, {g['supports']} g" if g.get("supports") else "none"),
        "  Brim: " + (f"YES, {g['brim']} g ({brim_kind})" if g.get("brim") else "none"),
        f"Colour changes: {a.get('changes', 0)}",
        f"Colours: {'; '.join(cols) or '?'}",
        f"Bed {bed} °C, {plate}, {a.get('layer_height')} mm layers.",
    ]
    footer = (cfg.get("card") or {}).get("footer")
    if footer:
        lines[-1] += " " + footer
    lines.append(f"File sha256 {a['sha256'][:12]}…" + (f", library {library_id}" if library_id is not None else ""))
    if notes:
        lines += ["", notes]

    caption = " · ".join(x for x in (
        f"{title}: {link}" if link else title,
        f"{size}{' layout' if len(objs) > 1 else ''}",
        f"{t}, done about {clock(eta)}",
        f"{total_g} g ({split})",
        f"{a.get('changes', 0)} colour changes",
        "; ".join(cols),
        "pre-flight passed",
    ) if x)
    return lines, caption
