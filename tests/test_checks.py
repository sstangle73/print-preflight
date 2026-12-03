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


def test_model_names():
    assert reader.norm_model("Bambu Lab A1 mini") == "A1MINI"
    assert reader.model_token(";===== A1 mini =====") == "A1 mini"
    assert reader.model_token(";=X1C 2025=") == "X1C"
    assert reader.model_token("no model here") is None
