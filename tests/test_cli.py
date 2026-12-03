from conftest import A1, make_3mf

from print_preflight import card, cli, reader, state


def test_check_records_pass_and_card_needs_it(tmp_path, cfg_path, cfg, capsys):
    good = make_3mf(tmp_path / "good.gcode.3mf")
    bad = make_3mf(tmp_path / "bad.gcode.3mf", printer=A1)

    assert cli.main(["--config", cfg_path, "card", bad, "--title", "x"]) == 1
    assert cli.main(["--config", cfg_path, "check", bad]) == 1
    assert "PREFLIGHT FAIL" in capsys.readouterr().out
    assert state.passed(cfg, reader.sha256(bad)) is None

    assert cli.main(["--config", cfg_path, "check", good]) == 0
    assert state.passed(cfg, reader.sha256(good))

    out = tmp_path / "card.txt"
    assert cli.main(["--config", cfg_path, "card", good, "--title", "Test part", "--ams", "1,0",
                     "--start", "18:32", "--out", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert "Pre-flight for Test P1S" in text
    assert "done about 7:34 PM if started at 6:32 PM" in text
    assert "■ black PLA A2" in text and "▢ white PLA A1" in text
    assert "Timelapse on." in text
    assert "CAPTION: Test part" in capsys.readouterr().out


def test_a_pass_is_forgotten_when_the_file_later_fails(tmp_path, cfg_path, cfg):
    path = make_3mf(tmp_path / "f.gcode.3mf")
    assert cli.main(["--config", cfg_path, "check", path]) == 0
    cfg["printer"]["model"] = "X1C"
    cfg_file = tmp_path / "config.toml"
    cfg_file.write_text(cfg_file.read_text(encoding="utf-8").replace('model = "P1S"', 'model = "X1C"'),
                        encoding="utf-8")
    assert cli.main(["--config", cfg_path, "check", path]) == 1
    assert state.passed(cfg, reader.sha256(path)) is None


def test_card_refuses_a_different_library_file(tmp_path, cfg_path, monkeypatch):
    path = make_3mf(tmp_path / "g.gcode.3mf")
    assert cli.main(["--config", cfg_path, "check", path]) == 0
    monkeypatch.setattr("print_preflight.bambuddy.library_hash", lambda cfg, i: "f" * 64)
    assert cli.main(["--config", cfg_path, "card", path, "--title", "x", "--library-id", "7"]) == 1


def test_card_with_bambuddy_records_the_library_id(tmp_path, cfg_path, cfg, monkeypatch):
    path = make_3mf(tmp_path / "h.gcode.3mf")
    assert cli.main(["--config", cfg_path, "check", path]) == 0
    monkeypatch.setattr("print_preflight.bambuddy.library_hash", lambda c, i: reader.sha256(path))
    monkeypatch.setattr("print_preflight.bambuddy.ams_trays", lambda c: {1: {"tray_color": "FF8000FF"}})
    assert cli.main(["--config", cfg_path, "card", path, "--title", "x", "--library-id", "7", "--ams", "1,0"]) == 0
    assert state.carded(cfg, 7)


def test_init_writes_a_loadable_example(tmp_path):
    path = tmp_path / "new" / "config.toml"
    assert cli.main(["--config", str(path), "init"]) == 0
    assert cli.main(["--config", str(path), "init"]) == 1
    from print_preflight import config

    assert config.load(str(path))["printer"]["model"] == "P1S"


def test_glyphs_pair_colour_with_shape():
    assert card.glyph("#000000") == ("■", "black")
    assert card.glyph("#FFFFFF") == ("▢", "white")
    assert card.glyph("#FF8000") == ("●", "orange")
    assert card.glyph("#0050FF")[1] == "blue"
    assert card.slot_name(0) == "A1" and card.slot_name(5) == "B2" and card.slot_name(254) == "external spool"
