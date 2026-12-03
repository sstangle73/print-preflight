import pytest
from conftest import A1, make_3mf

from print_preflight import checks, gate, reader, state

U = "https://bambuddy.example.test/api/v1"


@pytest.fixture
def files(tmp_path, cfg):
    good = make_3mf(tmp_path / "good.gcode.3mf")
    bad = make_3mf(tmp_path / "bad.gcode.3mf", printer=A1)
    a = reader.analyse(good)
    state.record_pass(cfg, a, checks.run(a, cfg))
    state.record_card(cfg, 69, a["sha256"], "card.txt", [1, 0])
    return {"good": good, "bad": bad, "dir": str(tmp_path)}


def verdict(cfg, command=None, tool="Bash", cwd=None, **ti):
    data = {"tool_name": tool, "tool_input": {"command": command, **ti} if command else ti, "cwd": cwd or "."}
    try:
        gate.evaluate(cfg, data)
    except gate.Blocked as b:
        return str(b)
    return None


def test_uploads(cfg, files):
    assert verdict(cfg, f'curl -s -F "file=@{files["good"]}" "{U}/library/files?folder_id=1"') is None
    assert "hasn't passed" in verdict(cfg, f'curl -s -F "file=@{files["bad"]}" "{U}/library/files?folder_id=1"')
    assert "hasn't passed" in verdict(cfg, f'curl -sF file=@{files["bad"]} {U}/library/files')
    assert verdict(cfg, f'cd {files["dir"]} && curl -s -F "file=@good.gcode.3mf" {U}/library/files') is None
    assert "variable" in verdict(cfg, f'curl -s -F "file=@$F" {U}/library/files')
    assert verdict(cfg, f'curl -s "{U}/library/files?folder_id=1"') is None  # a listing


def test_queue(cfg, files):
    ok = '{"printer_id":1,"library_file_id":69,"ams_mapping":[1,0],"timelapse":true}'
    assert verdict(cfg, f"curl -s -X POST {U}/queue/ -d '{ok}'") is None
    other = ok.replace("69", "68")
    no_timelapse = ok.replace(',"timelapse":true', "")
    assert "no approval card" in verdict(cfg, f"curl -s -XPOST {U}/queue/ -d '{other}'")
    assert "timelapse" in verdict(cfg, f"curl -s -X POST {U}/queue/ -d '{no_timelapse}'")
    cfg["bambuddy"]["require_timelapse"] = False
    assert verdict(cfg, f"curl -s -X POST {U}/queue/ -d '{no_timelapse}'") is None


def test_queue_start(cfg, files, monkeypatch):
    monkeypatch.setattr("print_preflight.bambuddy.queue_item",
                        lambda c, q: {"library_file_id": 69 if q == 25 else 68})
    assert verdict(cfg, f"curl -s -X POST {U}/queue/25/start") is None
    assert "no approval card" in verdict(cfg, f"curl -s -X POST {U}/queue/24/start")
    assert "as a number" in verdict(cfg, f"curl -s -X POST {U}/queue/$Q/start")


def test_direct_print_endpoints_and_case(cfg, files):
    assert "skips the AMS" in verdict(cfg, f"curl -X POST {U}/library/files/69/print")
    assert "skips the AMS" in verdict(cfg, f"curl -X POST {U.upper().replace('/API/V1', '/api/v1')}/archives/3/reprint")


def test_reads_and_unrelated(cfg, files):
    assert verdict(cfg, f"curl -s {U}/printers/1/status") is None
    assert verdict(cfg, f"curl -s -X POST {U}/printers/1/print/stop") is None
    assert verdict(cfg, "git status") is None


def test_scripts_are_read(cfg, files, tmp_path):
    script = tmp_path / "send.py"
    script.write_text(f'import os\nos.system("curl -X POST {U}/library/files/5/print")\n', encoding="utf-8")
    assert "skips the AMS" in verdict(cfg, f"python {script}")


def test_records_are_protected(cfg, files):
    rec = cfg["state_dir"] + "/carded/68.json"
    assert "records" in verdict(cfg, tool="Write", file_path=rec, content="{}")
    assert verdict(cfg, tool="Write", file_path=files["dir"] + "/notes.txt", content="x") is None
    assert "records" in verdict(cfg, f"touch {rec}")
    assert verdict(cfg, f"ls {cfg['state_dir']}/passed") is None


def test_main_fails_closed_only_for_bambuddy_calls(cfg):
    def broken():
        raise RuntimeError("no config")

    assert gate.main(broken, '{"tool_input": {"command": "curl -X POST http://x/api/v1/queue/"}}') == 2
    assert gate.main(broken, '{"tool_input": {"command": "git status"}}') == 0
