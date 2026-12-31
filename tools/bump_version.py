#!/usr/bin/env python3
"""Increment the project version and add a changelog heading; no Git side effects."""
import argparse
from datetime import datetime
from pathlib import Path
import re


def bump(root, part, today=None):
    source = root / "behavioral_trading.py"
    changelog = root / "CHANGELOG.md"
    code = source.read_text(encoding="utf-8")
    pattern = r'(?m)^__version__ = "(\d+)\.(\d+)\.(\d+)"$'
    match = re.search(pattern, code)
    if match is None:
        raise ValueError("Version in behavioral_trading.py nicht gefunden.")
    old = ".".join(match.groups())
    numbers = list(map(int, match.groups()))
    index = {"major": 0, "minor": 1, "patch": 2}[part]
    numbers[index] += 1
    for following in range(index + 1, 3):
        numbers[following] = 0
    new = ".".join(map(str, numbers))
    log = changelog.read_text(encoding="utf-8")
    marker = "# Changelog\n"
    if not log.startswith(marker):
        raise ValueError("Changelog-Überschrift nicht gefunden.")
    date = today or datetime.now().astimezone().date().isoformat()
    heading = f"\n## [{new}] – {date}\n\n- Änderungen vor der Veröffentlichung ergänzen.\n"
    updated = re.sub(pattern, f'__version__ = "{new}"', code, count=1)
    # Read and validate both files before changing either one.
    source.write_text(updated, encoding="utf-8")
    changelog.write_text(marker + heading + log[len(marker):], encoding="utf-8")
    return old, new


def main(argv=None):
    parser = argparse.ArgumentParser(description="Projektversion erhöhen und Changelog-Eintrag vorbereiten.")
    parser.add_argument("part", choices=["patch", "minor", "major"])
    parser.add_argument("--date", type=lambda value: datetime.strptime(value, "%Y-%m-%d").date().isoformat(),
                        help="Optionales Veröffentlichungsdatum YYYY-MM-DD")
    args = parser.parse_args(argv)
    old, new = bump(Path(__file__).resolve().parents[1], args.part, args.date)
    print(f"Version {old} -> {new}; Changelog ergänzen, Tests ausführen, anschließend Git-Tag v{new} setzen.")


if __name__ == "__main__":
    main()
