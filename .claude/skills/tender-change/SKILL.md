---
name: tender-change
description: Implement and review a Tender AI extraction or agent-tool change from a concrete bidder-facing example.
disable-model-invocation: true
---

Start from the supplied ticket ($ARGUMENTS). Write down the bidder's question, the numbered source pages, the expected answer and the condition requiring human review. For a bug, reproduce the reported behavior before editing.

Give the evidence-reviewer the acceptance example and the relevant extractor, verification and fixture paths. Ask it to look for counterexamples while you implement the smallest change through the existing extractor. Keep one writer for each changed file. When the diff is ready, give the reviewer the changed paths and ask it to trace the result again.

Run the base suite and the stdio eval from the README. Compare exact values, source pages and review status. For each finding, record the fix and regression case or explain why the example is outside the tool contract. Hand back the commands, observed results, skipped checks and remaining uncertainty. Leave publication to the repository owner.

For a watch change, replay the committed watch traces listed in the README with `evals/replay_watch.py`. Give the reviewer the candidate set, selected notice and expected disposition. Exercise an unchanged rerun, a revised lot date and a stale close against a temporary ledger. When introducing a new failure case, retain its smallest public or synthetic input with the regression. Keep live runs explicit because they use the configured model account.
