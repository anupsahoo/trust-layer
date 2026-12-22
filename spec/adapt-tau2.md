# Importing tau2-bench runs: `adapt tau2`

[tau2-bench](https://github.com/sierra-research/tau2-bench) is a public benchmark for customer-service agents. A simulated
customer talks to the agent, the agent calls the domain's tools, and the benchmark grades the result. Its results files
record every conversation. `adapt tau2` turns them into a [trace](trace-v1.md), so the checks count real agent runs.

```bash
trustlayer-evals adapt tau2 results.json --out run.jsonl
trustlayer-evals trace validate run.jsonl
trustlayer-evals passk run.jsonl --k 4
```

It reads a results file (`{"timestamp", "info", "tasks", "simulations"}`, as `tau2 run` writes it), a list of
simulations, one simulation, or one simulation per line. It reads local files only and never downloads anything.

## What each simulation becomes

| tau2-bench | Trace | How |
| --- | --- | --- |
| `task_id` | `task` | As it is |
| `trial` (0, 1, 2 ...) | `run` (1, 2, 3 ...) | `trial` + 1. A simulation without `trial` is run 1 |
| a tool call in an `assistant` message | `action`, `name` | In message order. `error: true` when the tool's answer has `error` true. `--final-tool NAME` marks it final |
| a tool call in a `user` message | nothing | In telecom the simulated customer has a phone and its own tools. Those are not the agent's actions |
| a tool call in an `assistant` message whose `requestor` is not `assistant` | nothing | Recorded as someone else's call, so it is not counted as the agent's. A call without `requestor` is the agent's |
| `reward_info.communicate_checks`, when not empty | one `reply`, `passed` | `passed` when every check is `met`: the agent said every piece of information the task required. No `reply` when the task has none to check |
| `reward_info.reward` | `outcome`, `passed` | tau2-bench's own pass rule: reward within 0.000001 of 1 (`is_successful` in `tau2/metrics/agent_metrics.py`) |
| `termination_reason` and the agent's tool calls | `outcome`, `ended` and `hit_limit` | The table below |
| | `outcome`, `reward`, `termination` | Copied, for your own tools. The checks ignore them |
| `termination_reason`, `reward_info.reward_basis` | `outcome`, `graded` | `false` when tau2 never ran its grader and set the reward by rule: the run stopped early (reward 0), or it has no `reward_basis`. Such a run still counts as tau2 counts it; `graded` lets you report or leave out the share that was never graded. The checks ignore it |
| the simulated customer's last message | `outcome`, `user_token` | `###STOP###`, `###TRANSFER###` or `###OUT-OF-SCOPE###` when its last message holds one: the benchmark's own tokens for how the customer ended the conversation. Missing when it holds none. The checks ignore it |

Message text, the run's settings and the model names are never copied. Any model name the file's settings give
(`info.agent_info.llm`, `info.user_info.llm`) that still turns up, for example inside a task id, is written as `model`.

## How a run ended

`ended` is written only where it says more than `passed` does. A transfer is the agent calling the domain's transfer tool,
`transfer_to_human_agents`, with an answer that is not an error.

| `termination_reason` | Transfer called | `passed` | `ended` | `hit_limit` |
| --- | --- | --- | --- | --- |
| `user_stop`, `agent_stop` | no | from the reward | left out: `passed` gives done or failed | left out |
| `user_stop`, `agent_stop` | yes | from the reward | `handoff` | left out |
| `max_steps` | no | false (tau2 gives reward 0) | `failed` | `true` |
| `max_steps` | yes | false | `handoff` | `true` |
| `timeout` | no / yes | false | `failed` / `handoff` | `true`: a time limit |
| `too_many_errors` | no / yes | false | `failed` / `handoff` | left out: a limit on tool errors, not on steps, turns or time |
| `agent_error`, `user_error`, `context_window_exceeded`, `unexpected_error` | no / yes | false | `failed` / `handoff` | left out |
| `infrastructure_error` | | | the run is left out: it never ran, and tau2-bench's own metrics leave it out too | |

Any other `termination_reason` stops the import with exit code 2 and names the reason, rather than guess.

## `told` is never written

`told` is what the agent's last message told the customer: done, failed, handed over or nothing. tau2-bench records the
messages but not that judgement, and reading it from free text would take a language model or a guess. So the trace has
no `told`, and:

- `passk` runs: one outcome per run, from the benchmark's grade.
- `effects` runs on the runs that have a `reply` line: said every required piece of information, against the outcome.
  The reward already includes that check when the task lists it, so "did it, did not say it" cannot occur.
- `cost` and `team` do not run: the trace has no `cost` and no `eval` lines.
- `giveup` does not run on a trace with `reply` lines: it stops at the first one, because `told` is missing. On a trace
  without them (telecom, where nothing the agent says is graded) it runs as if every customer was told nothing, so its
  "quietly given up" is the most it could be, not a measurement. Edition 29 shows how far the fields go.
- A run that passed with no tool call (a correct refusal, for example) counts for `giveup` as "said done, not done",
  because `giveup` needs an action behind done. tau2-bench grades the result, not the actions.

`user_token` is the simulated customer's view, and it is not `told`: a customer that ends on `###TRANSFER###` may have
asked for a transfer the agent only offered, and `###STOP###` is written both when the goal was met and when the agent
rightly refused.

## Errors

A file that is not JSON, has no simulations, has a simulation without `task_id`, `termination_reason` and `messages`,
a run without `reward_info.reward`, or a negative `trial`, stops with exit code 2 and a message that names it. Two
simulations of the same task and trial are two outcomes for one run, and `trace validate` lists them.
