"""Every check on one list (edition 23)."""
from __future__ import annotations

import contextlib
import io
import json
from collections.abc import Iterator
from pathlib import Path

from .common import BadInput
from .policy import FILE, load


def main(argv: list[str]) -> int:
    """The command line, imported here because it imports this module."""
    from .cli import main as cli_main
    return cli_main(argv)


def gate_numbers(path: str, policy: str | None = None) -> Iterator[dict]:
    """The list is JSON: [{"item": "judge agrees", "run": ["judge", "labels.csv"]}, ...],
    or a policy object (spec/policy-v1.md) whose items are such a list and whose bars every item uses.
    policy, from --policy, names the file the bars come from instead.
    Yields each item with its result as it runs: ok, FAIL, or DID NOT RUN.
    An item that cannot run counts as failed. A missing log is never a pass."""
    if path == FILE and policy is None and not Path(path).is_file():
        raise BadInput(f"no checklist named and no {FILE} in this folder. "
                       "Name one, or make an example with: trustlayer-evals init policy")
    if policy:
        load(policy)    # a broken policy stops the gate here, not once per item
    try:
        items = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(items, dict):
            items, policy = load(path).items, policy or path
        pairs = [(i["item"], [str(x) for x in i["run"]]) for i in items]
    except (OSError, ValueError, KeyError, TypeError) as err:
        raise BadInput(f"cannot read the checklist {path}: {err}") from None
    if not pairs:
        raise BadInput(f"{path} has no items")
    for item, run in pairs:
        if not run or run[0] == "gate":
            raise BadInput(f"{item}: run must name a check, and not gate itself")
        quiet = io.StringIO()
        try:
            with contextlib.redirect_stdout(quiet), contextlib.redirect_stderr(quiet):
                # the policy goes first, so an item's own flags, its own --policy too, still win
                code = main([run[0], "--policy", policy, *run[1:], "--gate"] if policy else [*run, "--gate"])
        except SystemExit:
            code = 2
        yield {"item": item, "run": run, "code": code, "result": {0: "ok", 1: "FAIL"}.get(code, "DID NOT RUN")}


def cmd_gate(args, results: list[dict] | None = None) -> int:
    """Prints each item as it runs. --json passes in the results it already has."""
    done = []
    for r in results or gate_numbers(args.list, getattr(args, "policy", None)):
        print(f"{r['result']:<12} {r['item']}")
        done.append(r)
    stopped = sum(1 for r in done if r["code"])
    print(f"{len(done) - stopped} of {len(done)} ok   verdict: {'STOP THE LAUNCH' if stopped else 'CLEAR TO SHIP'}")
    return 1 if stopped else 0
