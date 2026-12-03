"""Pass and card records: which exact files passed, and which Bambuddy library files have an approval card."""

from __future__ import annotations

import datetime
import json
import os


def _dir(cfg: dict, kind: str) -> str:
    d = os.path.join(cfg["state_dir"], kind)
    os.makedirs(d, exist_ok=True)
    return d


def _write(path: str, data: dict) -> None:
    data = {**data, "at": datetime.datetime.now().isoformat(timespec="seconds")}
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)


def record_pass(cfg: dict, analysis: dict, results: list) -> str:
    path = os.path.join(_dir(cfg, "passed"), analysis["sha256"] + ".json")
    _write(path, {**analysis, "checks": [[ok, text] for ok, text in results]})
    return path


def forget_pass(cfg: dict, sha: str) -> None:
    path = os.path.join(cfg["state_dir"], "passed", sha + ".json")
    if os.path.exists(path):
        os.remove(path)


def passed(cfg: dict, sha: str) -> dict | None:
    path = os.path.join(cfg["state_dir"], "passed", sha + ".json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def record_card(cfg: dict, library_id: int, sha: str, card_path: str, ams: list[int]) -> None:
    _write(os.path.join(_dir(cfg, "carded"), f"{library_id}.json"),
           {"library_id": library_id, "sha256": sha, "card": card_path, "ams": ams})


def carded(cfg: dict, library_id) -> bool:
    return os.path.exists(os.path.join(cfg["state_dir"], "carded", f"{library_id}.json"))
