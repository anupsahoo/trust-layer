"""One release policy file, trustlayer.json: the bar for every check and the release checklist (spec/policy-v1.md).

    {"version": 1,
     "bars": {"passk": {"k": 3, "bar": 0.80}, "judge": {"bar": 0.70}},
     "items": [{"item": "passes every time", "run": ["passk", "runs.csv"]}]}

The checks and their flags are read from the command line's own parser, so a check added there
can be given a bar here with no change to this file.
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, field
from pathlib import Path

from .common import BadInput

VERSION = 1
FILE = "trustlayer.json"
TOP_KEYS = ("version", "bars", "items")
NOT_BARS = {"help", "gate", "report", "json", "policy", "save", "history", "label"}  # options every check has; not bars


@dataclass(frozen=True)
class Policy:
    path: str
    version: int
    bars: dict = field(default_factory=dict)     # check -> {argparse dest: value}, for example {"passk": {"k": 3}}
    items: list = field(default_factory=list)    # [{"item": "...", "run": ["passk", "runs.csv"]}, ...]


def subparsers(parser: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
    """Every subcommand of the parser, by name."""
    return next(a.choices for a in parser._actions if isinstance(a, argparse._SubParsersAction))


def checks() -> dict[str, argparse.ArgumentParser]:
    """The checks the command knows at runtime: every subcommand that takes --gate, gate and scan excluded:
    both run other checks and have no bars of their own."""
    from .cli import build_parser    # here, because cli imports this module
    return {name: p for name, p in subparsers(build_parser()).items()
            if name not in ("gate", "scan") and any("--gate" in a.option_strings for a in p._actions)}


def options(parser: argparse.ArgumentParser) -> dict[str, argparse.Action]:
    """The flags a policy may set for one check, by name without the dashes: --k is k, --max-cost is max-cost."""
    return {s[2:]: a for a in parser._actions for s in a.option_strings
            if s.startswith("--") and a.dest not in NOT_BARS}


def _line(text: str, key: str) -> str:
    """ (line n) when the key appears once in the file, so an error points at it."""
    lines = [n for n, line in enumerate(text.splitlines(), start=1) if f'"{key}"' in line]
    return f" (line {lines[0]})" if len(lines) == 1 else ""


def _no_duplicates(pairs: list) -> dict:
    seen = {}
    for key, value in pairs:
        if key in seen:
            raise BadInput(f"the key {key!r} appears twice in one object")
        seen[key] = value
    return seen


def _value(where: str, action: argparse.Action, value):
    """The value, checked against the type the flag takes on the command line."""
    if isinstance(action, argparse._StoreTrueAction):
        if not isinstance(value, bool):
            raise BadInput(f"{where} must be true or false")
        return value
    if isinstance(value, bool) or value is None:
        raise BadInput(f"{where} must be a {'number' if action.type in (int, float) else 'text value'}, not {value!r}")
    if action.type is int:
        if not isinstance(value, int):
            raise BadInput(f"{where} must be a whole number, not {value!r}")
    elif action.type is float:
        if not isinstance(value, (int, float)):
            raise BadInput(f"{where} must be a number, not {value!r}")
        value = float(value)
    elif not isinstance(value, str):
        raise BadInput(f"{where} must be a text value, not {value!r}")
    if action.choices is not None and value not in action.choices:
        raise BadInput(f"{where} must be one of {', '.join(map(str, action.choices))}")
    return value


def load(path: str) -> Policy:
    """Reads and checks a policy file. Any problem raises BadInput naming the file, the key and, when it can, the line."""
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except OSError as err:
        raise BadInput(f"cannot read the policy {path}: {err.strerror}") from None
    try:
        data = json.loads(text, object_pairs_hook=_no_duplicates)
    except ValueError as err:
        where = f", line {err.lineno}" if isinstance(err, json.JSONDecodeError) else ""
        raise BadInput(f"{path}{where}: not valid JSON ({getattr(err, 'msg', err)})") from None
    except BadInput as err:
        raise BadInput(f"{path}: {err}") from None
    if not isinstance(data, dict):
        raise BadInput(f"{path}: a policy is one JSON object with version, bars and items")
    for key in data:
        if key not in TOP_KEYS:
            raise BadInput(f"{path}{_line(text, key)}: unknown key {key!r}. A policy has {', '.join(TOP_KEYS)}")
    version = data.get("version")
    if isinstance(version, bool) or not isinstance(version, int):
        raise BadInput(f"{path}: version must be the whole number {VERSION}")
    if version != VERSION:
        raise BadInput(f"{path}: version {version} is not one this tool reads. It reads version {VERSION}")
    known = checks()
    bars = data.get("bars", {})
    if not isinstance(bars, dict):
        raise BadInput(f"{path}{_line(text, 'bars')}: bars must be an object, check name to its flags")
    out = {}
    for check, flags in bars.items():
        if check not in known:
            raise BadInput(f"{path}{_line(text, check)}: bars.{check}: unknown check. Checks: {', '.join(known)}")
        if not isinstance(flags, dict):
            raise BadInput(f"{path}{_line(text, check)}: bars.{check} must be an object, flag name to value")
        allowed = options(known[check])
        out[check] = {}
        for name, value in flags.items():
            where = f"{path}{_line(text, name)}: bars.{check}.{name}"
            if name not in allowed:
                has = f"It has: {', '.join(allowed)}" if allowed else "It has no bars to set"
                raise BadInput(f"{where} is not a flag of {check}. {has}")
            out[check][allowed[name].dest] = _value(where, allowed[name], value)
    items = data.get("items", [])
    if not isinstance(items, list):
        raise BadInput(f"{path}{_line(text, 'items')}: items must be a list")
    checked = []
    for n, i in enumerate(items, start=1):
        where = f"{path}: items[{n}]"
        if not isinstance(i, dict) or set(i) != {"item", "run"}:
            raise BadInput(f"{where} must be an object with exactly the keys item and run")
        if not isinstance(i["item"], str) or not i["item"].strip():
            raise BadInput(f"{where}.item must be a line of text")
        run = i["run"]
        if not isinstance(run, list) or not run or not all(isinstance(x, (str, int, float)) and not isinstance(x, bool)
                                                          for x in run):
            raise BadInput(f"{where}.run must be a list of text, the check first, as typed after trustlayer-evals")
        if run[0] not in known:
            raise BadInput(f"{where}.run: {run[0]!r} is not a check. Checks: {', '.join(known)}")
        checked.append({"item": i["item"], "run": [str(x) for x in run]})
    return Policy(path=str(path), version=version, bars=out, items=checked)


def bars_for(policy: Policy | None, check: str) -> dict:
    """The policy's bars for one check as {argparse dest: value}, for example {"k": 3, "bar": 0.8}.
    Empty when there is no policy or it sets nothing for the check. A caller applies them as defaults,
    so a flag given on the command line still wins."""
    return dict(policy.bars.get(check, {})) if policy else {}
