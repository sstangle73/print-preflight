# print-preflight

Check a sliced Bambu .gcode.3mf against your printer before it's sent, and write the card a person approves it from.

A file you download from a model site can be sliced for a different printer. Change the plate, the colours and the temperature, re-slice, and it can still carry another printer's moves. On a P1S, a file sliced for an A1 drove the toolhead into the corner at its first colour change, ground the filament in the AMS and purged onto the plate. Nothing on the way to the printer said so. print-preflight reads what the sliced file says about itself and refuses it when it doesn't match your printer.

```text
$ print-preflight check Whale_shark.gcode.3mf
  ✓ G-code intact (its md5 matches)
  ✗ sliced for the P1S (file says Bambu Lab A1 0.4 nozzle)
  ✗ colour-change moves are the P1S's (they say A1)
  ✓ 0.4 mm nozzle (file says 0.4)
  ✓ Smooth PEI plate (file says High Temp Plate)
  ✓ filament PLA is set up here
  ✓ bed 55 °C (file sets 55)
  ✗ purge at most 40 % (file purges at 100 %)
  ! brim in the file (0.2 g, brim ears): flag it to the approver
  ✓ parts near the plate centre (125, 121 mm; centre is 128, 128)
PREFLIGHT FAIL: 3 check(s) failed. Don't send this file to my P1S.
```

## What it checks

From the sliced G-code and its metadata, never from file names:

| Check | Refuses when |
|---|---|
| G-code intact | the plate's G-code doesn't match the md5 the slicer stored beside it |
| Printer | `printer_model` isn't your model (or one you list in `accept_models`) |
| Colour-change moves | the filament-change template names another printer |
| Nozzle | the nozzle diameter differs |
| Plate | the bed type differs (optional) |
| Filament and bed | a filament type has no bed temperature in your config, the bed temperature in the G-code differs, or two filaments need different beds |
| Purge | a multicolour file purges more than your limit (optional; `--custom-purge` for a flush table you set by hand) |
| One plate | a multi-plate file and no `--plate` |

It warns, without refusing, about a brim, supports, parts far from the bed centre, and (optionally) a prime tower in front of the parts.

## The approval card

`print-preflight card` only works for the exact file that passed (matched by SHA-256). It writes a plain-text card meant to be read on a phone before someone says "start":

```text
Pre-flight for my P1S, read from the sliced file itself:
  ✓ ...
Size: 119 x 119 x 26 mm (4.7 x 4.7 x 1.0 in), the whole layout of 2 parts (...)
Time: 3 h 43 m, done about 10:14 PM if started at 6:32 PM
Total about 40.8 g: model 18.4, purge 17.0, prime tower 4.8, brim 0.2, prime line 0.4
  Supports: none
  Brim: YES, 0.2 g (brim ears)
Colour changes: 100
Colours: ■ black PLA A2 26.7 g; ▢ white PLA A1 14.5 g
Bed 55 °C, Smooth PEI, 0.2 mm layers.
```

The grams come from walking the G-code the way the printer feeds it, per AMS slot with each filament's own density and diameter. Purges (including a dual-nozzle printer's nozzle-change purge and the firmware's own flushes) are split out from the part, the prime tower, supports, brim and prime line. The filament fed back after each cut isn't counted twice. The rules follow [Bambuddy's filament breakdown](https://github.com/maziggy/bambuddy/pull/3811), written independently. On a real P1S file the total lands within half a gram of the slicer's own.

Every colour name comes with a shape (■ ▢ ● ▲ ★ ✚ ◆ ⬟ ♥ ◇), so the card doesn't depend on telling colours apart. It also prints a one-line caption for a chat message.

## Install

Python 3.11 or newer, no other dependencies.

```bash
pip install git+https://gitlab.com/sstangle73/print-preflight.git
print-preflight init          # writes ~/.print-preflight/config.toml
```

Edit the config for your printer: model, nozzle, plate, bed temperature per filament type, and optionally a purge limit. `init` writes a commented example. `--config PATH` or `PRINT_PREFLIGHT_CONFIG` points at another file.

## Use

```bash
print-preflight check part.gcode.3mf [--plate N] [--custom-purge]
print-preflight card  part.gcode.3mf --title "Two whale sharks" [--ams 1,0] [--start 18:30] [--out card.txt]
```

`--ams` gives the AMS tray for each filament in the file, in order: 0 is A1, 3 is A4, 4 is B1.

Exit codes: 0 passed, 1 refused, 2 usage or config error.

## With Bambuddy

If you send prints through [Bambuddy](https://github.com/maziggy/bambuddy), set `[bambuddy] url` and pass `--library-id N` to `card`. Before writing the card, it confirms Bambuddy's library file N is byte-for-byte the file that passed. It also links the G-code preview and reads the AMS tray colours.

## With an AI agent (Claude Code)

If an agent slices and sends prints for you, `print-preflight gate` is a Claude Code PreToolUse hook that blocks:

- uploading a file to the Bambuddy library that hasn't passed `check`;
- creating or starting a queue item for a library file with no card, or without `"timelapse": true` (when `require_timelapse` is on);
- the direct-print endpoints, which skip the AMS mapping;
- writing the pass and card records by any other way than the checks.

Add it to `~/.claude/settings.json`:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash|PowerShell|Write|Edit|MultiEdit|NotebookEdit",
        "hooks": [{ "type": "command", "command": "print-preflight gate", "timeout": 30 }]
      }
    ]
  }
}
```

The gate reads the commands the agent runs, and any script they name, so it catches mistakes rather than a determined workaround. Keep a person's "start" as the real approval. It doesn't see what you do in Bambuddy's own web page.

## Which files

Bambu Studio and OrcaSlicer `.gcode.3mf` files for Bambu Lab printers. The printer names it knows are X1, X1C, X1E, P1P, P1S, P2S, A1, A1 mini, H2D, H2S and H2C. A file from another slicer or printer is read as far as it can be, and a check it can't make shows as a warning or a failure, never as a pass.

## Development

```bash
python -m venv .venv && .venv/bin/pip install -e ".[test]"
.venv/bin/ruff check . && .venv/bin/pytest
```

The tests build small synthetic .gcode.3mf files. They contain no real models.

## Security

Found a problem? Please report it privately: see [SECURITY.md](SECURITY.md).

## License

MIT, see [LICENSE](LICENSE). Not affiliated with Bambu Lab or the Bambuddy project.

## Support

This is free and staying that way. If it's useful to you, you can [buy me a coffee](https://buymeacoffee.com/stevenstorie).

Built by [Steven Storie](https://gitlab.com/sstangle73).
