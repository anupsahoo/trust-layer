# Trust Layer history, version 1

`--save` on any check, or on `gate`, adds one line to a history file: `.trustlayer/history.jsonl` in the current folder,
or the file given with `--history`. The file is JSON Lines, one run per line, and only ever grows. `trend` reads it.

```json
{"check": "passk", "file": "runs.csv", "label": "release 25.9", "numbers": {"pass^3": 0.538, "k": 3, "...": "..."},
 "ok": false, "verdict": "DO NOT SHIP", "version": "0.6.0", "when": "2026-12-22T10:15:00Z"}
```

| Key | Type | Meaning |
| --- | --- | --- |
| `when` | string | When the check ran, ISO 8601 date and time in UTC, ending in `Z`. |
| `label` | string | The text given with `--label`, such as a release name. Empty when none was given. |
| `check` | string | The check that ran: `passk`, `judge`, `effects`, `team`, `drift`, `calibrate`, `cost` or `gate`. |
| `file` | string | The input path exactly as it was given on the command line. |
| `numbers` | object | The same object `--json` prints for that run, with the bars actually used (after `--policy`). |
| `ok` | true, false or null | Whether the bar was met, as in `--json`. `null` for cost run with no bar. |
| `verdict` | string or null | The verdict line, as in `--json`. |
| `version` | string | The trustlayer-evals version that wrote the line. |

Keys are sorted. A line is written only when the check ran; a file that could not be read adds nothing.

## Reading it

- A reader ignores keys it does not know, so a newer version may add keys without breaking an older `trend`.
- A line that is not a JSON object with a string `check` is skipped. A missing key reads as empty.
- A check `trend` does not know is listed with no headline number.
- Lines stay in the order they were written; `trend` does not sort them.
- Only comparable runs are compared. `trend` groups passk and cost runs by `numbers.k` (pass^3 and pass^5
  are separate), and every other check by `check`. "Since last" compares the last two runs of one group. `--last N` keeps the last
  N runs of each group.

A change that removes or changes the meaning of a key above becomes version 2, in a new file `spec/history-v2.md`.

## The number trend follows

| Check | Headline | Better when |
| --- | --- | --- |
| passk | `pass^k`, the key named after the run's `k` | higher |
| judge | `kappa` | higher |
| effects | `effect_rate` | higher |
| team | `right_rate` | higher |
| drift | slices with a flag | lower |
| calibrate | `right` | higher |
| cost | `per_reliable`, grouped by `k` | lower |
| gate | `passed` / `total` | higher |

The same table is the `HEADLINE` dict in `trustlayer_evals/history.py`.
