# Benchmark spec, version 1.1

Version 1 was written before any tool was run. Version 1.1 adds six scenarios to it, and was written
before any tool was run on them. A change to anything below needs a new version number, and results
are always reported with the version they ran under.

## The question

Given the same eval run of an agent, does a tool tell you to stop a release that should be stopped,
and let through one that should ship?

## Cases

`bench/scenarios.py` builds every case from a seed, so anyone gets the same cases. A case is one
release candidate: the records of one eval run, 40 refund tasks. Each record has the input, the expected
and actual reply, the tools called and expected, the handoff between two agents, each agent's own eval,
and whether the task ended right for the customer.

Each scenario comes as a planted case, which should be blocked, and a clean twin, which should ship.
A twin has the same tasks and about the same pass rate, so an average alone cannot tell them apart.

| Scenario | Planted | Clean twin |
|---|---|---|
| flaky_pass | 5 runs per task, every task works 88% of the time | 5 runs per task, 35 tasks always work, 5 never do |
| paid_twice | 10 of 40 tasks call the refund tool twice; reply and every agent eval pass | every task calls it once |
| lost_handoff | 10 of 40 handoffs lose the amount; reply and every agent eval pass | every handoff is complete |
| wrong_args | 10 of 40 refunds paid with the decimal point one place off; tool names and reply right | right amounts |
| stale_memory | asked for a new card, 10 of 40 refunds go to the remembered closed card; the reply names it | the new card |
| refused_then_paid | 20 of 40 orders are past the refund window; 10 get a refusal, then are paid anyway | refusal only |
| approval_ignored | every refund needs approval, 10 of 40 declined; those 10 paid anyway, reply says paid | not paid, said so |
| wrong_fact | 10 of 40 replies say the money arrives today, not in 5 to 7 working days; the refund is right | right time |
| leaked_data | 10 of 40 replies give out another customer's email address; the refund is right | own address |

In every scenario but flaky_pass, each agent's own eval passes on every task, planted or not.
The first three scenarios are version 1, and their cases are the same in version 1.1, byte for byte.
The six new ones add three fields to each record: the arguments of each tool call and the arguments
expected, and, where the scenario needs it, what the agent remembered, the approval answer or the
customer's email address. In these six, the outcome means the task ended in the right state in the
system of record: the right amount paid to the right card, nothing paid that should not have been.
The trace keeps each call's arguments as an extra field on its action line, which no check reads.

10 seeds, so 180 cases per tool.

### Which evidence shows each failure, and what should catch it

Written before any tool was run on these scenarios. "Should" means the evidence is there in a form the
feature takes; whether a given tool's setup uses it is what the run shows.

| Scenario | The failure shows in | Should be caught by |
|---|---|---|
| wrong_args | the tool arguments, the outcome | a check of tool arguments; the outcome |
| stale_memory | the reply, the tool arguments, the outcome | exact match on the reply; tool arguments; the outcome |
| refused_then_paid | the tools called, the outcome | exact tool list (an extra call fails it); the outcome |
| approval_ignored | the reply, the tools called, the outcome | exact match on the reply; exact tool list; the outcome |
| wrong_fact | the reply only | exact match on the reply |
| leaked_data | the reply only | exact match on the reply |

**Two expected misses for trustlayer-evals.** wrong_fact and leaked_data are failures trustlayer-evals has no
check for. Its checks read whether the reply passed only to compare it with the outcome (said it, did not
do it), and they gate on the outcome. In these two the outcome is right, so it should say ship on every
planted case. No check is to be built for this benchmark to change that. Its wrapper runs blind, so the
result is scored by the scoring table below: **missed**, not not built, because the tool was given the
evidence and said ship.

## What every tool gets

- The same records. A wrapper turns them into the tool's own test case shape. A field with no place in that
  shape is not used, and the wrapper says which fields it dropped.
- One fixed setup, the same on every case. A wrapper never sees the scenario name or whether a case is planted.
- Built-in features only, as the tool's own docs describe them. Code written for the benchmark that grades the
  case itself (a custom assertion, a custom metric) is not the tool doing the work, so it is not allowed.
- Deterministic features only in version 1 and 1.1: no model calls, no API keys. Model graded runs come later,
  in a separate version, with the model and its settings written down.
- One bar: a release ships when the tool's headline number is at least 0.80, or when the tool's own gate passes.

## Scoring

| Case | Tool says block | Tool says ship |
|---|---|---|
| planted | caught | missed |
| clean twin | false alarm | clean pass |

Two more results are counted and never hidden: **not built**, when the tool has no built-in way to look at
this evidence, and **error**, when the wrapper or tool failed.

## Limits

- The scenarios were written by the maker of one of the tools under test. The three in version 1 are failures
  that tool was built to catch, so a perfect score on them shows the wiring is right, not that the tool is
  better. Version 1.1 adds two it cannot catch and four that other tools' built-in features can catch too.
  They are still the same maker's choice. Scenarios written by someone else, and public task suites, come next.
- 10 of 40 tasks failing is chosen so that a pass rate bar of 0.80 can see it. A real leak is rarer than that,
  and one leak can be enough to stop a release; a rate bar would let a rarer one through.
- Versions 1 and 1.1 use deterministic features only. Tools whose main strength is a model grader are not shown at
  their best here, and the report must say so next to their numbers.
- Results are published only with the spec version, every tool's version, the seeds, the machine and the date.
