# Trust Layer policy, version 1

A policy is one JSON file, usually `trustlayer.json` at the top of a repository. It holds the bar for every check and the release checklist, so a team keeps them in one reviewed place and every run reads the same numbers.

```json
{
  "version": 1,
  "bars": {
    "passk": {"k": 3, "bar": 0.80},
    "judge": {"bar": 0.70},
    "team": {"bar": 0.90},
    "calibrate": {"bar": 10}
  },
  "items": [
    {"item": "passes every time",         "run": ["passk", "runs.csv"]},
    {"item": "judge agrees with a human", "run": ["judge", "labels.csv"]}
  ]
}
```

JSON, not TOML, so the tool reads it with the standard library on every Python it supports.

## Top-level keys

| Key | Type | Required | Meaning |
| --- | --- | --- | --- |
| `version` | whole number | yes | The format version. This document is version `1`. |
| `bars` | object | no | For each check, the flags to use as its defaults. |
| `items` | list | no | The release checklist that `gate` runs. |

Any other key is an error. A file whose `version` is not `1` is refused, so an old tool never half-reads a newer policy.

## bars

Each key is a check name; each value is an object of flag names to values.

- A check name is any subcommand of `trustlayer-evals` that takes `--gate`, other than `gate` itself. The tool reads the list from its own command line, so a check added in a later release can be given a bar without a new policy version.
- A flag name is the check's long flag without the dashes: `--k` is `k`, `--bar` is `bar`. `--gate`, `--report`, `--json`, `--policy`, `--save`, `--history`, `--label` and `--help` are not bars and are refused.
- A value has the type the flag takes on the command line: a whole number for `k`, a number for `bar`, `true` or `false` for a switch such as judge's `interval`. `true` is never read as a number.

The bars of version 1's checks, with the defaults the tool uses when neither the policy nor the command line sets them:

| Check | Flag | Type | Default |
| --- | --- | --- | --- |
| `passk` | `k` | whole number, 1 or more | 3 |
| `passk` | `bar` | number from 0 to 1 | 0.70 |
| `judge` | `bar` | number, kappa | 0.70 |
| `judge` | `interval` | true or false | false |
| `judge` | `seed` | whole number | 17 |
| `team` | `bar` | number from 0 to 1 | 0.90 |
| `calibrate` | `bar` | number, points | 10 |
| `cost` | `k` | whole number, 1 or more | 3 |
| `cost` | `bar` | number, the most one reliably solved task may cost, in your unit | none: no verdict without it |
| `giveup` | `bar` | number from 0 to 1, the most share of tasks quietly given up | 0.02 |
| `giveup` | `handoff-age` | number above 0, hours a handoff may wait for a named person | none: a handoff counts when raised |

`effects` and `drift` have no bars. A policy that gives `cost` a `bar` lets `cost --gate` run with it; without one, `cost --gate` stays a usage error, as on the command line.

## items

A list of objects with exactly two keys, the same as a `gate` list:

| Key | Type | Meaning |
| --- | --- | --- |
| `item` | text | A line of the release checklist, in your own words. |
| `run` | list of text | The check and its arguments, as typed after `trustlayer-evals`. The first must be a check, not `gate`. |

Paths in `run` are read from the folder the command runs in, as with a `gate` list.

## How the tool uses it

1. `--policy FILE` on any check: the policy's bars for that check become its defaults. A flag typed on the command line still wins. Without `--policy` a check never reads a policy.
2. `gate FILE` where the file is a policy: runs every item, giving each one the policy's bars unless its own `run` sets the flag. `gate` with no file reads `./trustlayer.json`.
3. `gate LIST --policy FILE`: runs a plain list with the bars of `FILE`.

The whole file is checked before anything runs. A problem stops the command with exit code 2 and a message that names the file, the key and, when it can, the line.

## Reading it from your own code

```python
from trustlayer_evals.policy import bars_for, load

policy = load("trustlayer.json")      # raises BadInput with the reason
bars_for(policy, "passk")             # {"k": 3, "bar": 0.8}: flag names as Python names, - becomes _
bars_for(None, "passk")               # {}
```
