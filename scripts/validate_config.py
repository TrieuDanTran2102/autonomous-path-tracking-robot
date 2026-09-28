"""Validate project YAML files and report unresolved values."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import yaml


def find_nulls(value: Any, prefix: str = "") -> list[str]:
    found: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            name = f"{prefix}.{key}" if prefix else str(key)
            found.extend(find_nulls(child, name))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(find_nulls(child, f"{prefix}[{index}]"))
    elif value is None:
        found.append(prefix)
    return found


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("config_dir", type=Path)
    args = parser.parse_args()

    failed = False
    for path in sorted(args.config_dir.glob("*.yaml")):
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as error:
            print(f"ERROR {path}: {error}")
            failed = True
            continue

        if not isinstance(data, dict) or data.get("schema_version") != 1:
            print(f"ERROR {path}: missing or unsupported schema_version")
            failed = True
            continue

        nulls = find_nulls(data)
        if nulls:
            print(f"TBD   {path}: {', '.join(nulls)}")
            failed = True
        else:
            print(f"OK    {path}")

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
