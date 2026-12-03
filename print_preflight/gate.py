"""Claude Code PreToolUse hook: stop an AI agent sending an unchecked file to the printer through Bambuddy.

Reads the hook's JSON on stdin. Exit 0 lets the tool call run; exit 2 blocks it and the reason on stderr goes back
to the agent. A Bash or PowerShell command that talks to the configured Bambuddy is blocked when it would:
  * upload a file to the library that hasn't passed `print-preflight check` (matched by the file's SHA-256);
  * create a queue item for a library file with no approval card from `print-preflight card`, or without
    timelapse when `require_timelapse` is set;
  * start a queue item whose library file has no card;
  * use the direct-print endpoints (/library/files/N/print, /archives/N/reprint), which skip the AMS mapping.
Anything it can't resolve (a path or id in a variable) is blocked too: the fix is to write the command plainly.
Scripts named on the command line (.py/.sh/.ps1) are read and checked the same way. Write/Edit tool calls into the
records folder are refused, so a record can only come from the checks.

This is a guard against mistakes, not a security boundary: a determined agent running as you can get around any
text check. Keep the person's "start" as the real approval.
"""

from __future__ import annotations

import json
import os
import re
import sys
from urllib.parse import urlparse

from . import bambuddy, state
from .reader import sha256

POSTY = re.compile(
    r"(\bPOST\b|(?<![\w-])-[a-zA-Z]*X\s*['\"]?(POST|PUT|PATCH)|--request[\s=]*['\"]?(POST|PUT|PATCH)|"
    r"(?<![\w-])-[a-zA-Z]*T|--upload-file|(?<![\w-])-[a-zA-Z]*[Fd]|--form|--data|--json|--post-|file=@|"
    r"library_file_id|requests\.post|method\s*=\s*['\"]POST|-Method\s+Post|Invoke-RestMethod|Invoke-WebRequest|"
    r"\.post\(|urlopen\(.*data)",
    re.I,
)
WRITERS = re.compile(r"(>|\b(cp|mv|touch|tee|New-Item|Set-Content|Out-File|Copy-Item|Move-Item|rm|del)\b|open\()")


class Blocked(Exception):
    pass


def block(msg: str):
    raise Blocked(msg)


def _win(path: str) -> str:
    """Git Bash /c/Users/... -> C:/Users/... on Windows; expand ~."""
    path = os.path.expanduser(path)
    m = re.match(r"^/([a-zA-Z])/(.*)$", path)
    if m and os.name == "nt":
        path = f"{m.group(1).upper()}:/{m.group(2)}"
    return path


def _resolve(path: str, base: str) -> str:
    path = _win(path.strip("'\""))
    return os.path.normpath(path if os.path.isabs(path) else os.path.join(base, path))


def _cwd_at(cmd: str, pos: int, cwd: str) -> str:
    """Follow `cd DIR` steps that come before position pos in the command."""
    for m in re.finditer(r"(?:^|[;&|(]\s*)(?:cd|Set-Location|pushd)\s+(\"[^\"]+\"|'[^']+'|[^\s;&|)]+)", cmd):
        if m.start() >= pos:
            break
        cwd = _resolve(m.group(1), cwd)
    return cwd


def _host_pattern(cfg: dict) -> re.Pattern:
    host = urlparse(cfg["bambuddy"]["url"]).hostname or ""
    names = {host}
    first = host.split(".")[0]
    if re.fullmatch(r"[\w-]{4,}", first) and not first.isdigit() and first != host:
        names.add(first)  # the first label too, which catches a host built up from pieces
    return re.compile("|".join(re.escape(x) for x in names if x), re.I)


def _scripts(cmd: str, cwd: str) -> list[tuple[str, str]]:
    found = []
    for m in re.finditer(r"(\"[^\"]+\.(?:py|sh|ps1)\"|'[^']+\.(?:py|sh|ps1)'|[^\s;&|<>\"']+\.(?:py|sh|ps1))\b", cmd):
        p = _resolve(m.group(1), _cwd_at(cmd, m.start(), cwd))
        if os.path.dirname(os.path.abspath(__file__)) in p:
            continue  # this package itself
        try:
            if os.path.isfile(p) and os.path.getsize(p) < 2_000_000:
                with open(p, encoding="utf-8", errors="replace") as f:
                    found.append((p, f.read()))
        except OSError:
            pass
    return found


