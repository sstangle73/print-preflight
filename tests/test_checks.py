from conftest import A1, make_3mf

from print_preflight import checks, reader


def results(path, cfg, **kw):
    return checks.run(reader.analyse(path), cfg, **kw)


def failed(path, cfg, **kw):
    return checks.failed(results(path, cfg, **kw))


def test_good_file_passes(tmp_path, cfg):
    assert failed(make_3mf(tmp_path / "ok.gcode.3mf"), cfg) == []


def test_file_for_another_printer_is_refused(tmp_path, cfg):
    bad = failed(make_3mf(tmp_path / "a1.gcode.3mf", printer=A1), cfg)
    assert any("sliced for the P1S" in t and "A1" in t for t in bad)
    assert any("colour-change moves" in t and "A1" in t for t in bad)


def test_accept_models_widens_the_match(tmp_path, cfg):
    cfg["printer"]["accept_models"] = ["A1"]
    assert failed(make_3mf(tmp_path / "a1.gcode.3mf", printer=A1), cfg) == []


def test_damaged_gcode_is_refused(tmp_path, cfg):
    assert any("md5" in t for t in failed(make_3mf(tmp_path / "t.gcode.3mf", tamper=True), cfg))


def test_wrong_bed_plate_and_nozzle(tmp_path, cfg):
    bad = failed(make_3mf(tmp_path / "b.gcode.3mf", bed=60, bed_type="Textured PEI Plate", nozzle="0.6"), cfg)
    assert any(t.startswith("bed 55") for t in bad)
    assert any("Smooth PEI plate" in t for t in bad)
    assert any("0.4 mm nozzle" in t for t in bad)


def test_unconfigured_filament_is_refused(tmp_path, cfg):
    bad = failed(make_3mf(tmp_path / "p.gcode.3mf", filaments=(("PETG", "#FF8800", 10.0),)), cfg)
    assert any("PETG" in t for t in bad)


def test_mixed_bed_temperatures_are_refused(tmp_path, cfg):
    cfg["bed"]["PETG"] = 70
    bad = failed(make_3mf(tmp_path / "m.gcode.3mf", filaments=(("PLA", "#000000", 5.0), ("PETG", "#FFFFFF", 5.0))),
                 cfg)
    assert any("one bed temperature" in t for t in bad)


def test_purge_limit_and_custom_table(tmp_path, cfg):
    path = make_3mf(tmp_path / "f.gcode.3mf", flush="1")
    assert any("purge" in t for t in failed(path, cfg))
    assert failed(path, cfg, custom_purge=True) == []


def test_purge_not_checked_without_colour_changes(tmp_path, cfg):
    assert failed(make_3mf(tmp_path / "s.gcode.3mf", flush="1", changes=0), cfg) == []


def test_multi_plate_needs_a_choice(tmp_path, cfg):
    path = make_3mf(tmp_path / "two.gcode.3mf", plates=(1, 2))
    assert any("one plate chosen" in t for t in checks.failed(checks.run(reader.analyse(path), cfg)))
    assert checks.failed(checks.run(reader.analyse(path, 2), cfg)) == []


def test_warnings_do_not_fail(tmp_path, cfg):
    res = results(make_3mf(tmp_path / "w.gcode.3mf", brim=True, supports=True, bbox=(10, 10, 30, 30),
                           tower=(0, 0, 5, 5)), cfg)
    warns = [t for ok, t in res if ok is None]
    assert any("brim" in t and "the tester" in t for t in warns)
    assert any("supports" in t for t in warns)
    assert any("centre" in t for t in warns)
    assert any("prime tower" in t for t in warns)
    assert checks.failed(res) == []


def test_reader_facts(tmp_path):
    a = reader.analyse(make_3mf(tmp_path / "r.gcode.3mf"))
    assert a["total_seconds"] == 3723
    assert a["changes"] == 2
    assert a["bed_temps"] == [0, 55]
    assert a["change_gcode_model"] == "P1S"
    assert set(a["grams"]) >= {"model", "purge", "prime tower", "prime line"}
    assert a["grams"]["purge"] > 0


def test_reload_after_cut_is_not_counted(tmp_path):
    a = reader.analyse(make_3mf(tmp_path / "r.gcode.3mf", changes=2))
    per_mm = 3.141592653589793 * 0.875 ** 2 * 1.26 / 1000
    # prime tower: 2 changes x 20 mm; the 18 mm reloads are left out
    assert abs(a["grams"]["prime tower"] - round(40 * per_mm, 1)) < 0.05
    assert abs(a["grams"]["purge"] - round(100 * per_mm, 1)) < 0.05
    assert set(a["grams_by_slot"]) == {1, 2}


def test_extrusion_rules():
    g = """
M620 S0A
G1 E5
; FEATURE: Outer wall
M82
G92 E0
G1 X1 E10
G1 X2 E15
G1 E14
M83
; FEATURE: Support interface
G1 E3
; FEATURE: Wipe tower
G1 E2
; NOZZLE_CHANGE_START
G1 E4
; NOZZLE_CHANGE_END
; VFLUSH_START
;VG1 E7
; VFLUSH_END
G1 E1 ; inline comment E99
M620 S255
G1 E50
""".splitlines()
    out = reader.extrusion_by_slot(g)
    assert out == {0: {"prime line": 5, "model": 14, "supports": 3, "prime tower": 3, "purge": 11}}


def test_model_names():
    assert reader.norm_model("Bambu Lab A1 mini") == "A1MINI"
    assert reader.model_token(";===== A1 mini =====") == "A1 mini"
    assert reader.model_token(";=X1C 2025=") == "X1C"
    assert reader.model_token("no model here") is None
