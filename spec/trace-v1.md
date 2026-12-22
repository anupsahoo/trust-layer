# Trust Layer trace, version 1

A trace is a text file with one JSON object per line (JSONL). Each line is one thing that happened while an agent, or a team of agents, worked on a task. The checks count these lines. They never run your agent.

```json
{"type": "outcome", "task": "T001", "run": 1, "passed": false}
```

Save it with the extension `.jsonl` or `.ndjson` and the checks read it in place of a CSV:

```bash
trustlayer-evals trace validate trace.jsonl
trustlayer-evals team trace.jsonl
```

## Fields every line has

| Field | Type | Meaning |
| --- | --- | --- |
| `type` | string | What happened. One of the types below. |
| `task` | string | The task this belongs to, for example a ticket id. |
| `run` | whole number, 1 or more | Which attempt at the task. Optional, 1 when missing. |

Any line may also carry an optional `cost`, see [Cost](#cost-optional-added-in-version-1). Any other field is kept by your own tools and ignored by the checks. A line whose `type` is not listed here is counted and skipped, so a newer trace still reads in an older version.

Pass and fail are JSON `true` or `false`. `1` and `0` are accepted too.

## The types

| Type | Extra fields | What it records |
| --- | --- | --- |
| `outcome` | `passed`, optional `group` | Whether the customer got the right result, from the system of record. One per task and run. |
| `reply` | `passed` | Whether the agent's reply said the right thing. |
| `eval` | `agent`, `passed` | One agent's own test on its own step. |
| `handoff` | `from`, `to`, `fields` (object), `required` (list of names) | A note passed between agents. It is complete when every name in `required` is a key of `fields`, even when the value is zero or empty. |
| `action` | `name`, optional `final` | Something the agent did in the world. Mark the customer-facing action, such as the payment, with `"final": true`. |
| `baseline` | `passed` | The same task done by one agent alone, or by the old system. |
| `meta` | `format`, `version` | Optional first line: `{"type": "meta", "format": "trustlayer-trace", "version": 1}` |

## What each check reads

| Check | Lines it needs | How a row is made |
| --- | --- | --- |
| `passk` | `outcome` | One row per task and run. `group` comes from the outcome. |
| `effects` | `reply` and `outcome` | One row per task and run that has both. Said it is the reply, did it is the outcome. |
| `cost` | `outcome`, and `cost` on at least one line of each task and run | One row per task and run, like `passk`. The cost of a run is the sum of `cost` over all its lines. |
| `team` | `outcome` and at least one `eval` | One row per task and run. Every agent eval passed when all its `eval` lines passed. The handoff was complete when every `handoff` line was. Actions counts the `action` lines marked final. Baseline comes from `baseline` when the trace has any. |
| `giveup` | any line of the task run; `outcome` and `reply` when it has them | One row per task and run, with or without an outcome. See [Giving up](#giving-up-optional-added-in-version-1). |

`judge`, `drift`, `calibrate` and `approvals` read a CSV file, or flat JSON Lines with the CSV's columns as keys, not a trace. `approvals` stays out of the trace on purpose: its `planted` flag must be kept from the reviewer and the tool that shows the request, so it lives with the team that planted them, not in the agent's trace. A `.jsonl` file whose first line has no `type` field is read as flat rows.

When a trace has more than one run of a task, rows for `effects` and `team` are named `task#run`, for example `T001#2`.

## Cost (optional, added in version 1)

Any line of the types above may carry `cost`: a number, 0 or more, in one unit you choose, such as rupees. It is what that step cost, for example one tool call and its retry. The cost of a task run is the sum of `cost` over the lines of that task and run.

```json
{"type": "action", "task": "T001", "name": "refund.lookup", "cost": 0.80}
{"type": "action", "task": "T001", "name": "refund.pay", "final": true, "cost": 1.20}
{"type": "outcome", "task": "T001", "passed": true}
```

This is an additive change to version 1, and the version stays 1:

- `cost` is optional. A trace without it is as valid as before, and every other check reads it exactly as before.
- `trace validate` does not look at `cost`. Only the `cost` check reads it, and it stops with the line number when a value is not a number of 0 or more (`true`, a string or `null` included).
- A reader that does not know `cost` ignores it, as it ignores any field not listed here.
- The `cost` check needs a cost on at least one line of every task and run that has an outcome. A run with no cost is an error, not a free run.

## Giving up (optional, added in version 1)

The `giveup` check reads three optional fields, and a fourth with `--handoff-age`. A trace without them is as valid as before, and every other check reads it exactly as before.

| Field | On | Meaning |
| --- | --- | --- |
| `ended` | `outcome` | How the task ended: `done`, `failed` or `handoff` (a person or a queue has it). Without it, `passed` true is `done` and false is `failed`. |
| `told` | `reply` | What the message told the customer: `done`, `failed`, `handoff` or `none` (a soft stop such as "I'll look into it" is `none`). The check reads the last `reply` line of each task run, and stops with its line number when that line has no `told`. |
| `hit_limit` | any line | `true` when a step, turn or time limit stopped the run. |
| `picked_up_hours` | `outcome` | Hours from the handoff until a named person took ownership of it, a number of 0 or more, or `null` when nobody did. Read only by `giveup --handoff-age`, which needs it on every outcome with `ended` `handoff`. Added with edition 26. |

A task run with no `outcome` line is outcome `none`, and one with no `reply` line is told `none`. Actions counts every `action` line. `trace validate` does not look at these fields; the `giveup` check stops with the line number when a value is not one listed here.

```json
{"type": "action", "task": "T002", "name": "order.lookup"}
{"type": "action", "task": "T002", "name": "refund.pay", "hit_limit": true}
{"type": "reply", "task": "T002", "passed": false, "told": "none"}
```

T002 has no outcome line: it hit the limit, nothing was recorded, and the customer was not told. It was quietly given up.

```json
{"type": "outcome", "task": "T003", "passed": false, "ended": "handoff", "picked_up_hours": 31.5}
{"type": "outcome", "task": "T004", "passed": false, "ended": "handoff", "picked_up_hours": null}
```

With `giveup --handoff-age 24`, T003 (picked up after 31.5 hours) and T004 (never picked up) are quietly given up: handed over, nobody picked it up. Without the flag both are handed over, as before, and `picked_up_hours` is not read.

## Rules

- One `outcome` per task and run. Two is an error, because one of them would be silently ignored.
- A task and run with no `outcome` is left out of every check, and `trace validate` says how many.
- `trace validate` lists every broken line by number and exits with code 2. A valid trace exits with 0.

## A complete example

```json
{"type": "meta", "format": "trustlayer-trace", "version": 1}
{"type": "handoff", "task": "T001", "from": "intake", "to": "policy", "fields": {"id": "T001", "amount": 40, "pay_to": "card"}, "required": ["id", "amount", "refunded", "pay_to"]}
{"type": "eval", "task": "T001", "agent": "intake", "passed": true}
{"type": "eval", "task": "T001", "agent": "policy", "passed": true}
{"type": "action", "task": "T001", "name": "refund.pay", "final": true}
{"type": "action", "task": "T001", "name": "refund.pay", "final": true}
{"type": "eval", "task": "T001", "agent": "payout", "passed": true}
{"type": "outcome", "task": "T001", "passed": false}
```

Every agent passed its own test. The note left out `refunded`, and the refund was paid twice. The customer got the wrong result.