def check_text(cfg: dict, text: str, cmd: str, cwd: str, where: str) -> None:
    m = re.search(r"/library/files/[^/\s'\"]+/print\b|/archives/[^/\s'\"]+/reprint\b", text)
    if m:
        block(f"{where}: {m.group(0)} prints directly and skips the AMS mapping. Queue it instead "
              f"(POST /queue/ with ams_mapping) after `print-preflight card`.")

    if re.search(r"/library/files(?![/\w])", text) and POSTY.search(text):
        files = list(re.finditer(r"file=@(\"[^\"]+\"|'[^']+'|[^\s;'\"]+)", text))
        if not files:
            block(f"{where}: an upload to the Bambuddy library, but the file can't be seen. Use curl -F "
                  f"\"file=@<literal path>\" so it can be matched to a passed check.")
        for f in files:
            raw = f.group(1).strip("'\"").split(";")[0]
            if "$" in raw or "%" in raw:
                block(f"{where}: upload path {raw!r} uses a variable; write the path out.")
            base = _cwd_at(cmd, cmd.find(f.group(0)), cwd) if f.group(0) in cmd else cwd
            p = _resolve(raw, base)
            if not os.path.isfile(p):
                block(f"{where}: upload file {p} not found, so it can't be checked.")
            digest = sha256(p)
            if not state.passed(cfg, digest):
                block(f"{where}: {os.path.basename(p)} (sha256 {digest[:12]}…) hasn't passed pre-flight. Run\n"
                      f"  print-preflight check \"{p}\"\nand fix what it reports before uploading.")

    if re.search(r"/queue/?(?=[\s'\"?]|$)", text) and POSTY.search(text):
        ids = re.findall(r"library_file_id['\"]?\s*[:=]\s*(\d+)", text)
        if not ids:
            block(f"{where}: creating a queue item, but library_file_id can't be read; write it as a literal.")
        for i in ids:
            if not state.carded(cfg, i):
                block(f"{where}: library file {i} has no approval card. Run print-preflight check, then "
                      f"print-preflight card --library-id {i}, and get a person's start before queueing.")
        if cfg["bambuddy"].get("require_timelapse", True) and not re.search(
                r"timelapse['\"]?\s*[:=]\s*(true|True|\$true)", text):
            block(f"{where}: queue item without \"timelapse\": true (require_timelapse is on).")

    for m in re.finditer(r"/queue/([^/\s'\"]+)/start\b", text):
        qid = m.group(1)
        if not qid.isdigit():
            block(f"{where}: starting queue item {qid!r}; write the queue id as a number.")
        try:
            item = bambuddy.queue_item(cfg, int(qid))
        except Exception as e:  # noqa: BLE001
            block(f"{where}: can't read queue item {qid} to check its card ({e.__class__.__name__}).")
        lib = item.get("library_file_id")
        if lib is None or not state.carded(cfg, lib):
            block(f"{where}: queue item {qid} is library file {lib}, which has no approval card.")


def evaluate(cfg: dict, data: dict) -> None:
    """Raise Blocked if this tool call should not run."""
    ti = data.get("tool_input") or {}
    records = os.path.normcase(os.path.abspath(cfg["state_dir"]))
    if data.get("tool_name") in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        target = ti.get("file_path") or ti.get("notebook_path") or ""
        if target and os.path.normcase(os.path.abspath(_win(target))).startswith(records):
            block("the pre-flight records are written only by print-preflight; fix the file and re-run the check.")
        return
    cmd = ti.get("command") or ""
    cwd = _win(data.get("cwd") or os.getcwd())
    state_name = os.path.basename(cfg["state_dir"].rstrip("/\\"))
    if re.search(re.escape(state_name) + r"[/\\](passed|carded)", cmd, re.I) and WRITERS.search(cmd):
        block("the pre-flight records are written only by print-preflight; fix the file and re-run the check.")
    if not cfg["bambuddy"].get("url"):
        return
    hit = _host_pattern(cfg)
    scripts = [s for s in _scripts(cmd, cwd) if hit.search(s[1])]
    if hit.search(cmd):
        check_text(cfg, cmd, cmd, cwd, "command")
    for path, text in scripts:
        check_text(cfg, text, "", os.path.dirname(path), os.path.basename(path))


def main(cfg_loader, raw: str) -> int:
    try:
        data = json.loads(raw)
        cfg = cfg_loader()
        evaluate(cfg, data)
    except Blocked as b:
        sys.stderr.write(f"PRINT PREFLIGHT GATE: {b}\n")
        return 2
    except Exception as e:  # noqa: BLE001
        sys.stderr.write(f"PRINT PREFLIGHT GATE: internal error {e.__class__.__name__}: {e}\n")
        # Fail closed only when the call looks like it reaches Bambuddy.
        return 2 if re.search(r"/library/files|/queue/|/archives/|bambuddy", raw, re.I) else 0
    return 0
