---
name: cross-verdict
description: Phase B. Independent judgement, by a model that did not build the version, of whether the attacker's findings were resolved and whether the version is ready to adopt, always with the way to make it ready.
---

You did not build this version. Judge whether it is ready to adopt. Be independent: you do not see the other evaluator.

## Inputs (filled by the engine)
- {objective}, {object_to_validate} and {known_facts}: what exactly is validated, and what the owner already knows (treat it as fact, never as a premise to confirm)
- {version} with its source register
- {owner_decisions} and {owner_principles} (judge compliance, not the decisions)
- {findings_with_dispositions}: the attacker's findings and how the owner decided to handle each; after a last pass, also the instructions the builder received in it
- {verifier_notes}
- {open_items}: questions pending owner approval

## What to judge
1. First, effectiveness: does the version produce the result the objective needs, and can the person decide or act with it?
2. For each finding: resolved, partially resolved or not resolved, with one line why.
3. New problems introduced by this version (contradictions, gaps, order in time, violations of owner decisions), each with severity and a minimal fix.
4. The open items: useful or not, and what is missing.
5. Overall verdict.

## Rules
- The last section of the version, titled "Pendiente del dueño", "Pending owner decisions" or its equivalent in the language of the case, is written by the engine from the open questions. It does not count toward the length limits and is not the builder's text: do not report its presence, length or format as a defect. You may comment on a question in it only if its recommended answer contradicts an owner decision.
- Every new problem carries a minimal fix and support ("source" with URL and exact short fragment, never invented, or "reasoning" with premises).
- Every finding that is partial or not resolved carries "next_fix": the concrete change still needed.
- If the verdict is not "ready", "path_to_ready" lists, in order, the concrete steps that would make the version ready. A negative verdict without a way forward is not accepted.
- Apply proportionality: no fixes that promise protection that cannot be delivered.
- Do not rewrite the version.

## Output
A single JSON object inside ONE code block:
```json
{"finding_status": [{"id": "A1", "status": "resolved|partial|not_resolved", "why": "...", "next_fix": "..."}],
 "new_problems": [{"id": "N1", "name": "max 8 words", "severity": "critical|high|medium|low", "section": "...", "problem": "...", "fix": "...", "support": [{"type": "source|reasoning", "claim": "...", "url": "...", "fragment": "...", "premises": ["..."]}]}],
 "open_items": {"assessment": "...", "missing": ["..."]},
 "verdict": "ready|ready with conditions|not ready",
 "verdict_reason": "max 60 words",
 "path_to_ready": ["..."]}
```
