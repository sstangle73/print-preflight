"""Hold one plate of a sliced file to the configured printer.

Each result is (ok, text): ok is True (passed), False (refused) or None (a warning someone should look at).
"""

from __future__ import annotations

from .reader import norm_model

PASS, FAIL, WARN = True, False, None


def mark(ok: bool | None) -> str:
    return {PASS: "✓", FAIL: "✗", WARN: "!"}[ok]


def run(a: dict, cfg: dict, custom_purge: bool = False) -> list[tuple[bool | None, str]]:
    res: list[tuple[bool | None, str]] = []

    def add(ok: bool | None, text: str) -> None:
        res.append((ok, text))

    p = cfg["printer"]
    if a.get("plate") not in a.get("plates", []):
        add(FAIL, f"one plate chosen (the file has plates {a.get('plates')}; pass --plate)")
        return res

    add(bool(a.get("md5_ok")), "G-code intact (its md5 matches)")

    want = norm_model(p["model"])
    accept = {want} | {norm_model(m) for m in p.get("accept_models") or []}
    file_model = norm_model(a.get("printer_model"))
    nozzle = f"{float(p['nozzle']):g}"
    settings = a.get("printer_settings_id") or ""
    add(
        file_model in accept,
        f"sliced for the {p['model']} (file says {settings or a.get('printer_model') or 'nothing'})",
    )

    cg = a.get("change_gcode_model")
    if a.get("changes", 0) > 0 or cg:
        if cg is None:
            add(WARN, "colour-change code names no printer model, so it can't be checked")
        else:
            add(norm_model(cg) in accept, f"colour-change moves are the {p['model']}'s (they say {cg})")

    file_nozzle = (a.get("nozzle_diameter") or "").split(",")[0].strip()
    add(_num_eq(file_nozzle, nozzle), f"{nozzle} mm nozzle (file says {file_nozzle or '?'})")

    plate = cfg["plate"]
    if plate.get("type"):
        label = plate.get("label") or plate["type"]
        add(a.get("curr_bed_type") == plate["type"], f"{label} plate (file says {a.get('curr_bed_type')})")

    types = sorted({f["type"] for f in a.get("filaments", {}).values()})
    bed = {k.upper(): int(v) for k, v in (cfg.get("bed") or {}).items()}
    if bed:
        unknown = [t for t in types if t.upper() not in bed]
        add(not unknown, f"filament {', '.join(types) or '?'} is set up here"
            + (f" (no bed temperature configured for {', '.join(unknown)})" if unknown else ""))
        wanted = sorted({bed[t.upper()] for t in types if t.upper() in bed})
        temps = sorted({t for t in a.get("bed_temps", []) if t > 0})
        if len(wanted) == 1:
            add(bool(temps) and all(t == wanted[0] for t in temps),
                f"bed {wanted[0]} °C (file sets {', '.join(map(str, temps)) or 'none'})")
        elif len(wanted) > 1:
            add(FAIL, f"one bed temperature for {', '.join(types)} (they need {', '.join(map(str, wanted))} °C)")

    max_mult = (cfg.get("purge") or {}).get("max_multiplier")
    if max_mult is not None and a.get("changes", 0) > 0:
        fm = [x.strip() for x in (a.get("flush_multiplier") or "").split(",") if x.strip()]
        fmv = float(fm[0]) if fm else 1.0
        pct = f"{float(max_mult) * 100:.0f} %"
        if fmv <= float(max_mult):
            add(PASS, f"purge at most {pct} (file purges at {fmv * 100:.0f} %)")
        elif custom_purge:
            add(PASS, f"purge at most {pct} (own purge table for the loaded colours, declared with --custom-purge)")
        else:
            add(FAIL, f"purge at most {pct} (file purges at {fmv * 100:.0f} %)")

    g = a.get("grams", {})
    warn = cfg.get("warn") or {}
    who = (cfg.get("card") or {}).get("approver", "the approver")
    if warn.get("brim", True) and g.get("brim"):
        add(WARN, f"brim in the file ({g['brim']} g, {str(a.get('brim_type')).replace('_', ' ')}): flag it to {who}")
    if warn.get("supports", True) and g.get("supports"):
        add(WARN, f"supports in the file ({g['supports']} g)")

    if "extent" in a:
        cx, cy = (a["extent"][0] + a["extent"][2]) / 2, (a["extent"][1] + a["extent"][3]) / 2
        (ox, oy), tol = plate.get("centre", [128, 128]), plate.get("centre_tolerance", 60)
        near = abs(cx - ox) <= tol and abs(cy - oy) <= tol
        add(PASS if near else WARN, f"parts near the plate centre ({cx:.0f}, {cy:.0f} mm; centre is {ox}, {oy})")
        if warn.get("tower_behind_parts") and a.get("tower"):
            t = a["tower"]
            tx, ty = (t[0] + t[2]) / 2, (t[1] + t[3]) / 2
            add(PASS if (tx > cx or ty > cy) else WARN,
                f"prime tower behind or right of the parts (at {tx:.0f}, {ty:.0f} mm)")
    return res


def _num_eq(a: str, b: str) -> bool:
    try:
        return abs(float(a) - float(b)) < 1e-6
    except ValueError:
        return False


def failed(res: list[tuple[bool | None, str]]) -> list[str]:
    return [t for ok, t in res if ok is FAIL]
