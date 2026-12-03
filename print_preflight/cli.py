"""print-preflight: check a sliced Bambu .gcode.3mf against your printer before it's sent, and write the card a
person approves it from.

  print-preflight init                      write an example config to ~/.print-preflight/config.toml
  print-preflight check FILE [--plate N] [--custom-purge]
  print-preflight card FILE --title TEXT [--library-id N] [--ams 1,0,0] [--start HH:MM] [--notes TEXT] [--out PATH]
  print-preflight gate                      Claude Code PreToolUse hook (reads the hook JSON on stdin)

Exit codes: 0 passed / written / allowed, 1 refused, 2 blocked by the gate or a usage error.
"""

from __future__ import annotations

import argparse
import datetime
import os
import sys

from . import __version__, bambuddy, card, checks, config, gate, reader, state


def _out(text: str = "") -> None:
    sys.stdout.write(text + "\n")


def cmd_init(args) -> int:
    path = config.config_path(args.config)
    if os.path.exists(path):
        _out(f"{path} already exists; not touching it.")
        return 1
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(config.EXAMPLE)
    _out(f"Wrote {path}. Set [printer] model and the rest to match your printer.")
    return 0


def cmd_check(args, cfg) -> int:
    a = reader.analyse(args.file, args.plate)
    res = checks.run(a, cfg, custom_purge=args.custom_purge)
    for ok, text in res:
        _out(f"  {checks.mark(ok)} {text}")
    bad = checks.failed(res)
    if bad:
        state.forget_pass(cfg, a["sha256"])
        _out(f"PREFLIGHT FAIL: {len(bad)} check(s) failed. Don't send this file to {cfg['printer']['name']}.")
        return 1
    state.record_pass(cfg, a, res)
    _out(f"PREFLIGHT PASS: {os.path.basename(args.file)} (sha256 {a['sha256'][:12]}…) recorded.")
    return 0


def cmd_card(args, cfg) -> int:
    sha = reader.sha256(args.file)
    a = state.passed(cfg, sha)
    if not a:
        _out("NO CARD: this exact file hasn't passed `print-preflight check`. Run that first.")
        return 1
    link, trays = None, {}
    if args.library_id is not None:
        if not cfg["bambuddy"].get("url"):
            _out("NO CARD: --library-id needs [bambuddy] url in the config.")
            return 2
        lib_hash = bambuddy.library_hash(cfg, args.library_id)
        if lib_hash != sha:
            _out(f"NO CARD: Bambuddy library file {args.library_id} isn't this file "
                 f"({str(lib_hash)[:12]}… there, {sha[:12]}… here).")
            return 1
        link = bambuddy.viewer_link(cfg, args.library_id)
        trays = bambuddy.ams_trays(cfg)
    ams = [int(x) for x in args.ams.split(",")] if args.ams else None
    start = datetime.datetime.now() + datetime.timedelta(minutes=2)
    if args.start:
        hh, mm = map(int, args.start.split(":"))
        start = start.replace(hour=hh, minute=mm, second=0, microsecond=0)
    lines, caption = card.build(a, cfg, args.title, ams=ams, start=start, link=link, trays=trays,
                                notes=args.notes, library_id=args.library_id)
    out = args.out or os.path.splitext(os.path.abspath(args.file))[0].removesuffix(".gcode") + "_card.txt"
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    if args.library_id is not None:
        state.record_card(cfg, args.library_id, sha, out, ams or [])
    _out(f"CARD: {out}")
    _out(f"CAPTION: {caption}")
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(prog="print-preflight", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=f"print-preflight {__version__}")
    p.add_argument("--config", help=f"config file (default ${config.ENV} or ~/.print-preflight/config.toml)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="write an example config")
    c = sub.add_parser("check", help="check a sliced file")
    c.add_argument("file")
    c.add_argument("--plate", type=int)
    c.add_argument("--custom-purge", action="store_true",
                   help="the flush table was set by hand for the loaded colours, so don't hold it to max_multiplier")
    k = sub.add_parser("card", help="write the approval card for a file that passed")
    k.add_argument("file")
    k.add_argument("--title", required=True)
    k.add_argument("--library-id", type=int, help="Bambuddy library file id: verified against this file")
    k.add_argument("--ams", help="AMS tray per filament in the file, e.g. 1,0,0 (0 = A1, 4 = B1)")
    k.add_argument("--start", help="planned start time, HH:MM (24 h)")
    k.add_argument("--notes")
    k.add_argument("--out")
    sub.add_parser("gate", help="Claude Code PreToolUse hook")
    args = p.parse_args(argv)

    if args.cmd == "init":
        return cmd_init(args)
    if args.cmd == "gate":
        return gate.main(lambda: config.load(args.config), sys.stdin.read())
    try:
        cfg = config.load(args.config)
    except config.ConfigError as e:
        sys.stderr.write(f"print-preflight: {e}\n")
        return 2
    return cmd_check(args, cfg) if args.cmd == "check" else cmd_card(args, cfg)


if __name__ == "__main__":
    sys.exit(main())
